"""CR-09: reservas y auditoria de inventario.

Convencion existente del Marketplace: Product.stock = unidades DISPONIBLES.
El checkout ya hace stock = stock - quantity con una actualización condicional.
Crear una reserva SOLO registra ese descuento; no descuenta dos veces.
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.catalog.models import Product
from .models import PurchaseLine, StockMovement, StockReservation, StockReturn
from .services import OrderStateError


class StockIntegrityError(OrderStateError):
    """El inventario requiere revisión antes de continuar."""


def _require_atomic():
    if not transaction.get_connection().in_atomic_block:
        raise StockIntegrityError("Operación de inventario fuera de una transacción.")


def reserve_order_lines(order):
    """Se invoca DESPUÉS del descuento en checkout y ANTES de confirmar la transacción."""
    _require_atomic()
    if order.status != "PENDIENTE_PAGO":
        raise StockIntegrityError("El pedido no admite una reserva inicial.")
    lines = list(PurchaseLine.objects.select_for_update().filter(order=order).order_by("pk"))
    if not lines:
        raise StockIntegrityError("No hay artículos que reservar.")
    if StockReservation.objects.filter(line__order=order).exists():
        raise StockIntegrityError("La reserva de este pedido ya fue registrada.")
    hours = int(getattr(settings, "MARKETPLACE_RESERVATION_HOURS", 48))
    if hours < 1 or hours > 720:
        raise StockIntegrityError("Configuración de duración de reservas inválida.")
    expires_at = timezone.now() + timedelta(hours=hours)
    for line in lines:
        if line.quantity < 1:
            raise StockIntegrityError("Cantidad de la línea inválida.")
        reservation = StockReservation.objects.create(
            line=line, product_id=line.product_id,
            quantity=line.quantity, status="ACTIVA", expires_at=expires_at,
        )
        StockMovement.objects.create(
            product_id=line.product_id, order=order, reservation=reservation,
            movement_type="RESERVA", quantity_change=-line.quantity,
            reason="Stock descontado una vez en checkout; reserva registrada",
        )


def release_order_stock(order, *, expired=False):
    """Devuelve stock exactamente una vez en cancelaciones (o expiración)."""
    _require_atomic()
    lines = list(PurchaseLine.objects.select_for_update().filter(order=order).order_by("pk"))
    if not lines:
        raise StockIntegrityError("Pedido sin líneas: no puede regularizarse automáticamente.")
    reservations = {
        res.line_id: res for res in StockReservation.objects.select_for_update()
        .filter(line__order=order).order_by("pk")
    }
    if reservations and len(reservations) != len(lines):
        raise StockIntegrityError("Reserva parcial. Requiere revisión administrativa.")
    shipped_lines = [line for line in lines if line.status in ("ENVIADO", "ENTREGADO")]
    if shipped_lines:
        from django.db.models import Sum
        returned = {
            row["line_id"]: row["received"] or 0
            for row in StockReturn.objects.filter(line__order=order)
            .values("line_id").annotate(received=Sum("quantity_received"))
        }
        if any(returned.get(line.pk, 0) < line.quantity for line in shipped_lines):
            raise StockIntegrityError(
                "No se puede cancelar: falta registrar la devolución física completa."
            )
    shipped_ids = {line.pk for line in shipped_lines}
    for line in lines:
        reservation = reservations.get(line.pk)
        expected_status = "CONSUMIDA" if line.pk in shipped_ids else "ACTIVA"
        if reservation and reservation.status != expected_status:
            raise StockIntegrityError("La reserva no coincide con el estado del artículo; requiere revisión.")
        if reservation and (reservation.product_id != line.product_id or reservation.quantity != line.quantity):
            raise StockIntegrityError("La reserva no coincide con la línea del pedido.")
    # Nunca devolver parcialmente: todas las validaciones pasan antes del primer UPDATE.
    for line in lines:
        # Los artículos enviados ya reingresaron (si eran aptos) al registrar
        # su devolución. No se vuelven a sumar durante la cancelación.
        if line.pk in shipped_ids:
            continue
        reservation = reservations.get(line.pk)
        Product.objects.filter(pk=line.product_id).update(stock=F("stock") + line.quantity)
        from apps.catalog.watch_services import notify_product_watchers
        notify_product_watchers(line.product_id)
        movement_type = "EXPIRACION" if expired else "LIBERACION"
        StockMovement.objects.create(
            product_id=line.product_id, order=order, reservation=reservation,
            movement_type=movement_type, quantity_change=line.quantity,
            reason="Devolución de stock por vencimiento" if expired else "Devolución por cancelación",
        )
        if reservation:
            reservation.status = "VENCIDA" if expired else "LIBERADA"
            reservation.save(update_fields=["status", "updated_at"])


def consume_shipped_line(line):
    """Marca el stock reservado como enviado, sin descontarlo de nuevo."""
    _require_atomic()
    res = StockReservation.objects.select_for_update().filter(line=line).first()
    if res is None:  # Pedido anterior a la instalación de CR-09.
        return
    if res.status != "ACTIVA":
        raise StockIntegrityError("No se puede enviar una reserva liberada o consumida.")
    res.status = "CONSUMIDA"
    res.save(update_fields=["status", "updated_at"])
    StockMovement.objects.create(
        product_id=line.product_id, order_id=line.order_id, reservation=res,
        movement_type="CONSUMO", quantity_change=0,
        reason="Reserva consumida al enviar; stock ya descontado en checkout",
    )


@transaction.atomic
def record_dispute_return(order_id, actor, batch_key, entries, staff_note):
    """Record physical returns; only sellable units re-enter available stock."""
    from django.db.models import Sum
    from apps.accounts.permissions import role
    from .models import PurchaseOrder

    if actor is None or not actor.is_authenticated or role(actor) != "ADMINISTRADOR":
        raise StockIntegrityError("Solo administración puede registrar devoluciones.")
    note = (staff_note or "").strip()
    if not note or len(note) > 2000:
        raise StockIntegrityError("Agrega una nota de hasta 2000 caracteres.")

    order = PurchaseOrder.objects.select_for_update().filter(
        pk=order_id, status="EN_DISPUTA"
    ).first()
    if order is None:
        raise StockIntegrityError("La orden ya no está en disputa o no existe.")

    # A repeated POST with the same token is acknowledged without changing stock twice.
    existing = list(
        StockReturn.objects.filter(order=order, batch_key=batch_key)
        .select_related("line", "line__product")
    )
    if existing:
        return existing, False

    lines = list(
        PurchaseLine.objects.select_for_update()
        .filter(order=order).order_by("pk")
    )
    line_by_id = {line.pk: line for line in lines}
    normalized = []
    for entry in entries:
        line_id = entry.get("line_id")
        quantity = entry.get("quantity")
        condition = entry.get("condition")
        if line_id not in line_by_id:
            raise StockIntegrityError("Una línea no pertenece a esta orden.")
        if not isinstance(quantity, int) or quantity < 0:
            raise StockIntegrityError("La cantidad recibida debe ser cero o mayor.")
        if quantity == 0:
            continue
        line = line_by_id[line_id]
        if line.status not in ("ENVIADO", "ENTREGADO"):
            raise StockIntegrityError("Solo se registran devoluciones de artículos enviados o entregados.")
        if condition not in dict(StockReturn.CONDITIONS):
            raise StockIntegrityError("Selecciona una condición válida para el artículo.")
        normalized.append((line, quantity, condition))

    if not normalized:
        raise StockIntegrityError("Indica al menos una cantidad devuelta mayor que cero.")

    totals = {
        row["line_id"]: row["received"] or 0
        for row in StockReturn.objects.filter(line__order=order)
        .values("line_id").annotate(received=Sum("quantity_received"))
    }
    for line, quantity, _condition in normalized:
        remaining = line.quantity - totals.get(line.pk, 0)
        if quantity > remaining:
            raise StockIntegrityError(
                f"{line.product_name}: solo quedan {remaining} unidad(es) por registrar."
            )

    created = []
    for line, quantity, condition in normalized:
        restock = quantity if condition == "RESELLABLE" else 0
        product = Product.objects.select_for_update().get(pk=line.product_id)
        record = StockReturn.objects.create(
            order=order, line=line, recorded_by=actor, batch_key=batch_key,
            quantity_received=quantity, quantity_restocked=restock,
            condition=condition, staff_note=note,
        )
        if restock:
            Product.objects.filter(pk=product.pk).update(stock=F("stock") + restock)
            from apps.catalog.watch_services import notify_product_watchers
            notify_product_watchers(product.pk)
        StockMovement.objects.create(
            product=product,
            order=order,
            reservation=StockReservation.objects.filter(line=line).first(),
            movement_type="DEVOLUCION",
            quantity_change=restock,
            reason=(
                f"Devolución física ({condition.lower()}): "
                f"{quantity} recibida(s), {restock} al stock. {note}"
            )[:255],
        )
        created.append(record)
    return created, True

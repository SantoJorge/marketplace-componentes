import uuid

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.accounts.permissions import allowed, screen
from apps.catalog.models import Product
from apps.management.audit import record_admin_action
from apps.orders.models import MarketplaceReport, PurchaseOrder
from apps.orders.services import OrderStateError, transition_order
from apps.orders.stock_services import StockIntegrityError, record_dispute_return


@allowed("COMPRADOR")
@require_POST
def report_product(request, pk):
    product = get_object_or_404(
        Product.objects.select_related("category", "seller"),
        pk=pk, approval_status="APROBADO", active=True,
        category__active=True, seller__is_active=True,
    )
    if product.seller_id == request.user.pk:
        messages.error(request, "No puedes reportar tu propia publicación.")
        return redirect("catalog:producto", pk=pk)

    reason = request.POST.get("reason", "").strip()
    details = request.POST.get("details", "").strip()
    if reason not in dict(MarketplaceReport.REASONS) or not details or len(details) > 1000:
        messages.error(request, "Selecciona un motivo y agrega una descripción breve, de hasta 1000 caracteres.")
        return redirect("catalog:producto", pk=pk)

    if MarketplaceReport.objects.filter(
        reporter=request.user, product=product, status__in=("PENDIENTE", "EN_REVISION")
    ).exists():
        messages.info(request, "Ya tienes un reporte abierto para esta publicación. El equipo lo está revisando.")
        return redirect("catalog:producto", pk=pk)

    MarketplaceReport.objects.create(
        reporter=request.user, product=product, reason=reason, details=details,
    )
    messages.success(request, "Reporte enviado en privado para revisión.")
    return redirect("catalog:producto", pk=pk)


@allowed("ADMINISTRADOR")
def admin_reports(request):
    reports = MarketplaceReport.objects.select_related(
        "reporter", "product", "product__seller", "reviewed_by"
    ).order_by("status", "created_at")[:200]
    disputes = list(
        PurchaseOrder.objects.filter(status="EN_DISPUTA")
        .select_related("buyer")
        .prefetch_related("lines", "status_history")
        .order_by("created_at")[:100]
    )
    for order in disputes:
        history = list(order.status_history.all())
        order.dispute_reason = next(
            (item for item in reversed(history) if item.new_status == "EN_DISPUTA"),
            None,
        )
        order.return_batch_key = uuid.uuid4()
        order.has_returnable_lines = False
        order.requires_return_to_cancel = False
        order.all_shipped_lines_returned = True
        order.inventory_returns_display = list(
            order.stock_returns.select_related("line", "recorded_by")
        )
        totals = {}
        restocked = {}
        for returned in order.inventory_returns_display:
            totals[returned.line_id] = totals.get(returned.line_id, 0) + returned.quantity_received
            restocked[returned.line_id] = restocked.get(returned.line_id, 0) + returned.quantity_restocked
        for line in order.lines.all():
            line.return_received_total = totals.get(line.pk, 0)
            line.return_restock_total = restocked.get(line.pk, 0)
            line.return_remaining = max(0, line.quantity - line.return_received_total)
            line.can_record_return = (
                line.status in ("ENVIADO", "ENTREGADO") and line.return_remaining > 0
            )
            order.has_returnable_lines = order.has_returnable_lines or line.can_record_return
            if line.status in ("ENVIADO", "ENTREGADO"):
                order.requires_return_to_cancel = True
                order.all_shipped_lines_returned = (
                    order.all_shipped_lines_returned and line.return_remaining == 0
                )
        order.can_cancel_order = (
            not order.requires_return_to_cancel or order.all_shipped_lines_returned
        )

    return screen(
        request, "management/reportes.html",
        reports=reports, disputes=disputes,
        open_reports=MarketplaceReport.objects.filter(status__in=("PENDIENTE", "EN_REVISION")).count(),
    )


@transaction.atomic
@allowed("ADMINISTRADOR")
@require_POST
def admin_report_action(request, pk):
    report = get_object_or_404(MarketplaceReport.objects.select_for_update(), pk=pk)
    action = request.POST.get("status", "").strip()
    note = request.POST.get("staff_note", "").strip()
    if report.status in ("RESUELTO", "DESCARTADO"):
        messages.error(request, "Este reporte ya fue cerrado.")
    elif action not in ("EN_REVISION", "RESUELTO", "DESCARTADO"):
        messages.error(request, "Acción inválida.")
    elif action in ("RESUELTO", "DESCARTADO") and not note:
        messages.error(request, "Agrega una nota antes de cerrar el reporte.")
    elif len(note) > 1000:
        messages.error(request, "La nota no puede superar 1000 caracteres.")
    else:
        previous_status = report.status
        report.status = action
        report.reviewed_by = request.user
        report.staff_note = note
        report.save(update_fields=("status", "reviewed_by", "staff_note", "updated_at"))
        record_admin_action(
            request,
            action="REPORT_REVIEW",
            object_type="reporte",
            object_id=report.pk,
            object_label=f"Reporte #{report.pk}",
            summary="Reporte actualizado",
            before={"estado": previous_status},
            after={"estado": report.status},
        )
        messages.success(request, "Reporte actualizado.")
    return redirect("management:reportes")


@transaction.atomic
@allowed("ADMINISTRADOR")
@require_POST
def admin_dispute_action(request, pk):
    order = get_object_or_404(
        PurchaseOrder.objects.select_for_update(), pk=pk, status="EN_DISPUTA"
    )
    previous_status = order.status
    target = request.POST.get("status", "").strip()
    reason = request.POST.get("reason", "").strip()
    if target not in ("PAGADA", "COMPLETADA", "CANCELADA") or not reason or len(reason) > 2000:
        messages.error(request, "Selecciona una resolución y documenta brevemente el motivo.")
    else:
        try:
            transition_order(order.pk, target, request.user, reason)
        except OrderStateError as error:
            messages.error(request, str(error))
        else:
            record_admin_action(
                request,
                action="DISPUTE_RESOLUTION",
                object_type="pedido",
                object_id=order.pk,
                object_label=f"Pedido #{order.pk}",
                summary="Disputa resuelta",
                before={"estado": previous_status},
                after={"estado": target},
            )
            messages.success(request, f"Disputa del pedido #{order.pk} resuelta.")
    return redirect("management:reportes")


@transaction.atomic
@allowed("ADMINISTRADOR")
@require_POST
def admin_dispute_return(request, pk):
    order = get_object_or_404(
        PurchaseOrder.objects.select_for_update(), pk=pk, status="EN_DISPUTA"
    )
    try:
        batch_key = uuid.UUID(request.POST.get("batch_key", ""))
        entries = []
        for line_id in order.lines.values_list("pk", flat=True):
            raw_quantity = request.POST.get(f"return_qty_{line_id}", "0").strip() or "0"
            try:
                quantity = int(raw_quantity)
            except (TypeError, ValueError):
                raise StockIntegrityError("Indica una cantidad válida para cada artículo.")
            entries.append({
                "line_id": line_id,
                "quantity": quantity,
                "condition": request.POST.get(f"condition_{line_id}", ""),
            })
        note = request.POST.get("staff_note", "")
        records, created = record_dispute_return(
            order.pk, request.user, batch_key, entries, note
        )
    except (ValueError, TypeError, StockIntegrityError) as error:
        messages.error(request, str(error) or "No se pudo registrar la devolución.")
    else:
        if not created:
            messages.info(request, "Esta devolución ya se había registrado; el inventario no se modificó otra vez.")
        else:
            counts = [
                {
                    "linea": record.line_id,
                    "recibidas": record.quantity_received,
                    "reingresadas": record.quantity_restocked,
                    "condicion": record.condition,
                }
                for record in records
            ]
            record_admin_action(
                request,
                action="INVENTORY_RETURN",
                object_type="pedido",
                object_id=order.pk,
                object_label=f"Devolución · Pedido #{order.pk}",
                summary="Devolución física registrada",
                after={"lineas": counts, "nota": note.strip()[:2000]},
            )
            messages.success(
                request,
                "Devolución registrada. Las unidades aptas ya se sumaron al stock disponible; el caso sigue abierto para resolverlo.",
            )
    return redirect("management:reportes")

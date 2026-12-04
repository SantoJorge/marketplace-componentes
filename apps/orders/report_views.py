from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.accounts.permissions import allowed, screen
from apps.catalog.models import Product
from apps.management.audit import record_admin_action
from apps.orders.models import MarketplaceReport, PurchaseOrder
from apps.orders.services import OrderStateError, transition_order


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

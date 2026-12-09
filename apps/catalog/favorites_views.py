from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.permissions import allowed, screen
from apps.catalog.models import Product, ProductWatch


def _return_to(request, product):
    destination = request.POST.get("next", "")
    if destination and url_has_allowed_host_and_scheme(destination, allowed_hosts={request.get_host()}):
        return redirect(destination)
    return redirect("catalog:producto", pk=product.pk)


@allowed("COMPRADOR")
def favorites(request):
    watches = (
        ProductWatch.objects.filter(user=request.user, is_favorite=True)
        .select_related("product", "product__category", "product__seller")
    )
    return screen(request, "catalog/favoritos.html", watches=watches, panel_mode=False)


@allowed("COMPRADOR")
@require_POST
def update_watch(request, pk):
    product = get_object_or_404(Product.objects.select_related("category", "seller"), pk=pk)
    if product.seller_id == request.user.pk or not (
        product.approval_status == "APROBADO" and product.active
        and product.category.active and product.seller.is_active
    ):
        messages.error(request, "No puedes seguir tu propio producto.")
        return _return_to(request, product)

    option = request.POST.get("option", "")
    fields = {
        "favorite": "is_favorite",
        "price": "notify_price_drop",
        "restock": "notify_restock",
    }
    if option not in fields:
        messages.error(request, "No se pudo actualizar esta opción.")
        return _return_to(request, product)

    field = fields[option]
    enabled = request.POST.get("enabled") == "1"

    if enabled:
        # The database constraint rejects an all-false ProductWatch row. Seed
        # the requested preference when creating the row, then update existing
        # rows normally.
        watch, _ = ProductWatch.objects.get_or_create(
            user=request.user,
            product=product,
            defaults={
                "last_public_price": product.price,
                "last_public_stock": product.stock,
                field: True,
            },
        )
    else:
        watch = ProductWatch.objects.filter(user=request.user, product=product).first()
        if watch is None:
            messages.success(request, "Tus preferencias se actualizaron.")
            return _return_to(request, product)

    setattr(watch, field, enabled)
    if not any((watch.is_favorite, watch.notify_price_drop, watch.notify_restock)):
        watch.delete()
    else:
        if watch.last_public_price is None:
            watch.last_public_price = product.price
        if watch.last_public_stock is None:
            watch.last_public_stock = product.stock
        watch.save()

    messages.success(request, "Tus preferencias se actualizaron.")
    return _return_to(request, product)

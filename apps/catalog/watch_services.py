from django.db import transaction
from django.utils import timezone

from apps.catalog.models import Product, ProductWatch
from apps.orders.models import Notification


@transaction.atomic
def notify_product_watchers(product_id):
    """Compara el último estado público y crea avisos sin duplicar eventos."""
    product = Product.objects.select_for_update().select_related("category", "seller").filter(pk=product_id).first()
    if not product or not (
        product.approval_status == "APROBADO" and product.active and product.category.active and product.seller.is_active
    ):
        return

    watches = ProductWatch.objects.select_for_update().filter(product=product).select_related("user")
    event_stamp = timezone.now().strftime("%Y%m%d%H%M%S%f")
    for watch in watches:
        if watch.notify_price_drop and watch.last_public_price is not None and product.price < watch.last_public_price:
            Notification.objects.create(
                recipient=watch.user,
                notification_type="PRECIO_BAJO",
                product=product,
                message=f"El precio de {product.name} bajó de ${watch.last_public_price} a ${product.price}.",
                event_key=f"watch-price-{watch.pk}-{event_stamp}",
            )
        if watch.notify_restock and watch.last_public_stock == 0 and product.stock > 0:
            Notification.objects.create(
                recipient=watch.user,
                notification_type="STOCK_REPUESTO",
                product=product,
                message=f"{product.name} volvió a estar disponible.",
                event_key=f"watch-stock-{watch.pk}-{event_stamp}",
            )
        watch.last_public_price = product.price
        watch.last_public_stock = product.stock
        watch.save(update_fields=["last_public_price", "last_public_stock", "updated_at"])

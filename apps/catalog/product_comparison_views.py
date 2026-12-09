from django.shortcuts import render

from apps.catalog.models import Product


def comparar_productos(request):
    """Compare two or three public products from one category."""
    products = Product.objects.filter(
        approval_status="APROBADO",
        active=True,
        stock__gt=0,
        category__active=True,
        seller__is_active=True,
    ).select_related("category", "seller", "technical_spec").order_by(
        "category__name", "brand", "name", "pk"
    )

    fields = ("producto_1", "producto_2", "producto_3")
    selected_values = [request.GET.get(field, "").strip() for field in fields]
    slots = [
        {"label": "Producto 1", "required": True, "value": selected_values[0]},
        {"label": "Producto 2", "required": True, "value": selected_values[1]},
        {"label": "Producto 3 (opcional)", "required": False, "value": selected_values[2]},
    ]
    selected_products = []
    error = ""

    if request.GET.get("comparar") == "1":
        raw_ids = [value for value in selected_values if value]
        if len(raw_ids) not in (2, 3):
            error = "Selecciona dos o tres productos para compararlos."
        elif any(not value.isdecimal() for value in raw_ids):
            error = "Una selección no es válida. Vuelve a elegir los productos."
        else:
            product_ids = [int(value) for value in raw_ids]
            if len(set(product_ids)) != len(product_ids):
                error = "Elige productos distintos para la comparación."
            else:
                found = list(products.filter(pk__in=product_ids))
                by_id = {product.pk: product for product in found}
                if len(found) != len(product_ids):
                    error = "Uno de los productos ya no está disponible para comparar."
                else:
                    selected_products = [by_id[pk] for pk in product_ids]
                    category_ids = {product.category_id for product in selected_products}
                    if len(category_ids) != 1:
                        selected_products = []
                        error = "Solo puedes comparar productos de la misma categoría."
                    else:
                        for product in selected_products:
                            technical = getattr(product, "technical_spec", None)
                            product.compare_component_type = (
                                technical.get_component_type_display() if technical else "—"
                            )
                            product.compare_socket = (technical.socket or "—") if technical else "—"
                            product.compare_ram_type = (technical.ram_type or "—") if technical else "—"

    return render(request, "catalog/comparar_productos.html", {
        "products": products,
        "selected_values": selected_values,
        "slots": slots,
        "selected_products": selected_products,
        "error": error,
    })

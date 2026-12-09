from django.urls import path
from . import views
from .product_comparison_views import comparar_productos
app_name = "catalog"
urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("catalogo/", views.catalogo, name="catalogo"),
    path("comparar-productos/", comparar_productos, name="comparar_productos"),
    path("tienda/", views.shop, name="tienda"),
    path("tienda/producto/<int:pk>/", views.product_detail, name="producto"),
    path("vendedor/", views.seller_dashboard, name="vendedor_dashboard"),
    path("vendedor/productos/", views.seller_products, name="vendedor_productos"),
    path("vendedor/productos/nuevo/", views.seller_product_edit, name="vendedor_producto_nuevo"),
    path("vendedor/productos/<int:pk>/", views.seller_product_edit, name="vendedor_producto_editar"),
]

# FASE 7.3 CR-08
from . import compatibility_views
urlpatterns += [
    path("compatibilidad/", compatibility_views.comparador, name="compatibilidad"),
    path("compatibilidad/guardar/", compatibility_views.guardar_configuracion, name="configuracion_guardar"),
    path("vendedor/productos/<int:pk>/ficha-tecnica/", compatibility_views.editar_especificacion, name="especificacion"),
]

from . import inventory_views
urlpatterns += [path("vendedor/inventario/", inventory_views.vendedor_inventario, name="vendedor_inventario")]

from . import favorites_views
urlpatterns += [
    path("favoritos/", favorites_views.favorites, name="favoritos"),
    path("favoritos/producto/<int:pk>/", favorites_views.update_watch, name="seguimiento_actualizar"),
]

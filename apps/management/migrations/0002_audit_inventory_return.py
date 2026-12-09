from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("management", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="auditevent",
            name="action",
            field=models.CharField(
                choices=[
                    ("USER_STATUS", "Estado de usuario"),
                    ("SELLER_REQUEST", "Solicitud de vendedor"),
                    ("PRODUCT_REVIEW", "Revisión de producto"),
                    ("PRODUCT_DELETE", "Eliminación de producto"),
                    ("CATEGORY_CREATE", "Creación de categoría"),
                    ("CATEGORY_UPDATE", "Edición de categoría"),
                    ("CATEGORY_STATUS", "Estado de categoría"),
                    ("ORDER_STATUS", "Cambio de pedido"),
                    ("RECEIPT_REVIEW", "Revisión de comprobante"),
                    ("REPORT_REVIEW", "Revisión de reporte"),
                    ("DISPUTE_RESOLUTION", "Resolución de disputa"),
                    ("INVENTORY_RETURN", "Devolución de inventario"),
                ],
                db_index=True,
                max_length=32,
            ),
        ),
    ]

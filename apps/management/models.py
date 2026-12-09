from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    """Registro de cambios relevantes hechos desde las herramientas de administración."""

    ACTIONS = [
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
    ]

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_audit_events",
    )
    actor_name = models.CharField(max_length=150)
    actor_role = models.CharField(max_length=20, blank=True)
    action = models.CharField(max_length=32, choices=ACTIONS, db_index=True)
    object_type = models.CharField(max_length=32)
    object_id = models.CharField(max_length=64, blank=True)
    object_label = models.CharField(max_length=200, blank=True)
    summary = models.CharField(max_length=255)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["action", "-created_at"],
                name="mg_audit_action_date_idx",
            ),
        ]

    def __str__(self):
        return f"{self.get_action_display()} · {self.object_label or self.object_type}"

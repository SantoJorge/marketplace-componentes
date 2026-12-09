from django.db import models
from django.contrib.auth.models import User
from django.conf import settings

##INCLUIDO EN FASE 2.2

class Category(models.Model):

    name = models.CharField(
        max_length=100,
        unique=True
    )

    icon = models.CharField(
        max_length=20,
        blank=True
    )

    active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):

    CONDITION_CHOICES = [
        ("NUEVO", "Nuevo"),
        ("USADO", "Usado"),
        ("REACONDICIONADO", "Reacondicionado"),
    ]

    APPROVAL_CHOICES = [
        ("PENDIENTE", "Pendiente"),
        ("APROBADO", "Aprobado"),
        ("RECHAZADO", "Rechazado"),
    ]

    seller = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="products"
    )

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products"
    )

    name = models.CharField(
        max_length=150
    )

    description = models.TextField()

    brand = models.CharField(
        max_length=100
    )

    model = models.CharField(
        max_length=100,
        blank=True
    )

    price = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    stock = models.PositiveIntegerField(
        default=0
    )

    condition = models.CharField(
        max_length=20,
        choices=CONDITION_CHOICES,
        default="NUEVO"
    )

    image = models.ImageField(
        upload_to="products/",
        blank=True,
        null=True
    )

    location = models.CharField(
        max_length=200,
        blank=True
    )

    approval_status = models.CharField(
        max_length=20,
        choices=APPROVAL_CHOICES,
        default="PENDIENTE"
    )

    active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name
class ProductTechnicalSpec(models.Model):
    product = models.OneToOneField(Product, on_delete=models.CASCADE, related_name="technical_spec")
    component_type = models.CharField(max_length=10, choices=[("CPU", "Procesador"), ("PLACA", "Tarjeta madre"), ("RAM", "Memoria RAM")])
    socket = models.CharField(max_length=50, blank=True)
    ram_type = models.CharField(max_length=20, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class ProductWatch(models.Model):
    """Preferencias de favoritos y avisos de un comprador por producto."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="product_watches")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="watchers")
    is_favorite = models.BooleanField(default=False)
    notify_price_drop = models.BooleanField(default=False)
    notify_restock = models.BooleanField(default=False)
    last_public_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    last_public_stock = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(fields=("user", "product"), name="unique_user_product_watch"),
            models.CheckConstraint(
                condition=models.Q(is_favorite=True) | models.Q(notify_price_drop=True) | models.Q(notify_restock=True),
                name="product_watch_has_preference",
            ),
        ]

    def __str__(self):
        return f"Seguimiento de {self.product} para usuario #{self.user_id}"


class SavedPCConfiguration(models.Model):
    """Snapshot of a buyer's component selection and compatibility result."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_pc_configurations",
    )
    name = models.CharField(max_length=80)
    components = models.JSONField(default=dict)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    compatibility_status = models.CharField(max_length=25)
    compatibility_details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} (usuario #{self.user_id})"

# Generated for auditable physical returns during disputes.
import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0013_marketplacereport"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="StockReturn",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("batch_key", models.UUIDField(default=uuid.uuid4)),
                ("quantity_received", models.PositiveIntegerField()),
                ("quantity_restocked", models.PositiveIntegerField(default=0)),
                ("condition", models.CharField(choices=[("RESELLABLE", "Apto para reventa"), ("DAMAGED", "Dañado; no reingresa al stock disponible")], max_length=12)),
                ("staff_note", models.CharField(max_length=2000)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("line", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="stock_returns", to="orders.purchaseline")),
                ("order", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="stock_returns", to="orders.purchaseorder")),
                ("recorded_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="recorded_stock_returns", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["created_at", "pk"],
                "constraints": [
                    models.UniqueConstraint(fields=("order", "batch_key", "line"), name="unique_dispute_return_batch_line"),
                    models.CheckConstraint(condition=models.Q(("quantity_received__gte", 1)), name="stock_return_received_positive"),
                    models.CheckConstraint(condition=models.Q(("quantity_restocked__lte", models.F("quantity_received"))), name="stock_return_restocked_lte_received"),
                ],
            },
        ),
    ]

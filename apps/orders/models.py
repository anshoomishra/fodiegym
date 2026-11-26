from uuid import uuid4

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.nutrition.models import Kitchen, MenuItem


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING_PAYMENT = "pending_payment", "Pending payment"
        PLACED = "placed", "Placed"
        PREPARING = "preparing", "Preparing"
        OUT_FOR_DELIVERY = "out_for_delivery", "Out for delivery"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    class PaymentMethod(models.TextChoices):
        PREPAID = "prepaid", "Prepaid"
        COD = "cod", "Cash on delivery"

    class PaymentStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        DUE = "due", "Due on delivery"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"

    public_id = models.UUIDField(default=uuid4, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    kitchen = models.ForeignKey(
        Kitchen,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    repeat_group = models.UUIDField(null=True, blank=True, db_index=True)
    source_order = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="repeated_orders",
    )
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        db_index=True,
    )
    payment_method = models.CharField(max_length=8, choices=PaymentMethod.choices)
    payment_status = models.CharField(max_length=8, choices=PaymentStatus.choices)
    delivery_address = models.TextField()
    scheduled_for = models.DateTimeField(db_index=True)
    currency = models.CharField(max_length=3)
    total_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(
                fields=("user", "scheduled_for"),
                name="order_user_schedule_idx",
            ),
        ]

    def __str__(self):
        return f"Order {self.public_id}"


class OrderItem(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
    )
    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    menu_item_name = models.CharField(max_length=160)
    portion_name = models.CharField(max_length=80, blank=True)
    quantity = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)],
    )
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)
    unit_weight_g = models.DecimalField(max_digits=10, decimal_places=2)
    nutrition_snapshot = models.JSONField(default=dict)
    allergens_snapshot = models.JSONField(default=list)
    selections_snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1),
                name="order_item_quantity_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(unit_price__gte=0),
                name="order_item_unit_price_nonnegative",
            ),
            models.CheckConstraint(
                condition=models.Q(line_total__gte=0),
                name="order_item_line_total_nonnegative",
            ),
        ]

    def __str__(self):
        return f"{self.quantity} x {self.menu_item_name}"

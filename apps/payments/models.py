"""Payment domain models and persistence relationships."""

from django.db import models
from django.db.models import Q


class OrderPaymentAttempt(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Created"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        REFUND_PENDING = "refund_pending", "Refund pending"
        REFUNDED = "refunded", "Refunded"
        REFUND_REQUIRED = "refund_required", "Refund requires action"

    orders = models.ManyToManyField(
        "orders.Order",
        related_name="payment_attempts",
    )
    razorpay_order_id = models.CharField(max_length=64, unique=True)
    razorpay_payment_id = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
    )
    amount_paise = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CREATED,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_paise__gt=0),
                name="payments_order_amount_positive",
            ),
        ]

    def __str__(self):
        return f"Order payment {self.razorpay_order_id} ({self.status})"


class OrderRefund(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSED = "processed", "Processed"
        FAILED = "failed", "Failed"
        REQUIRES_ACTION = "requires_action", "Requires action"

    payment_attempt = models.ForeignKey(
        OrderPaymentAttempt,
        on_delete=models.PROTECT,
        related_name="refunds",
    )
    orders = models.ManyToManyField(
        "orders.Order",
        related_name="refund_records",
    )
    idempotency_key = models.UUIDField(unique=True)
    razorpay_refund_id = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
    )
    amount_paise = models.PositiveBigIntegerField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_paise__gt=0),
                name="payments_refund_amount_positive",
            ),
        ]

    def __str__(self):
        return f"Order refund {self.pk} ({self.status})"


class FitnessPaymentAttempt(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Created"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        REFUND_REQUIRED = "refund_required", "Refund required"

    enrollment = models.ForeignKey(
        "fitness.FitnessEnrollment",
        on_delete=models.PROTECT,
        related_name="payment_attempts",
    )
    razorpay_order_id = models.CharField(max_length=64, unique=True)
    razorpay_payment_id = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
    )
    amount_paise = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CREATED,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_paise__gt=0),
                name="payments_fitness_amount_positive",
            ),
        ]

    def __str__(self):
        return f"Fitness payment {self.razorpay_order_id} ({self.status})"

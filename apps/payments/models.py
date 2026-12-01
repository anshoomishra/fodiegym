"""Payment domain models and persistence relationships."""

from django.db import models
from django.db.models import Q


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

from django.contrib import admin

from .models import FitnessPaymentAttempt, OrderPaymentAttempt, OrderRefund


@admin.register(FitnessPaymentAttempt)
class FitnessPaymentAttemptAdmin(admin.ModelAdmin):
    list_display = (
        "razorpay_order_id",
        "enrollment",
        "amount_paise",
        "currency",
        "status",
        "razorpay_payment_id",
        "created_at",
    )
    list_filter = ("status", "currency", "created_at")
    search_fields = (
        "razorpay_order_id",
        "razorpay_payment_id",
        "enrollment__member__email",
        "enrollment__program__title",
    )
    list_select_related = ("enrollment", "enrollment__member", "enrollment__program")
    raw_id_fields = ("enrollment",)
    readonly_fields = (
        "enrollment",
        "razorpay_order_id",
        "razorpay_payment_id",
        "amount_paise",
        "currency",
        "status",
        "created_at",
        "updated_at",
    )
    date_hierarchy = "created_at"
    list_per_page = 50

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(OrderPaymentAttempt)
class OrderPaymentAttemptAdmin(admin.ModelAdmin):
    list_display = (
        "razorpay_order_id",
        "razorpay_payment_id",
        "amount_paise",
        "currency",
        "status",
        "created_at",
    )
    list_filter = ("status", "currency", "created_at")
    search_fields = (
        "razorpay_order_id",
        "razorpay_payment_id",
        "orders__public_id",
        "orders__user__email",
    )
    readonly_fields = (
        "orders",
        "razorpay_order_id",
        "razorpay_payment_id",
        "amount_paise",
        "currency",
        "status",
        "created_at",
        "updated_at",
    )
    date_hierarchy = "created_at"
    list_per_page = 50

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(OrderRefund)
class OrderRefundAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "razorpay_refund_id",
        "payment_attempt",
        "amount_paise",
        "status",
        "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = (
        "razorpay_refund_id",
        "idempotency_key",
        "payment_attempt__razorpay_payment_id",
        "orders__public_id",
        "orders__user__email",
    )
    readonly_fields = (
        "payment_attempt",
        "orders",
        "idempotency_key",
        "razorpay_refund_id",
        "amount_paise",
        "status",
        "created_at",
        "updated_at",
    )
    date_hierarchy = "created_at"
    list_per_page = 50

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db.models import Count
from django.utils import timezone

from .models import Cart, CartItem, Order, OrderItem


class OrderAdminForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = "__all__"

    def clean(self):
        cleaned_data = super().clean()
        payment_method = cleaned_data.get(
            "payment_method",
            self.instance.payment_method,
        )
        payment_status = cleaned_data.get(
            "payment_status",
            self.instance.payment_status,
        )
        status_value = cleaned_data.get("status", self.instance.status)
        if (
            payment_method == Order.PaymentMethod.PREPAID
            and payment_status != Order.PaymentStatus.PAID
            and status_value
            in {
                Order.Status.CONFIRMED,
                Order.Status.PREPARING,
                Order.Status.OUT_FOR_DELIVERY,
                Order.Status.DELIVERED,
            }
        ):
            self.add_error(
                "status",
                ValidationError(
                    "Prepaid orders cannot be confirmed before payment is verified."
                ),
            )
        return cleaned_data


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    fields = (
        "menu_item",
        "menu_item_name",
        "portion_name",
        "quantity",
        "unit_price",
        "line_total",
        "unit_weight_g",
        "weight_is_estimated",
        "nutrition_snapshot",
        "allergens_snapshot",
        "selections_snapshot",
    )
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0
    raw_id_fields = ("menu_item", "portion")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    form = OrderAdminForm
    list_display = (
        "public_id",
        "user",
        "kitchen",
        "status",
        "payment_method",
        "payment_status",
        "scheduled_for",
        "total_price",
        "created_at",
    )
    list_filter = (
        "status",
        "payment_method",
        "payment_status",
        "kitchen__city",
        "kitchen",
    )
    list_editable = ("status", "payment_status")
    search_fields = (
        "public_id",
        "user__email",
        "kitchen__name",
        "delivery_address",
        "items__menu_item_name",
    )
    date_hierarchy = "created_at"
    list_select_related = ("user", "kitchen", "source_order")
    raw_id_fields = ("user", "kitchen", "source_order")
    readonly_fields = (
        "public_id",
        "subtotal",
        "tax_rate_percent",
        "tax_amount",
        "total_price",
        "confirmed_at",
        "cancelled_at",
        "created_at",
        "updated_at",
    )
    list_per_page = 50
    show_full_result_count = False
    inlines = (OrderItemInline,)
    fieldsets = (
        (
            "Order",
            {
                "fields": (
                    "public_id",
                    "user",
                    "kitchen",
                    "status",
                    "repeat_group",
                    "source_order",
                )
            },
        ),
        (
            "Delivery",
            {"fields": ("delivery_address", "scheduled_for")},
        ),
        (
            "Payment and bill",
            {
                "description": (
                    "Update payment status only after verifying settlement "
                    "outside the platform."
                ),
                "fields": (
                    "payment_method",
                    "payment_status",
                    "currency",
                    "subtotal",
                    "tax_rate_percent",
                    "tax_amount",
                    "total_price",
                ),
            },
        ),
        (
            "Lifecycle timestamps",
            {
                "fields": (
                    "confirmed_at",
                    "cancelled_at",
                    "created_at",
                    "updated_at",
                )
            },
        ),
    )

    def save_model(self, request, obj, form, change):
        if change:
            previous = self.get_object(request, obj.pk)
            if (
                previous
                and previous.status != Order.Status.CONFIRMED
                and obj.status == Order.Status.CONFIRMED
                and obj.confirmed_at is None
            ):
                obj.confirmed_at = timezone.now()
            if (
                previous
                and previous.status != Order.Status.CANCELLED
                and obj.status == Order.Status.CANCELLED
                and obj.cancelled_at is None
            ):
                obj.cancelled_at = timezone.now()
        super().save_model(request, obj, form, change)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = (
        "menu_item_name",
        "order",
        "menu_item",
        "quantity",
        "unit_price",
        "line_total",
        "unit_weight_g",
        "weight_is_estimated",
    )
    list_filter = (
        "weight_is_estimated",
        "order__status",
        "order__payment_status",
        "order__kitchen__city",
    )
    search_fields = (
        "menu_item_name",
        "menu_item__name",
        "order__public_id",
        "order__user__email",
    )
    date_hierarchy = "created_at"
    list_select_related = ("order", "menu_item", "order__user", "order__kitchen")
    raw_id_fields = ("order", "menu_item")
    readonly_fields = (
        "order",
        "menu_item",
        "menu_item_name",
        "portion_name",
        "quantity",
        "unit_price",
        "line_total",
        "unit_weight_g",
        "weight_is_estimated",
        "nutrition_snapshot",
        "allergens_snapshot",
        "selections_snapshot",
        "created_at",
    )
    list_per_page = 50
    show_full_result_count = False

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ("user", "item_count", "updated_at")
    search_fields = ("user__email", "items__menu_item__name")
    list_select_related = ("user",)
    raw_id_fields = ("user",)
    readonly_fields = ("updated_at",)
    list_per_page = 50
    show_full_result_count = False
    inlines = (CartItemInline,)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            admin_item_count=Count("items"),
        )

    @admin.display(description="Items")
    def item_count(self, obj):
        return obj.admin_item_count


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = (
        "cart",
        "cart_user",
        "menu_item",
        "portion",
        "quantity",
        "updated_at",
    )
    list_filter = ("menu_item__kitchen__city", "menu_item__kitchen")
    search_fields = (
        "cart__user__email",
        "menu_item__name",
        "menu_item__kitchen__name",
    )
    list_select_related = ("cart__user", "menu_item", "portion")
    raw_id_fields = ("cart", "menu_item", "portion")
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 50
    show_full_result_count = False

    @admin.display(description="Customer", ordering="cart__user__email")
    def cart_user(self, obj):
        return obj.cart.user

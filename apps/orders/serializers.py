from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.nutrition.models import MenuItem

from .models import Order, OrderItem
from .services import (
    MAX_ORDER_LINES,
    MAX_ORDER_QUANTITY,
    MAX_REPEAT_DAYS,
    order_can_be_cancelled,
    order_cancellation_deadline,
    create_orders,
    preview_order,
    preview_repeat_order,
    repeat_order,
    set_cart_item,
    update_cart_item_quantity,
)


def _run_service(service, **kwargs):
    try:
        return service(**kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise serializers.ValidationError(detail) from exc


class OrderItemInputSerializer(serializers.Serializer):
    menu_item_id = serializers.PrimaryKeyRelatedField(
        source="menu_item",
        queryset=MenuItem.objects.all(),
    )
    quantity = serializers.IntegerField(
        min_value=1,
        max_value=MAX_ORDER_QUANTITY,
    )
    portion_id = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
    )
    customization_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )

    def validate_customization_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError(
                "A customization cannot be selected more than once."
            )
        return value


class OrderCreateSerializer(serializers.Serializer):
    items = OrderItemInputSerializer(many=True, allow_empty=False)
    delivery_address = serializers.CharField(max_length=1000)
    scheduled_for = serializers.DateTimeField()
    payment_method = serializers.ChoiceField(choices=Order.PaymentMethod.choices)
    repeat_days = serializers.IntegerField(
        min_value=1,
        max_value=MAX_REPEAT_DAYS,
        required=False,
        default=1,
    )
    expected_total = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=0,
        required=False,
    )

    def validate_items(self, value):
        if len(value) > MAX_ORDER_LINES:
            raise serializers.ValidationError(
                f"An order can contain at most {MAX_ORDER_LINES} menu lines."
            )
        return value

    def create(self, validated_data):
        return _run_service(
            create_orders,
            user=self.context["request"].user,
            **validated_data,
        )


class RepeatOrderSerializer(serializers.Serializer):
    delivery_address = serializers.CharField(max_length=1000)
    scheduled_for = serializers.DateTimeField()
    payment_method = serializers.ChoiceField(choices=Order.PaymentMethod.choices)
    repeat_days = serializers.IntegerField(
        min_value=1,
        max_value=MAX_REPEAT_DAYS,
        required=False,
        default=1,
    )
    expected_total = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=0,
        required=False,
    )

    def create(self, validated_data):
        return _run_service(
            repeat_order,
            source_order=self.context["source_order"],
            user=self.context["request"].user,
            **validated_data,
        )


class OrderPreviewRequestSerializer(serializers.Serializer):
    items = OrderItemInputSerializer(many=True, allow_empty=False)
    repeat_days = serializers.IntegerField(
        min_value=1,
        max_value=MAX_REPEAT_DAYS,
        required=False,
        default=1,
    )

    def validate_items(self, value):
        if len(value) > MAX_ORDER_LINES:
            raise serializers.ValidationError(
                f"An order can contain at most {MAX_ORDER_LINES} menu lines."
            )
        return value

    def create(self, validated_data):
        return _run_service(preview_order, **validated_data)


class RepeatOrderPreviewRequestSerializer(serializers.Serializer):
    repeat_days = serializers.IntegerField(
        min_value=1,
        max_value=MAX_REPEAT_DAYS,
        required=False,
        default=1,
    )

    def create(self, validated_data):
        return _run_service(
            preview_repeat_order,
            source_order=self.context["source_order"],
            user=self.context["request"].user,
            **validated_data,
        )


class OrderPreviewItemSerializer(serializers.Serializer):
    menu_item_id = serializers.IntegerField()
    menu_item_name = serializers.CharField()
    portion_name = serializers.CharField()
    quantity = serializers.IntegerField()
    unit_price = serializers.DecimalField(max_digits=12, decimal_places=2)
    line_subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)


class OrderPreviewResponseSerializer(serializers.Serializer):
    items = OrderPreviewItemSerializer(many=True)
    currency = serializers.CharField(max_length=3)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)
    tax_rate_percent = serializers.DecimalField(max_digits=5, decimal_places=2)
    tax_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_price = serializers.DecimalField(max_digits=12, decimal_places=2)
    repeat_days = serializers.IntegerField()
    schedule_subtotal = serializers.DecimalField(max_digits=14, decimal_places=2)
    schedule_tax_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    schedule_total = serializers.DecimalField(max_digits=14, decimal_places=2)


class CartItemWriteSerializer(serializers.Serializer):
    menu_item_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(
        min_value=1,
        max_value=MAX_ORDER_QUANTITY,
    )
    portion_id = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
    )

    def create(self, validated_data):
        return _run_service(
            set_cart_item,
            user=self.context["request"].user,
            **validated_data,
        )


class CartQuantitySerializer(serializers.Serializer):
    quantity = serializers.IntegerField(
        min_value=1,
        max_value=MAX_ORDER_QUANTITY,
    )

    def update(self, instance, validated_data):
        return _run_service(
            update_cart_item_quantity,
            user=self.context["request"].user,
            item_id=instance,
            **validated_data,
        )


class CartItemResponseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    menu_item_id = serializers.IntegerField()
    menu_item_name = serializers.CharField()
    kitchen_id = serializers.IntegerField()
    kitchen_name = serializers.CharField()
    portion_id = serializers.IntegerField(allow_null=True)
    portion_name = serializers.CharField()
    quantity = serializers.IntegerField()
    available = serializers.BooleanField()
    unit_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        allow_null=True,
    )
    line_subtotal = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        allow_null=True,
    )
    unit_weight_g = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        allow_null=True,
    )
    weight_is_estimated = serializers.BooleanField(allow_null=True)
    currency = serializers.CharField(max_length=3)


class CartResponseSerializer(serializers.Serializer):
    items = CartItemResponseSerializer(many=True)
    currency = serializers.CharField(max_length=3)
    all_available = serializers.BooleanField()
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)
    tax_rate_percent = serializers.DecimalField(max_digits=5, decimal_places=2)
    tax_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_price = serializers.DecimalField(max_digits=12, decimal_places=2)


class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = (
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
        read_only_fields = fields


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    kitchen_name = serializers.CharField(source="kitchen.name", read_only=True)
    can_cancel = serializers.SerializerMethodField()
    cancellation_deadline = serializers.SerializerMethodField()
    source_order = serializers.UUIDField(
        source="source_order.public_id",
        read_only=True,
        allow_null=True,
    )

    def get_can_cancel(self, obj):
        return order_can_be_cancelled(obj)

    def get_cancellation_deadline(self, obj):
        return order_cancellation_deadline(obj)

    class Meta:
        model = Order
        fields = (
            "public_id",
            "repeat_group",
            "source_order",
            "kitchen_name",
            "status",
            "payment_method",
            "payment_status",
            "delivery_address",
            "scheduled_for",
            "currency",
            "subtotal",
            "tax_rate_percent",
            "tax_amount",
            "total_price",
            "can_cancel",
            "cancellation_deadline",
            "confirmed_at",
            "cancelled_at",
            "items",
            "created_at",
        )
        read_only_fields = fields

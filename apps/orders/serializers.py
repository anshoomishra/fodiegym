from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.nutrition.models import MenuItem

from .models import Order, OrderItem
from .services import (
    MAX_ORDER_QUANTITY,
    MAX_REPEAT_DAYS,
    create_orders,
    repeat_order,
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

    def validate_items(self, value):
        if len(value) > 20:
            raise serializers.ValidationError(
                "An order can contain at most 20 menu lines."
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

    def create(self, validated_data):
        return _run_service(
            repeat_order,
            source_order=self.context["source_order"],
            user=self.context["request"].user,
            **validated_data,
        )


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
            "nutrition_snapshot",
            "allergens_snapshot",
            "selections_snapshot",
        )
        read_only_fields = fields


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    kitchen_name = serializers.CharField(source="kitchen.name", read_only=True)
    source_order = serializers.UUIDField(
        source="source_order.public_id",
        read_only=True,
        allow_null=True,
    )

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
            "total_price",
            "items",
            "created_at",
        )
        read_only_fields = fields

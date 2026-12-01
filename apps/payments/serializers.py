"""Validate and represent payment API data; keep business operations in services."""

from rest_framework import serializers

from apps.fitness.serializers import FitnessEnrollmentSerializer
from apps.orders.serializers import OrderSerializer
from .models import FitnessPaymentAttempt, OrderPaymentAttempt


class FitnessPaymentOrderSerializer(serializers.Serializer):
    key_id = serializers.CharField()
    order_id = serializers.CharField()
    amount = serializers.IntegerField(min_value=1)
    currency = serializers.CharField()
    description = serializers.CharField()


class FitnessPaymentVerificationInputSerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(max_length=64)
    razorpay_payment_id = serializers.CharField(max_length=64)
    razorpay_signature = serializers.CharField(max_length=256)


class FitnessPaymentVerificationResultSerializer(serializers.Serializer):
    payment_status = serializers.ChoiceField(
        choices=FitnessPaymentAttempt.Status.choices,
    )
    enrollment = FitnessEnrollmentSerializer()


class OrderPaymentOrderSerializer(serializers.Serializer):
    key_id = serializers.CharField()
    order_id = serializers.CharField()
    amount = serializers.IntegerField(min_value=1)
    currency = serializers.CharField()
    description = serializers.CharField()
    deliveries = serializers.IntegerField(min_value=1)


class OrderPaymentVerificationInputSerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(max_length=64)
    razorpay_payment_id = serializers.CharField(max_length=64)
    razorpay_signature = serializers.CharField(max_length=256)


class OrderPaymentVerificationResultSerializer(serializers.Serializer):
    payment_status = serializers.ChoiceField(
        choices=OrderPaymentAttempt.Status.choices,
    )
    orders = OrderSerializer(many=True)

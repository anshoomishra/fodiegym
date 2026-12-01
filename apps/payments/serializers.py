"""Validate and represent payment API data; keep business operations in services."""

from rest_framework import serializers

from apps.fitness.serializers import FitnessEnrollmentSerializer
from .models import FitnessPaymentAttempt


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

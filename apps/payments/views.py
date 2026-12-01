"""Coordinate payment HTTP requests and responses."""

import json

from django.core.exceptions import ValidationError as DjangoValidationError
from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.orders.models import Order
from apps.orders.serializers import OrderSerializer
from .exceptions import (
    PaymentProviderErrorAPIException,
    PaymentProviderUnavailableAPIException,
)
from .services import (
    PaymentProviderError,
    PaymentProviderUnavailable,
    create_order_payment_order,
    process_razorpay_webhook_event,
    verify_order_payment,
    verify_razorpay_webhook_signature,
)
from .serializers import (
    OrderPaymentOrderSerializer,
    OrderPaymentVerificationInputSerializer,
    OrderPaymentVerificationResultSerializer,
)


class OrderPaymentOrderView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, order_public_id):
        order = get_object_or_404(
            Order,
            user=request.user,
            public_id=order_public_id,
        )
        try:
            attempt = create_order_payment_order(
                order=order,
                member=request.user,
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise ValidationError(detail) from exc
        except PaymentProviderUnavailable as exc:
            raise PaymentProviderUnavailableAPIException(str(exc)) from exc
        except PaymentProviderError as exc:
            raise PaymentProviderErrorAPIException(str(exc)) from exc

        response_data = {
            "key_id": settings.RAZORPAY_KEY_ID,
            "order_id": attempt.razorpay_order_id,
            "amount": attempt.amount_paise,
            "currency": attempt.currency,
            "description": f"Meal plan payment ({attempt.orders.count()} deliveries)",
            "deliveries": attempt.orders.count(),
        }
        return Response(OrderPaymentOrderSerializer(response_data).data)


class OrderPaymentVerificationView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, order_public_id):
        serializer = OrderPaymentVerificationInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment_data = serializer.validated_data
        try:
            attempt = verify_order_payment(
                order_public_id=order_public_id,
                member=request.user,
                order_id=payment_data["razorpay_order_id"],
                payment_id=payment_data["razorpay_payment_id"],
                signature=payment_data["razorpay_signature"],
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise ValidationError(detail) from exc
        except PaymentProviderUnavailable as exc:
            raise PaymentProviderUnavailableAPIException(str(exc)) from exc
        except PaymentProviderError as exc:
            raise PaymentProviderErrorAPIException(str(exc)) from exc

        response_data = {
            "payment_status": attempt.status,
            "orders": OrderSerializer(
                attempt.orders.order_by("scheduled_for"),
                many=True,
            ).data,
        }
        return Response(
            OrderPaymentVerificationResultSerializer(response_data).data,
        )


class RazorpayWebhookView(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)

    def post(self, request):
        signature = request.headers.get("X-Razorpay-Signature", "")
        try:
            verify_razorpay_webhook_signature(
                body=request.body,
                signature=signature,
            )
        except PaymentProviderUnavailable as exc:
            raise PaymentProviderUnavailableAPIException(str(exc)) from exc
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise ValidationError(detail) from exc

        try:
            payload = json.loads(request.body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValidationError("The webhook body must be valid JSON.") from exc
        if not isinstance(payload, dict):
            raise ValidationError("The webhook body must be a JSON object.")

        try:
            processed = process_razorpay_webhook_event(payload=payload)
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise ValidationError(detail) from exc
        except PaymentProviderUnavailable as exc:
            raise PaymentProviderUnavailableAPIException(str(exc)) from exc
        except PaymentProviderError as exc:
            raise PaymentProviderErrorAPIException(str(exc)) from exc
        return Response(
            {"received": True, "processed": processed},
            status=status.HTTP_200_OK,
        )

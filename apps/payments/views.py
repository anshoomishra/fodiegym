"""Coordinate payment HTTP requests and responses."""

import json

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .exceptions import (
    PaymentProviderErrorAPIException,
    PaymentProviderUnavailableAPIException,
)
from .services import (
    PaymentProviderError,
    PaymentProviderUnavailable,
    process_razorpay_webhook_event,
    verify_razorpay_webhook_signature,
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

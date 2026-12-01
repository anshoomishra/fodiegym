"""Payment business operations; use transaction.atomic() for critical multi-write work."""

import hashlib
import hmac
import logging
import uuid
from urllib.parse import quote

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.fitness.models import FitnessEnrollment
from apps.fitness.services import activate_enrollment_after_payment
from apps.orders.models import Order

from .models import (
    FitnessPaymentAttempt,
    OrderPaymentAttempt,
    OrderRefund,
)

logger = logging.getLogger(__name__)


class PaymentProviderUnavailable(Exception):
    """Raised when Razorpay credentials have not been configured."""


class PaymentProviderError(Exception):
    """Raised when a Razorpay operation cannot be completed."""


def razorpay_request(*, method, path, reference, data=None, headers=None):
    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        raise PaymentProviderUnavailable(
            "Razorpay is not configured. Contact the platform administrator."
        )
    try:
        request_options = {
            "auth": (settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
            "json": data,
            "timeout": (3, 10),
        }
        if headers:
            request_options["headers"] = headers
        response = requests.request(
            method,
            f"https://api.razorpay.com/v1/{path}",
            **request_options,
        )
        response.raise_for_status()
        result = response.json()
    except requests.exceptions.RequestException as exc:
        logger.warning(
            "Razorpay request failed for payment reference %s",
            reference,
        )
        raise PaymentProviderError(
            "The payment provider could not complete the request. Please try again."
        ) from exc
    if not isinstance(result, dict):
        logger.error(
            "Razorpay returned an invalid response for payment reference %s",
            reference,
        )
        raise PaymentProviderError(
            "The payment provider returned an invalid response. Please try again."
        )
    return result


@transaction.atomic
def create_fitness_payment_order(*, enrollment):
    enrollment = (
        FitnessEnrollment.objects.select_for_update()
        .select_related("program")
        .get(pk=enrollment.pk)
    )
    if (
        enrollment.status != FitnessEnrollment.Status.PENDING_PAYMENT
        or enrollment.payment_status != FitnessEnrollment.PaymentStatus.PENDING
    ):
        raise ValidationError("This enrollment is not awaiting payment.")
    if enrollment.program.currency != "INR":
        raise ValidationError("Razorpay fitness payments currently support INR only.")

    existing_attempt = (
        FitnessPaymentAttempt.objects.filter(
            enrollment=enrollment,
            status=FitnessPaymentAttempt.Status.CREATED,
        )
        .order_by("-created_at")
        .first()
    )
    if existing_attempt is not None:
        return existing_attempt

    amount_paise = int(enrollment.price_at_enrollment * 100)
    if amount_paise <= 0:
        raise ValidationError("A Razorpay order requires a positive plan price.")

    receipt = f"fit-{enrollment.pk}-{uuid.uuid4().hex[:16]}"
    provider_order = razorpay_request(
        method="POST",
        path="orders",
        reference=f"fitness enrollment {enrollment.pk}",
        data={
            "amount": amount_paise,
            "currency": "INR",
            "receipt": receipt,
            "notes": {"fitness_enrollment_id": str(enrollment.pk)},
        },
    )

    order_id = provider_order.get("id")
    if (
        not order_id
        or provider_order.get("amount") != amount_paise
        or provider_order.get("currency") != "INR"
    ):
        logger.error(
            "Razorpay returned an invalid order for fitness enrollment %s",
            enrollment.pk,
        )
        raise PaymentProviderError(
            "The payment provider returned an invalid order. Please try again."
        )

    return FitnessPaymentAttempt.objects.create(
        enrollment=enrollment,
        razorpay_order_id=order_id,
        amount_paise=amount_paise,
        currency="INR",
    )


def _verify_checkout_signature(*, order_id, payment_id, signature):
    secret = settings.RAZORPAY_KEY_SECRET
    if not secret:
        raise PaymentProviderUnavailable(
            "Razorpay is not configured. Contact the platform administrator."
        )
    message = f"{order_id}|{payment_id}".encode("utf-8")
    expected_signature = hmac.new(
        secret.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected_signature, signature):
        raise ValidationError("The Razorpay payment signature is invalid.")


def _validate_provider_payment(payment, attempt):
    if (
        payment.get("order_id") != attempt.razorpay_order_id
        or payment.get("amount") != attempt.amount_paise
        or payment.get("currency") != attempt.currency
    ):
        raise ValidationError("The payment details do not match this enrollment.")


@transaction.atomic
def _record_captured_payment(*, attempt, payment_id):
    attempt = FitnessPaymentAttempt.objects.select_for_update().select_related(
        "enrollment__program"
    ).get(pk=attempt.pk)
    if attempt.status in (
        FitnessPaymentAttempt.Status.PAID,
        FitnessPaymentAttempt.Status.REFUND_REQUIRED,
    ):
        if attempt.razorpay_payment_id == payment_id:
            return attempt
        raise ValidationError("A different payment is already recorded for this order.")

    enrollment = FitnessEnrollment.objects.select_for_update().get(
        pk=attempt.enrollment_id
    )
    if (
        enrollment.status == FitnessEnrollment.Status.PENDING_PAYMENT
        and enrollment.payment_status == FitnessEnrollment.PaymentStatus.PENDING
    ):
        activate_enrollment_after_payment(enrollment=enrollment)
        attempt.status = FitnessPaymentAttempt.Status.PAID
    else:
        attempt.status = FitnessPaymentAttempt.Status.REFUND_REQUIRED
        logger.error(
            "Captured Razorpay payment requires reconciliation for enrollment %s",
            enrollment.pk,
        )

    attempt.razorpay_payment_id = payment_id
    attempt.save(
        update_fields=("razorpay_payment_id", "status", "updated_at"),
    )
    return attempt


@transaction.atomic
def verify_fitness_payment(
    *,
    enrollment,
    member,
    order_id,
    payment_id,
    signature,
):
    attempt = (
        FitnessPaymentAttempt.objects.select_for_update()
        .select_related("enrollment__program")
        .filter(
            enrollment=enrollment,
            enrollment__member=member,
            razorpay_order_id=order_id,
        )
        .first()
    )
    if attempt is None:
        raise ValidationError("No matching payment order was found for this enrollment.")

    _verify_checkout_signature(
        order_id=order_id,
        payment_id=payment_id,
        signature=signature,
    )
    provider_payment = razorpay_request(
        method="GET",
        path=f"payments/{quote(payment_id, safe='')}",
        enrollment_id=enrollment.pk,
    )

    _validate_provider_payment(provider_payment, attempt)
    provider_status = provider_payment.get("status")
    if provider_status == "captured":
        return _record_captured_payment(attempt=attempt, payment_id=payment_id)
    if provider_status == "failed":
        attempt.status = FitnessPaymentAttempt.Status.FAILED
        attempt.save(update_fields=("status", "updated_at"))
    return attempt


def verify_razorpay_webhook_signature(*, body, signature):
    secret = settings.RAZORPAY_WEBHOOK_SECRET
    if not secret:
        raise PaymentProviderUnavailable(
            "Razorpay webhooks are not configured. Contact the platform administrator."
        )
    expected_signature = hmac.new(
        secret.encode("utf-8"),
        body,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected_signature, signature):
        raise ValidationError("The Razorpay webhook signature is invalid.")


@transaction.atomic
def process_razorpay_webhook_event(*, payload):
    event = payload.get("event")
    if event not in ("payment.captured", "payment.failed"):
        return False

    entity = (
        payload.get("payload", {})
        .get("payment", {})
        .get("entity", {})
    )
    order_id = entity.get("order_id")
    payment_id = entity.get("id")
    if not order_id or not payment_id:
        raise ValidationError("The Razorpay payment event is incomplete.")

    attempt = (
        FitnessPaymentAttempt.objects.select_for_update()
        .filter(razorpay_order_id=order_id)
        .first()
    )
    if attempt is None:
        logger.info("Ignoring an untracked Razorpay order in a payment webhook.")
        return False

    _validate_provider_payment(entity, attempt)
    if event == "payment.captured":
        if entity.get("status") != "captured":
            raise ValidationError("The Razorpay capture event is not captured.")
        _record_captured_payment(attempt=attempt, payment_id=payment_id)
    else:
        if entity.get("status") != "failed":
            raise ValidationError("The Razorpay failure event is not failed.")
        if attempt.status == FitnessPaymentAttempt.Status.CREATED:
            attempt.status = FitnessPaymentAttempt.Status.FAILED
            attempt.save(update_fields=("status", "updated_at"))
    return True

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
        raise ValidationError("The payment details do not match this payment order.")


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
        reference=f"fitness enrollment {enrollment.pk}",
    )

    _validate_provider_payment(provider_payment, attempt)
    provider_status = provider_payment.get("status")
    if provider_status == "captured":
        return _record_captured_payment(attempt=attempt, payment_id=payment_id)
    if provider_status == "failed":
        attempt.status = FitnessPaymentAttempt.Status.FAILED
        attempt.save(update_fields=("status", "updated_at"))
    return attempt


@transaction.atomic
def create_order_payment_order(*, order, member):
    order = Order.objects.select_for_update().filter(
        pk=order.pk,
        user=member,
    ).first()
    if order is None:
        raise ValidationError("Order not found.")

    orders_query = Order.objects.select_for_update().filter(user=member)
    if order.repeat_group:
        orders_query = orders_query.filter(repeat_group=order.repeat_group)
    else:
        orders_query = orders_query.filter(pk=order.pk)
    orders = list(orders_query.order_by("pk"))

    if not orders or any(
        item.payment_method != Order.PaymentMethod.PREPAID
        or item.status != Order.Status.PENDING_PAYMENT
        or item.payment_status != Order.PaymentStatus.PENDING
        for item in orders
    ):
        raise ValidationError("This order schedule is not awaiting payment.")
    if len({item.currency for item in orders}) != 1 or orders[0].currency != "INR":
        raise ValidationError("Razorpay order payments currently support INR only.")

    order_ids = {item.pk for item in orders}
    existing_attempts = (
        OrderPaymentAttempt.objects.filter(
            orders__in=orders,
            status=OrderPaymentAttempt.Status.CREATED,
        )
        .distinct()
        .order_by("-created_at")
    )
    for existing_attempt in existing_attempts:
        if set(existing_attempt.orders.values_list("pk", flat=True)) == order_ids:
            return existing_attempt

    amount_paise = sum(int(item.total_price * 100) for item in orders)
    if amount_paise <= 0:
        raise ValidationError("A Razorpay order requires a positive order total.")

    receipt = f"ord-{order.pk}-{uuid.uuid4().hex[:12]}"
    provider_order = razorpay_request(
        method="POST",
        path="orders",
        reference=f"food order {order.public_id}",
        data={
            "amount": amount_paise,
            "currency": "INR",
            "receipt": receipt,
            "notes": {"delivery_count": str(len(orders))},
        },
    )
    provider_order_id = provider_order.get("id")
    if (
        not provider_order_id
        or provider_order.get("amount") != amount_paise
        or provider_order.get("currency") != "INR"
    ):
        logger.error(
            "Razorpay returned an invalid order for food order %s",
            order.public_id,
        )
        raise PaymentProviderError(
            "The payment provider returned an invalid order. Please try again."
        )

    attempt = OrderPaymentAttempt.objects.create(
        razorpay_order_id=provider_order_id,
        amount_paise=amount_paise,
        currency="INR",
    )
    attempt.orders.set(orders)
    return attempt


@transaction.atomic
def _record_captured_order_payment(*, attempt, payment_id):
    order_ids = list(attempt.orders.values_list("pk", flat=True))
    orders = list(
        Order.objects.select_for_update()
        .filter(pk__in=order_ids)
        .order_by("pk")
    )
    attempt = OrderPaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
    if attempt.razorpay_payment_id == payment_id:
        return attempt
    if attempt.razorpay_payment_id:
        raise ValidationError("A different payment is already recorded for this order.")
    if not orders:
        raise ValidationError("The payment order has no associated food orders.")

    if all(
        order.status == Order.Status.PENDING_PAYMENT
        and order.payment_status == Order.PaymentStatus.PENDING
        for order in orders
    ):
        now = timezone.now()
        Order.objects.filter(pk__in=[order.pk for order in orders]).update(
            status=Order.Status.CONFIRMED,
            payment_status=Order.PaymentStatus.PAID,
            confirmed_at=now,
            updated_at=now,
        )
        attempt.status = OrderPaymentAttempt.Status.PAID
    else:
        now = timezone.now()
        for order in orders:
            if order.status == Order.Status.PENDING_PAYMENT:
                order.status = Order.Status.CANCELLED
                order.cancelled_at = now
            if order.status == Order.Status.CANCELLED:
                order.payment_status = Order.PaymentStatus.REFUND_PENDING
            order.save(
                update_fields=(
                    "status",
                    "payment_status",
                    "cancelled_at",
                    "updated_at",
                ),
            )
        attempt.status = OrderPaymentAttempt.Status.REFUND_PENDING

    attempt.razorpay_payment_id = payment_id
    attempt.save(
        update_fields=("razorpay_payment_id", "status", "updated_at"),
    )

    if attempt.status == OrderPaymentAttempt.Status.REFUND_PENDING:
        queue_order_refund(
            payment_attempt=attempt,
            orders=orders,
            amount_paise=attempt.amount_paise,
        )
    return attempt


@transaction.atomic
def _record_failed_order_payment(*, attempt):
    order_ids = list(attempt.orders.values_list("pk", flat=True))
    list(
        Order.objects.select_for_update()
        .filter(pk__in=order_ids)
        .order_by("pk")
    )
    attempt = OrderPaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
    if attempt.status == OrderPaymentAttempt.Status.CREATED:
        attempt.status = OrderPaymentAttempt.Status.FAILED
        attempt.save(update_fields=("status", "updated_at"))
    return attempt


@transaction.atomic
def verify_order_payment(
    *,
    order_public_id,
    member,
    order_id,
    payment_id,
    signature,
):
    attempt = (
        OrderPaymentAttempt.objects.filter(
            orders__public_id=order_public_id,
            orders__user=member,
            razorpay_order_id=order_id,
        )
        .first()
    )
    if attempt is None:
        raise ValidationError("No matching payment order was found for this order.")

    list(
        Order.objects.select_for_update()
        .filter(payment_attempts=attempt)
        .order_by("pk")
    )
    attempt = OrderPaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
    _verify_checkout_signature(
        order_id=order_id,
        payment_id=payment_id,
        signature=signature,
    )
    provider_payment = razorpay_request(
        method="GET",
        path=f"payments/{quote(payment_id, safe='')}",
        reference=f"food order {order_public_id}",
    )
    _validate_provider_payment(provider_payment, attempt)
    provider_status = provider_payment.get("status")
    if provider_status == "captured":
        return _record_captured_order_payment(
            attempt=attempt,
            payment_id=payment_id,
        )
    if provider_status == "failed" and attempt.status == OrderPaymentAttempt.Status.CREATED:
        attempt.status = OrderPaymentAttempt.Status.FAILED
        attempt.save(update_fields=("status", "updated_at"))
    return attempt


@transaction.atomic
def queue_order_refund(*, payment_attempt, orders, amount_paise):
    order_ids = {order.pk for order in orders}
    locked_orders = list(
        Order.objects.select_for_update()
        .filter(pk__in=order_ids)
        .order_by("pk")
    )
    payment_attempt = OrderPaymentAttempt.objects.select_for_update().get(
        pk=payment_attempt.pk,
    )
    if not order_ids or amount_paise <= 0:
        raise ValidationError("A refund requires orders and a positive amount.")
    if {order.pk for order in locked_orders} != order_ids:
        raise ValidationError("A refund includes an order that no longer exists.")
    if amount_paise > payment_attempt.amount_paise:
        raise ValidationError("The refund amount exceeds the captured payment.")

    refunds = list(
        payment_attempt.refunds.select_for_update().prefetch_related("orders")
    )
    for existing_refund in refunds:
        existing_order_ids = set(
            existing_refund.orders.values_list("pk", flat=True)
        )
        if (
            existing_order_ids == order_ids
            and existing_refund.amount_paise == amount_paise
            and existing_refund.status != OrderRefund.Status.FAILED
        ):
            return existing_refund

    reserved_amount = sum(
        refund.amount_paise
        for refund in refunds
        if refund.status != OrderRefund.Status.FAILED
    )
    if reserved_amount + amount_paise > payment_attempt.amount_paise:
        raise ValidationError("Refunds cannot exceed the captured payment.")

    refund = OrderRefund.objects.create(
        payment_attempt=payment_attempt,
        idempotency_key=uuid.uuid4(),
        amount_paise=amount_paise,
    )
    refund.orders.set(locked_orders)
    payment_attempt.status = OrderPaymentAttempt.Status.REFUND_PENDING
    payment_attempt.save(update_fields=("status", "updated_at"))
    for order in locked_orders:
        if order.status == Order.Status.CANCELLED:
            order.payment_status = Order.PaymentStatus.REFUND_PENDING
            order.save(update_fields=("payment_status", "updated_at"))

    from .tasks import process_order_refund

    transaction.on_commit(lambda: process_order_refund.delay(refund.pk))
    return refund


@transaction.atomic
def _apply_order_refund_status(refund):
    payment_status = {
        OrderRefund.Status.PENDING: Order.PaymentStatus.REFUND_PENDING,
        OrderRefund.Status.PROCESSED: Order.PaymentStatus.REFUNDED,
        OrderRefund.Status.FAILED: Order.PaymentStatus.REFUND_REQUIRED,
        OrderRefund.Status.REQUIRES_ACTION: Order.PaymentStatus.REFUND_REQUIRED,
    }[refund.status]
    orders = list(refund.orders.select_for_update())
    for order in orders:
        if order.status == Order.Status.CANCELLED:
            order.payment_status = payment_status
            order.save(update_fields=("payment_status", "updated_at"))

    attempt = OrderPaymentAttempt.objects.select_for_update().get(
        pk=refund.payment_attempt_id,
    )
    refunds = list(attempt.refunds.all())
    processed_amount = sum(
        item.amount_paise
        for item in refunds
        if item.status == OrderRefund.Status.PROCESSED
    )
    if processed_amount >= attempt.amount_paise:
        attempt.status = OrderPaymentAttempt.Status.REFUNDED
    elif any(
        item.status in (
            OrderRefund.Status.FAILED,
            OrderRefund.Status.REQUIRES_ACTION,
        )
        for item in refunds
    ):
        attempt.status = OrderPaymentAttempt.Status.REFUND_REQUIRED
    elif any(item.status == OrderRefund.Status.PENDING for item in refunds):
        attempt.status = OrderPaymentAttempt.Status.REFUND_PENDING
    else:
        attempt.status = OrderPaymentAttempt.Status.PAID
    attempt.save(update_fields=("status", "updated_at"))


@transaction.atomic
def process_order_refund(*, refund_id):
    refund = (
        OrderRefund.objects.select_related("payment_attempt")
        .filter(pk=refund_id)
        .first()
    )
    if refund is None:
        return False
    order_ids = list(refund.orders.values_list("pk", flat=True))
    list(
        Order.objects.select_for_update()
        .filter(pk__in=order_ids)
        .order_by("pk")
    )
    attempt = OrderPaymentAttempt.objects.select_for_update().get(
        pk=refund.payment_attempt_id,
    )
    refund = (
        OrderRefund.objects.select_for_update()
        .select_related("payment_attempt")
        .get(pk=refund.pk)
    )
    if refund.status in (OrderRefund.Status.PROCESSED, OrderRefund.Status.FAILED):
        return refund.status == OrderRefund.Status.PROCESSED

    if not attempt.razorpay_payment_id:
        refund.status = OrderRefund.Status.REQUIRES_ACTION
        refund.save(update_fields=("status", "updated_at"))
        _apply_order_refund_status(refund)
        return False

    try:
        provider_refund = razorpay_request(
            method="POST",
            path=(
                f"payments/{quote(attempt.razorpay_payment_id, safe='')}/refund"
            ),
            reference=f"order refund {refund.pk}",
            data={
                "amount": refund.amount_paise,
                "speed": "normal",
                "receipt": str(refund.idempotency_key),
            },
            headers={
                "X-Refund-Idempotency": str(refund.idempotency_key),
            },
        )
    except (PaymentProviderError, PaymentProviderUnavailable):
        refund.status = OrderRefund.Status.REQUIRES_ACTION
        refund.save(update_fields=("status", "updated_at"))
        _apply_order_refund_status(refund)
        return False

    provider_refund_id = provider_refund.get("id")
    if (
        not provider_refund_id
        or provider_refund.get("payment_id") != attempt.razorpay_payment_id
        or provider_refund.get("amount") != refund.amount_paise
    ):
        logger.error("Razorpay returned an invalid response for order refund %s", refund.pk)
        refund.status = OrderRefund.Status.REQUIRES_ACTION
    elif provider_refund.get("status") == "processed":
        refund.status = OrderRefund.Status.PROCESSED
    elif provider_refund.get("status") in ("pending", "created"):
        refund.status = OrderRefund.Status.PENDING
    elif provider_refund.get("status") == "failed":
        refund.status = OrderRefund.Status.FAILED
    else:
        logger.error("Razorpay returned an unknown status for order refund %s", refund.pk)
        refund.status = OrderRefund.Status.REQUIRES_ACTION

    if provider_refund_id:
        refund.razorpay_refund_id = provider_refund_id
    refund.save(
        update_fields=("razorpay_refund_id", "status", "updated_at"),
    )
    _apply_order_refund_status(refund)
    return refund.status in (
        OrderRefund.Status.PENDING,
        OrderRefund.Status.PROCESSED,
    )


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
    if event in ("refund.created", "refund.processed", "refund.failed"):
        return _process_order_refund_webhook(event=event, payload=payload)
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

    fitness_attempt = (
        FitnessPaymentAttempt.objects.select_for_update()
        .filter(razorpay_order_id=order_id)
        .first()
    )
    if fitness_attempt is not None:
        _validate_provider_payment(entity, fitness_attempt)
        if event == "payment.captured":
            if entity.get("status") != "captured":
                raise ValidationError("The Razorpay capture event is not captured.")
            _record_captured_payment(
                attempt=fitness_attempt,
                payment_id=payment_id,
            )
        else:
            if entity.get("status") != "failed":
                raise ValidationError("The Razorpay failure event is not failed.")
            if fitness_attempt.status == FitnessPaymentAttempt.Status.CREATED:
                fitness_attempt.status = FitnessPaymentAttempt.Status.FAILED
                fitness_attempt.save(update_fields=("status", "updated_at"))
        return True

    order_attempt = (
        OrderPaymentAttempt.objects.filter(razorpay_order_id=order_id).first()
    )
    if order_attempt is None:
        logger.info("Ignoring an untracked Razorpay order in a payment webhook.")
        return False

    _validate_provider_payment(entity, order_attempt)
    if event == "payment.captured":
        if entity.get("status") != "captured":
            raise ValidationError("The Razorpay capture event is not captured.")
        _record_captured_order_payment(
            attempt=order_attempt,
            payment_id=payment_id,
        )
    else:
        if entity.get("status") != "failed":
            raise ValidationError("The Razorpay failure event is not failed.")
        _record_failed_order_payment(attempt=order_attempt)
    return True


@transaction.atomic
def _process_order_refund_webhook(*, event, payload):
    entity = (
        payload.get("payload", {})
        .get("refund", {})
        .get("entity", {})
    )
    refund_id = entity.get("id")
    receipt = entity.get("receipt")
    if not refund_id and not receipt:
        raise ValidationError("The Razorpay refund event is incomplete.")

    refund = None
    if refund_id:
        refund = (
            OrderRefund.objects.select_related("payment_attempt")
            .filter(razorpay_refund_id=refund_id)
            .first()
        )
    if refund is None and receipt:
        try:
            idempotency_key = uuid.UUID(str(receipt))
        except (TypeError, ValueError):
            idempotency_key = None
        if idempotency_key is not None:
            refund = (
                OrderRefund.objects.select_related("payment_attempt")
                .filter(idempotency_key=idempotency_key)
                .first()
            )
    if refund is None:
        return False

    order_ids = list(refund.orders.values_list("pk", flat=True))
    list(
        Order.objects.select_for_update()
        .filter(pk__in=order_ids)
        .order_by("pk")
    )
    attempt = OrderPaymentAttempt.objects.select_for_update().get(
        pk=refund.payment_attempt_id,
    )
    refund = (
        OrderRefund.objects.select_for_update()
        .select_related("payment_attempt")
        .get(pk=refund.pk)
    )
    if (
        entity.get("payment_id") != attempt.razorpay_payment_id
        or entity.get("amount") != refund.amount_paise
    ):
        raise ValidationError("The Razorpay refund details do not match this refund.")
    if refund.status in (OrderRefund.Status.PROCESSED, OrderRefund.Status.FAILED):
        return True
    if event == "refund.failed":
        if entity.get("status") != "failed":
            raise ValidationError("The Razorpay refund failure event is invalid.")
        refund.status = OrderRefund.Status.FAILED
    elif event == "refund.processed":
        if entity.get("status") != "processed":
            raise ValidationError("The Razorpay refund event is not processed.")
        refund.status = OrderRefund.Status.PROCESSED
    else:
        refund.status = (
            OrderRefund.Status.PROCESSED
            if entity.get("status") == "processed"
            else OrderRefund.Status.PENDING
        )
    if refund_id:
        refund.razorpay_refund_id = refund_id
    refund.save(
        update_fields=("razorpay_refund_id", "status", "updated_at"),
    )
    _apply_order_refund_status(refund)
    return True

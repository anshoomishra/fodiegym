import hashlib
import hmac
import json
from decimal import Decimal
from unittest.mock import Mock

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.fitness.models import FitnessEnrollment, FitnessProgram
from apps.gyms.models import Gym
from apps.gyms.services import create_gym
from apps.orders.models import Order
from apps.orders.tests import make_published_item, order_payload

from .models import FitnessPaymentAttempt, OrderPaymentAttempt, OrderRefund
from .services import (
    process_order_refund,
    process_razorpay_webhook_event,
    razorpay_request,
)

pytestmark = pytest.mark.django_db


def create_pending_fitness_enrollment():
    owner = User.objects.create_user(
        email="owner@example.com",
        password="Secure-Password-903!",
    )
    member = User.objects.create_user(
        email="member@example.com",
        password="Secure-Password-903!",
    )
    gym = create_gym(
        owner=owner,
        data={
            "name": "Kanpur Payment Test Gym",
            "address": "1 Fitness Road",
            "city": "Kanpur",
            "state": "Uttar Pradesh",
        },
    )
    gym.status = Gym.Status.ACTIVE
    gym.save(update_fields=("status",))
    program = FitnessProgram.objects.create(
        gym=gym,
        trainer=owner,
        title="Paid Strength Program",
        goal=FitnessProgram.Goal.MUSCLE_BUILDING,
        duration_days=28,
        subscription_price=Decimal("499.00"),
        currency="INR",
        status=FitnessProgram.Status.PUBLISHED,
    )
    enrollment = FitnessEnrollment.objects.create(
        program=program,
        member=member,
        status=FitnessEnrollment.Status.PENDING_PAYMENT,
        payment_status=FitnessEnrollment.PaymentStatus.PENDING,
        price_at_enrollment=Decimal("499.00"),
    )
    client = APIClient()
    client.force_authenticate(member)
    return member, enrollment, client


def create_pending_order_schedule(*, repeat_days=1):
    member = User.objects.create_user(
        email="order-payment-member@example.com",
        password="Secure-Password-903!",
    )
    menu_item = make_published_item()
    client = APIClient()
    client.force_authenticate(member)
    response = client.post(
        "/api/v1/orders/",
        order_payload(
            menu_item,
            payment_method="prepaid",
            repeat_days=repeat_days,
        ),
        format="json",
    )
    assert response.status_code == 201
    return member, response.data, client


def razorpay_signature(secret, order_id, payment_id):
    message = f"{order_id}|{payment_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def webhook_signature(secret, body):
    return hmac.new(
        secret.encode("utf-8"),
        body,
        hashlib.sha256,
    ).hexdigest()


def test_member_can_create_and_reuse_a_razorpay_order(monkeypatch):
    _, enrollment, client = create_pending_fitness_enrollment()
    gateway = Mock(
        return_value={
            "id": "order_fit_123",
            "amount": 49900,
            "currency": "INR",
        }
    )
    monkeypatch.setattr("apps.payments.services.razorpay_request", gateway)

    with override_settings(RAZORPAY_KEY_ID="rzp_test_public"):
        first = client.post(
            f"/api/v1/fitness/enrollments/{enrollment.pk}/create-payment/",
            {},
            format="json",
        )
        second = client.post(
            f"/api/v1/fitness/enrollments/{enrollment.pk}/create-payment/",
            {},
            format="json",
        )

    assert first.status_code == 200
    assert first.data == {
        "key_id": "rzp_test_public",
        "order_id": "order_fit_123",
        "amount": 49900,
        "currency": "INR",
        "description": "Paid Strength Program",
    }
    assert second.data["order_id"] == first.data["order_id"]
    assert gateway.call_count == 1
    assert gateway.call_args.kwargs["data"]["amount"] == 49900
    assert FitnessPaymentAttempt.objects.get().amount_paise == 49900


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_public",
    RAZORPAY_KEY_SECRET="test-secret",
)
def test_razorpay_request_uses_server_credentials_and_timeout(monkeypatch):
    response = Mock()
    response.json.return_value = {"id": "order_remote"}
    request = Mock(return_value=response)
    monkeypatch.setattr("apps.payments.services.requests.request", request)

    result = razorpay_request(
        method="POST",
        path="orders",
        reference="fitness enrollment 17",
        data={"amount": 49900, "currency": "INR"},
    )

    assert result == {"id": "order_remote"}
    request.assert_called_once_with(
        "POST",
        "https://api.razorpay.com/v1/orders",
        auth=("rzp_test_public", "test-secret"),
        json={"amount": 49900, "currency": "INR"},
        timeout=(3, 10),
    )


@override_settings(RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
def test_payment_order_is_unavailable_without_razorpay_credentials():
    _, enrollment, client = create_pending_fitness_enrollment()

    response = client.post(
        f"/api/v1/fitness/enrollments/{enrollment.pk}/create-payment/",
        {},
        format="json",
    )

    assert response.status_code == 503
    assert FitnessPaymentAttempt.objects.count() == 0


def test_member_cannot_create_payment_for_another_members_enrollment(monkeypatch):
    _, enrollment, _ = create_pending_fitness_enrollment()
    stranger = User.objects.create_user(
        email="stranger@example.com",
        password="Secure-Password-903!",
    )
    client = APIClient()
    client.force_authenticate(stranger)
    gateway = Mock()
    monkeypatch.setattr("apps.payments.services.razorpay_request", gateway)

    response = client.post(
        f"/api/v1/fitness/enrollments/{enrollment.pk}/create-payment/",
        {},
        format="json",
    )

    assert response.status_code == 404
    gateway.assert_not_called()


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_public",
    RAZORPAY_KEY_SECRET="test-secret",
)
def test_verified_captured_payment_activates_enrollment(monkeypatch):
    _, enrollment, client = create_pending_fitness_enrollment()
    attempt = FitnessPaymentAttempt.objects.create(
        enrollment=enrollment,
        razorpay_order_id="order_fit_456",
        amount_paise=49900,
        currency="INR",
    )
    gateway = Mock(
        return_value={
            "id": "pay_fit_456",
            "order_id": "order_fit_456",
            "amount": 49900,
            "currency": "INR",
            "status": "captured",
        }
    )
    monkeypatch.setattr("apps.payments.services.razorpay_request", gateway)
    signature = razorpay_signature(
        "test-secret",
        "order_fit_456",
        "pay_fit_456",
    )

    response = client.post(
        f"/api/v1/fitness/enrollments/{enrollment.pk}/verify-payment/",
        {
            "razorpay_order_id": "order_fit_456",
            "razorpay_payment_id": "pay_fit_456",
            "razorpay_signature": signature,
        },
        format="json",
    )

    enrollment.refresh_from_db()
    attempt.refresh_from_db()
    assert response.status_code == 200
    assert response.data["payment_status"] == FitnessPaymentAttempt.Status.PAID
    assert response.data["enrollment"]["status"] == FitnessEnrollment.Status.ACTIVE
    assert enrollment.payment_status == FitnessEnrollment.PaymentStatus.PAID
    assert enrollment.start_date is not None
    assert attempt.razorpay_payment_id == "pay_fit_456"


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_public",
    RAZORPAY_KEY_SECRET="test-secret",
)
def test_invalid_checkout_signature_does_not_fetch_or_activate(monkeypatch):
    _, enrollment, client = create_pending_fitness_enrollment()
    FitnessPaymentAttempt.objects.create(
        enrollment=enrollment,
        razorpay_order_id="order_fit_789",
        amount_paise=49900,
        currency="INR",
    )
    gateway = Mock()
    monkeypatch.setattr("apps.payments.services.razorpay_request", gateway)

    response = client.post(
        f"/api/v1/fitness/enrollments/{enrollment.pk}/verify-payment/",
        {
            "razorpay_order_id": "order_fit_789",
            "razorpay_payment_id": "pay_fit_789",
            "razorpay_signature": "invalid",
        },
        format="json",
    )

    enrollment.refresh_from_db()
    assert response.status_code == 400
    assert enrollment.status == FitnessEnrollment.Status.PENDING_PAYMENT
    gateway.assert_not_called()


@override_settings(RAZORPAY_WEBHOOK_SECRET="webhook-secret")
def test_signed_capture_webhook_activates_and_is_idempotent():
    _, enrollment, _ = create_pending_fitness_enrollment()
    attempt = FitnessPaymentAttempt.objects.create(
        enrollment=enrollment,
        razorpay_order_id="order_webhook_123",
        amount_paise=49900,
        currency="INR",
    )
    payload = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_webhook_123",
                    "order_id": "order_webhook_123",
                    "amount": 49900,
                    "currency": "INR",
                    "status": "captured",
                }
            }
        },
    }

    assert process_razorpay_webhook_event(payload=payload) is True
    assert process_razorpay_webhook_event(payload=payload) is True

    enrollment.refresh_from_db()
    attempt.refresh_from_db()
    assert enrollment.status == FitnessEnrollment.Status.ACTIVE
    assert enrollment.payment_status == FitnessEnrollment.PaymentStatus.PAID
    assert attempt.status == FitnessPaymentAttempt.Status.PAID
    assert attempt.razorpay_payment_id == "pay_webhook_123"


@override_settings(RAZORPAY_WEBHOOK_SECRET="webhook-secret")
def test_webhook_endpoint_checks_signature_and_records_capture():
    _, enrollment, _ = create_pending_fitness_enrollment()
    attempt = FitnessPaymentAttempt.objects.create(
        enrollment=enrollment,
        razorpay_order_id="order_http_123",
        amount_paise=49900,
        currency="INR",
    )
    payload = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_http_123",
                    "order_id": "order_http_123",
                    "amount": 49900,
                    "currency": "INR",
                    "status": "captured",
                }
            }
        },
    }
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    client = APIClient()
    invalid = client.post(
        "/api/v1/payments/razorpay/webhook/",
        body,
        content_type="application/json",
        HTTP_X_RAZORPAY_SIGNATURE="invalid",
    )
    valid = client.post(
        "/api/v1/payments/razorpay/webhook/",
        body,
        content_type="application/json",
        HTTP_X_RAZORPAY_SIGNATURE=webhook_signature("webhook-secret", body),
    )

    enrollment.refresh_from_db()
    attempt.refresh_from_db()
    assert invalid.status_code == 400
    assert valid.status_code == 200
    assert valid.data == {"received": True, "processed": True}
    assert enrollment.status == FitnessEnrollment.Status.ACTIVE
    assert attempt.status == FitnessPaymentAttempt.Status.PAID


def test_captured_payment_for_cancelled_enrollment_is_flagged_for_refund():
    _, enrollment, _ = create_pending_fitness_enrollment()
    enrollment.status = FitnessEnrollment.Status.CANCELLED
    enrollment.save(update_fields=("status",))
    attempt = FitnessPaymentAttempt.objects.create(
        enrollment=enrollment,
        razorpay_order_id="order_cancelled_123",
        amount_paise=49900,
        currency="INR",
    )
    payload = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_cancelled_123",
                    "order_id": "order_cancelled_123",
                    "amount": 49900,
                    "currency": "INR",
                    "status": "captured",
                }
            }
        },
    }

    process_razorpay_webhook_event(payload=payload)

    enrollment.refresh_from_db()
    attempt.refresh_from_db()
    assert enrollment.status == FitnessEnrollment.Status.CANCELLED
    assert attempt.status == FitnessPaymentAttempt.Status.REFUND_REQUIRED


@override_settings(RAZORPAY_KEY_ID="rzp_test_public")
def test_order_checkout_uses_one_reusable_gateway_order_for_full_schedule(monkeypatch):
    _, orders, client = create_pending_order_schedule(repeat_days=3)
    gateway = Mock(
        return_value={
            "id": "order_meal_schedule",
            "amount": 75600,
            "currency": "INR",
        }
    )
    monkeypatch.setattr("apps.payments.services.razorpay_request", gateway)

    first = client.post(
        f"/api/v1/payments/orders/{orders[0]['public_id']}/create/",
        {},
        format="json",
    )
    second = client.post(
        f"/api/v1/payments/orders/{orders[1]['public_id']}/create/",
        {},
        format="json",
    )

    assert first.status_code == 200
    assert first.data["amount"] == 75600
    assert first.data["deliveries"] == 3
    assert second.data["order_id"] == first.data["order_id"]
    assert gateway.call_count == 1
    attempt = OrderPaymentAttempt.objects.get()
    assert attempt.amount_paise == 75600
    assert attempt.orders.count() == 3


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_public",
    RAZORPAY_KEY_SECRET="test-secret",
)
def test_verified_order_payment_confirms_every_delivery(monkeypatch):
    _, orders, client = create_pending_order_schedule(repeat_days=2)
    gateway = Mock(
        side_effect=[
            {
                "id": "order_meal_capture",
                "amount": 50400,
                "currency": "INR",
            },
            {
                "id": "pay_meal_capture",
                "order_id": "order_meal_capture",
                "amount": 50400,
                "currency": "INR",
                "status": "captured",
            },
        ]
    )
    monkeypatch.setattr("apps.payments.services.razorpay_request", gateway)
    create_response = client.post(
        f"/api/v1/payments/orders/{orders[0]['public_id']}/create/",
        {},
        format="json",
    )
    signature = razorpay_signature(
        "test-secret",
        "order_meal_capture",
        "pay_meal_capture",
    )

    response = client.post(
        f"/api/v1/payments/orders/{orders[0]['public_id']}/verify/",
        {
            "razorpay_order_id": "order_meal_capture",
            "razorpay_payment_id": "pay_meal_capture",
            "razorpay_signature": signature,
        },
        format="json",
    )

    assert create_response.status_code == 200
    assert response.status_code == 200
    assert response.data["payment_status"] == OrderPaymentAttempt.Status.PAID
    assert len(response.data["orders"]) == 2
    assert all(
        order["status"] == Order.Status.CONFIRMED
        and order["payment_status"] == Order.PaymentStatus.PAID
        for order in response.data["orders"]
    )


def test_cancelling_unpaid_repeat_order_cancels_the_whole_schedule_and_late_capture_refunds():
    _, orders, client = create_pending_order_schedule(repeat_days=2)
    schedule = list(
        Order.objects.filter(
            public_id__in=[order["public_id"] for order in orders],
        )
    )
    attempt = OrderPaymentAttempt.objects.create(
        razorpay_order_id="order_cancelled_schedule",
        amount_paise=50400,
    )
    attempt.orders.set(schedule)

    cancellation = client.post(
        f"/api/v1/orders/{orders[0]['public_id']}/cancel/",
    )

    attempt.refresh_from_db()
    assert cancellation.status_code == 200
    assert attempt.status == OrderPaymentAttempt.Status.CANCELLED
    assert Order.objects.filter(
        pk__in=[order.pk for order in schedule],
        status=Order.Status.CANCELLED,
        payment_status=Order.PaymentStatus.CANCELLED,
    ).count() == 2

    payload = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_late_schedule",
                    "order_id": "order_cancelled_schedule",
                    "amount": 50400,
                    "currency": "INR",
                    "status": "captured",
                }
            }
        },
    }
    assert process_razorpay_webhook_event(payload=payload) is True
    attempt.refresh_from_db()
    assert attempt.status == OrderPaymentAttempt.Status.REFUND_PENDING
    assert OrderRefund.objects.get(
        payment_attempt=attempt,
        amount_paise=50400,
    ).orders.count() == 2
    assert Order.objects.filter(
        pk__in=[order.pk for order in schedule],
        payment_status=Order.PaymentStatus.REFUND_PENDING,
    ).count() == 2


def test_paid_order_cancellation_requests_and_records_partial_refund(monkeypatch):
    _, orders, client = create_pending_order_schedule(repeat_days=2)
    schedule = list(
        Order.objects.filter(
            public_id__in=[order["public_id"] for order in orders],
        )
    )
    Order.objects.filter(pk__in=[order.pk for order in schedule]).update(
        status=Order.Status.CONFIRMED,
        payment_status=Order.PaymentStatus.PAID,
    )
    attempt = OrderPaymentAttempt.objects.create(
        razorpay_order_id="order_paid_schedule",
        razorpay_payment_id="pay_paid_schedule",
        amount_paise=50400,
        status=OrderPaymentAttempt.Status.PAID,
    )
    attempt.orders.set(schedule)

    cancellation = client.post(
        f"/api/v1/orders/{orders[0]['public_id']}/cancel/",
    )
    refund = OrderRefund.objects.get(payment_attempt=attempt)
    gateway = Mock(
        return_value={
            "id": "rfnd_meal_partial",
            "payment_id": "pay_paid_schedule",
            "amount": 25200,
            "status": "processed",
        }
    )
    monkeypatch.setattr("apps.payments.services.razorpay_request", gateway)

    assert cancellation.status_code == 200
    assert cancellation.data["payment_status"] == Order.PaymentStatus.REFUND_PENDING
    assert refund.amount_paise == 25200
    assert refund.orders.count() == 1
    assert process_order_refund(refund_id=refund.pk) is True

    refund.refresh_from_db()
    attempt.refresh_from_db()
    cancelled_order = Order.objects.get(public_id=orders[0]["public_id"])
    remaining_order = Order.objects.get(public_id=orders[1]["public_id"])
    assert refund.status == OrderRefund.Status.PROCESSED
    assert attempt.status == OrderPaymentAttempt.Status.PAID
    assert cancelled_order.payment_status == Order.PaymentStatus.REFUNDED
    assert remaining_order.payment_status == Order.PaymentStatus.PAID
    assert gateway.call_args.kwargs["headers"] == {
        "X-Refund-Idempotency": str(refund.idempotency_key),
    }

    refund_event = {
        "event": "refund.created",
        "payload": {
            "refund": {
                "entity": {
                    "id": "rfnd_meal_partial",
                    "receipt": str(refund.idempotency_key),
                    "payment_id": "pay_paid_schedule",
                    "amount": 25200,
                    "status": "created",
                }
            }
        },
    }
    assert process_razorpay_webhook_event(payload=refund_event) is True
    refund.refresh_from_db()
    assert refund.status == OrderRefund.Status.PROCESSED

from django.apps import apps
from django.contrib import admin
from django.urls import reverse
from django.forms.models import model_to_dict
from celery import states
from celery.signals import before_task_publish
import pytest

from apps.accounts.models import User
from apps.nutrition.models import Kitchen
from apps.orders.admin import OrderAdminForm
from apps.orders.models import Order
from django_celery_results.models import TaskResult
from config.celery import app as celery_app


def domain_models():
    return [
        model
        for app_label in ("accounts", "gyms", "nutrition", "orders")
        for model in apps.get_app_config(app_label).get_models()
    ]


def test_every_domain_model_is_registered_in_django_admin():
    for model in domain_models():
        assert admin.site.is_registered(model), (
            f"{model._meta.label} is missing from Django admin."
        )


@pytest.mark.django_db
def test_staff_can_open_every_domain_model_changelist(client):
    user = User.objects.create_superuser(
        email="admin-check@example.com",
        password="Secure-Admin-Password-903!",
    )
    client.force_login(user)

    for model in domain_models():
        url = reverse(
            f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist",
        )
        response = client.get(url)
        assert response.status_code == 200, (
            f"Admin changelist for {model._meta.label} did not load."
        )


@pytest.mark.django_db
def test_queued_celery_task_is_visible_with_status_in_admin(client):
    task_id = "admin-visible-task-001"
    before_task_publish.send(
        sender="apps.orders.tasks.auto_confirm_order",
        headers={"id": task_id},
    )
    task = TaskResult.objects.get(task_id=task_id)
    user = User.objects.create_superuser(
        email="task-admin@example.com",
        password="Secure-Admin-Password-903!",
    )
    client.force_login(user)

    response = client.get(
        reverse("admin:django_celery_results_taskresult_changelist"),
    )

    assert admin.site.is_registered(TaskResult)
    assert response.status_code == 200
    assert task_id.encode() in response.content
    assert task.status == states.PENDING

    celery_app.backend.store_result(task_id, {"done": True}, states.SUCCESS)
    task.refresh_from_db()
    assert task.status == states.SUCCESS


@pytest.mark.django_db
def test_admin_cannot_confirm_prepaid_order_without_verified_payment():
    user = User.objects.create_superuser(
        email="prepaid-admin-check@example.com",
        password="Secure-Admin-Password-903!",
    )
    kitchen = Kitchen.objects.create(
        name="Admin Check Kitchen",
        slug="admin-check-kitchen",
        city="Kanpur",
        state="Uttar Pradesh",
        address="1 Admin Road",
        registered_by=user,
    )
    order = Order.objects.create(
        user=user,
        kitchen=kitchen,
        status=Order.Status.PENDING_PAYMENT,
        payment_method=Order.PaymentMethod.PREPAID,
        payment_status=Order.PaymentStatus.PENDING,
        delivery_address="1 Admin Road, Kanpur",
        scheduled_for="2026-12-01T10:00:00+05:30",
        currency="INR",
        subtotal="100.00",
        tax_rate_percent="5.00",
        tax_amount="5.00",
        total_price="105.00",
    )
    data = model_to_dict(order)
    data["status"] = Order.Status.CONFIRMED

    form = OrderAdminForm(instance=order, data=data)

    assert not form.is_valid()
    assert "status" in form.errors

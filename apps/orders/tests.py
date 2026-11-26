from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.nutrition.models import (
    Ingredient,
    Kitchen,
    MenuItem,
    MenuItemIngredient,
)
from apps.nutrition.services import publish_menu_item, verify_ingredient

from .models import Order


pytestmark = pytest.mark.django_db


def make_published_item():
    owner = User.objects.create_user(
        email="order-kitchen@example.com",
        password="Secure-Password-903!",
    )
    verifier = User.objects.create_superuser(
        email="order-admin@example.com",
        password="Secure-Password-903!",
    )
    kitchen = Kitchen.objects.create(
        name="Order Kitchen",
        slug="order-kitchen",
        status=Kitchen.Status.ACTIVE,
        city="Kanpur",
        state="Uttar Pradesh",
        address="1 Order Street",
        registered_by=owner,
    )
    ingredient = Ingredient.objects.create(
        kitchen=kitchen,
        name="Rice",
        calories_kcal_per_100g=Decimal("130"),
        protein_g_per_100g=Decimal("2.7"),
        carbohydrates_g_per_100g=Decimal("28"),
        fat_g_per_100g=Decimal("0.3"),
        rate_per_kg=Decimal("80"),
        source_label="Kitchen nutrition analysis",
    )
    verify_ingredient(ingredient=ingredient, verified_by=verifier)
    menu_item = MenuItem.objects.create(
        kitchen=kitchen,
        name="Rice bowl",
        category=MenuItem.Category.LUNCH,
        veg_type=MenuItem.VegType.VEGETARIAN,
        base_price=Decimal("120.00"),
    )
    MenuItemIngredient.objects.create(
        menu_item=menu_item,
        ingredient=ingredient,
        amount_g=Decimal("250"),
    )
    publish_menu_item(menu_item=menu_item)
    return menu_item


def order_payload(menu_item, **overrides):
    payload = {
        "items": [{"menu_item_id": menu_item.pk, "quantity": 2}],
        "delivery_address": "10 Test Road, Kanpur",
        "scheduled_for": (timezone.now() + timedelta(days=1)).isoformat(),
        "payment_method": "cod",
    }
    payload.update(overrides)
    return payload

def test_cod_order_can_repeat_daily_and_snapshots_current_menu_data():
    user = User.objects.create_user(
        email="member@example.com",
        password="Secure-Password-903!",
    )
    menu_item = make_published_item()
    client = APIClient()
    client.force_authenticate(user)

    response = client.post(
        "/api/v1/orders/",
        order_payload(menu_item, repeat_days=3),
        format="json",
    )

    assert response.status_code == 201
    assert len(response.data) == 3
    assert len({order["repeat_group"] for order in response.data}) == 1
    assert all(order["status"] == Order.Status.PLACED for order in response.data)
    assert all(
        order["payment_status"] == Order.PaymentStatus.DUE
        for order in response.data
    )
    assert [order["total_price"] for order in response.data] == [
        "240.00",
        "240.00",
        "240.00",
    ]
    assert response.data[0]["items"][0]["unit_weight_g"] == "250.00"
    assert response.data[0]["items"][0]["nutrition_snapshot"]["calories_kcal"] == (
        "325.00"
    )


def test_prepaid_order_stays_pending_until_a_gateway_confirms_payment():
    user = User.objects.create_user(
        email="prepaid-member@example.com",
        password="Secure-Password-903!",
    )
    menu_item = make_published_item()
    client = APIClient()
    client.force_authenticate(user)

    response = client.post(
        "/api/v1/orders/",
        order_payload(menu_item, payment_method="prepaid"),
        format="json",
    )

    assert response.status_code == 201
    assert response.data[0]["status"] == Order.Status.PENDING_PAYMENT
    assert response.data[0]["payment_status"] == Order.PaymentStatus.PENDING


def test_repeat_order_uses_current_menu_price_and_hides_other_users_orders():
    user = User.objects.create_user(
        email="repeat-member@example.com",
        password="Secure-Password-903!",
    )
    another_user = User.objects.create_user(
        email="other-member@example.com",
        password="Secure-Password-903!",
    )
    menu_item = make_published_item()
    client = APIClient()
    client.force_authenticate(user)
    create_response = client.post(
        "/api/v1/orders/",
        order_payload(menu_item),
        format="json",
    )
    order_id = create_response.data[0]["public_id"]

    menu_item.base_price = Decimal("150.00")
    menu_item.save(update_fields=("base_price",))
    repeat_response = client.post(
        f"/api/v1/orders/{order_id}/repeat/",
        {
            "delivery_address": "10 Test Road, Kanpur",
            "scheduled_for": (timezone.now() + timedelta(days=2)).isoformat(),
            "payment_method": "cod",
        },
        format="json",
    )

    assert create_response.status_code == 201
    assert repeat_response.status_code == 201
    assert repeat_response.data[0]["total_price"] == "300.00"
    assert repeat_response.data[0]["source_order"] == order_id

    client.force_authenticate(another_user)
    hidden_order = client.get(f"/api/v1/orders/{order_id}/")
    assert hidden_order.status_code == 404


def test_order_rejects_items_from_multiple_kitchens():
    user = User.objects.create_user(
        email="mixed-order-member@example.com",
        password="Secure-Password-903!",
    )
    first_item = make_published_item()
    second_kitchen_owner = User.objects.create_user(
        email="second-kitchen@example.com",
        password="Secure-Password-903!",
    )
    verifier = User.objects.get(email="order-admin@example.com")
    kitchen = Kitchen.objects.create(
        name="Second Kitchen",
        slug="second-order-kitchen",
        status=Kitchen.Status.ACTIVE,
        city="Kanpur",
        state="Uttar Pradesh",
        address="2 Order Street",
        registered_by=second_kitchen_owner,
    )
    ingredient = Ingredient.objects.create(
        kitchen=kitchen,
        name="Oats",
        calories_kcal_per_100g=Decimal("389"),
        protein_g_per_100g=Decimal("16.9"),
        carbohydrates_g_per_100g=Decimal("66.3"),
        fat_g_per_100g=Decimal("6.9"),
        source_label="Kitchen nutrition analysis",
    )
    verify_ingredient(ingredient=ingredient, verified_by=verifier)
    second_item = MenuItem.objects.create(
        kitchen=kitchen,
        name="Oats bowl",
        base_price=Decimal("100.00"),
    )
    MenuItemIngredient.objects.create(
        menu_item=second_item,
        ingredient=ingredient,
        amount_g=Decimal("100"),
    )
    publish_menu_item(menu_item=second_item)

    client = APIClient()
    client.force_authenticate(user)
    response = client.post(
        "/api/v1/orders/",
        order_payload(
            first_item,
            items=[
                {"menu_item_id": first_item.pk, "quantity": 1},
                {"menu_item_id": second_item.pk, "quantity": 1},
            ],
        ),
        format="json",
    )

    assert response.status_code == 400
    assert "one kitchen" in str(response.data).lower()

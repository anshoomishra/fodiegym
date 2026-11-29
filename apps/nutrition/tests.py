from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from apps.accounts.models import User

from .models import (
    Allergen,
    Ingredient,
    Kitchen,
    MenuCustomization,
    MenuItem,
    MenuItemIngredient,
    MenuPortion,
)
from .services import (
    calculate_meal_price,
    create_kitchen,
    publish_menu_item,
    verify_ingredient,
)


pytestmark = pytest.mark.django_db


def make_owner(email="kitchen@example.com"):
    return User.objects.create_user(
        email=email,
        password="Secure-Password-903!",
    )


def make_published_item(owner):
    verifier = User.objects.create_superuser(
        email="nutrition-admin@example.com",
        password="Secure-Password-903!",
    )
    kitchen = Kitchen.objects.create(
        name="Kanpur Kitchen",
        slug="kanpur-kitchen",
        ownership_type=Kitchen.OwnershipType.PARTNER,
        status=Kitchen.Status.ACTIVE,
        city="Kanpur",
        state="Uttar Pradesh",
        address="1 Food Street",
        registered_by=owner,
    )
    milk = Allergen.objects.create(name="Milk")
    chicken = Ingredient.objects.create(
        kitchen=kitchen,
        name="Chicken breast",
        calories_kcal_per_100g=Decimal("165"),
        protein_g_per_100g=Decimal("31"),
        carbohydrates_g_per_100g=Decimal("0"),
        fat_g_per_100g=Decimal("3.6"),
        rate_per_kg=Decimal("300"),
        source_label="Kitchen nutrition analysis",
    )
    cheese = Ingredient.objects.create(
        kitchen=kitchen,
        name="Cheese",
        calories_kcal_per_100g=Decimal("400"),
        protein_g_per_100g=Decimal("25"),
        carbohydrates_g_per_100g=Decimal("1"),
        fat_g_per_100g=Decimal("33"),
        rate_per_kg=Decimal("800"),
        source_label="Kitchen nutrition analysis",
    )
    verify_ingredient(ingredient=chicken, verified_by=verifier)
    verify_ingredient(ingredient=cheese, verified_by=verifier)
    cheese.allergens.add(milk)
    item = MenuItem.objects.create(
        kitchen=kitchen,
        name="Chicken bowl",
        base_price=Decimal("200.00"),
        currency="INR",
    )
    MenuItemIngredient.objects.create(
        menu_item=item,
        ingredient=chicken,
        amount_g=Decimal("200"),
    )
    portion = MenuPortion.objects.create(
        menu_item=item,
        name="Large",
        multiplier=Decimal("1.50"),
        price_delta=Decimal("20.00"),
    )
    customization = MenuCustomization.objects.create(
        menu_item=item,
        name="Extra cheese",
        action=MenuCustomization.Action.ADD_INGREDIENT,
        ingredient=cheese,
        amount_g=Decimal("50"),
        price_delta=Decimal("30.00"),
    )
    item = publish_menu_item(menu_item=item)
    return kitchen, item, portion, customization


def test_kitchen_registration_starts_pending_and_is_not_public():
    owner = make_owner()
    kitchen = create_kitchen(
        registered_by=owner,
        data={
            "name": "Fresh Kitchen",
            "city": "Kanpur",
            "state": "Uttar Pradesh",
            "address": "2 Food Street",
        },
    )

    public_response = APIClient().get("/api/v1/nutrition/kitchens/")
    owner_client = APIClient()
    owner_client.force_authenticate(owner)
    owner_response = owner_client.get("/api/v1/nutrition/kitchens/")

    assert kitchen.status == Kitchen.Status.PENDING
    assert public_response.data["results"] == []
    assert [row["id"] for row in owner_response.data["results"]] == [kitchen.id]


def test_partner_can_create_unverified_ingredients_and_draft_menu_items():
    owner = make_owner()
    client = APIClient()
    client.force_authenticate(owner)
    kitchen_response = client.post(
        "/api/v1/nutrition/kitchens/",
        {
            "name": "Fresh Kitchen",
            "city": "Kanpur",
            "state": "Uttar Pradesh",
            "address": "2 Food Street",
        },
        format="json",
    )
    assert kitchen_response.status_code == 201

    kitchen_id = kitchen_response.data["id"]
    ingredient_response = client.post(
        f"/api/v1/nutrition/kitchens/{kitchen_id}/ingredients/",
        {
            "name": "Oats",
            "calories_kcal_per_100g": "389",
            "protein_g_per_100g": "16.9",
            "carbohydrates_g_per_100g": "66.3",
            "fat_g_per_100g": "6.9",
            "rate_per_kg": "100.00",
            "source_label": "Supplier label",
        },
        format="json",
    )
    assert ingredient_response.status_code == 201

    item_response = client.post(
        f"/api/v1/nutrition/kitchens/{kitchen_id}/menu-items/",
        {
            "name": "Oat bowl",
            "category": MenuItem.Category.LUNCH,
            "veg_type": MenuItem.VegType.VEGAN,
            "goal_category": MenuItem.GoalCategory.WEIGHT_LOSS,
            "bowl_weight_g": "350.00",
            "base_price": "120.00",
            "ingredients": [
                {
                    "ingredient_id": ingredient_response.data["id"],
                    "amount_g": "100",
                }
            ],
        },
        format="json",
    )

    assert kitchen_response.data["ownership_type"] == Kitchen.OwnershipType.PARTNER
    assert ingredient_response.data["is_verified"] is False
    assert item_response.status_code == 201
    assert item_response.data["status"] == MenuItem.Status.DRAFT
    assert item_response.data["category"] == MenuItem.Category.LUNCH
    assert item_response.data["veg_type"] == MenuItem.VegType.VEGAN
    assert item_response.data["goal_category"] == MenuItem.GoalCategory.WEIGHT_LOSS
    assert item_response.data["bowl_weight_g"] == "350.00"
    assert item_response.data["recipe_weight_g"] == "100.00"
    assert item_response.data["estimated_ingredient_cost"] == "10.00"

    Kitchen.objects.filter(pk=kitchen_id).update(status=Kitchen.Status.ACTIVE)
    publish_response = client.post(
        f"/api/v1/nutrition/menu-items/{item_response.data['id']}/publish/",
    )

    assert publish_response.status_code == 400


def test_meal_quote_calculates_price_and_nutrition_from_verified_data():
    owner = make_owner()
    _, item, portion, customization = make_published_item(owner)

    quote = calculate_meal_price(
        menu_item=item,
        portion_id=portion.id,
        customization_ids=[customization.id],
    )

    assert quote.total_price == Decimal("250.00")
    assert quote.currency == "INR"
    assert quote.weight_g == Decimal("375.00")
    assert quote.weight_is_estimated is True
    assert quote.ingredient_cost == Decimal("150.00")
    assert quote.nutrition["calories_kcal"] == Decimal("795.00")
    assert quote.nutrition["protein_g"] == Decimal("111.75")
    assert quote.allergens == ("Milk",)

    half_portion = MenuPortion.objects.create(
        menu_item=item,
        name="Half",
        multiplier=Decimal("0.50"),
        price_delta=Decimal("-100.00"),
    )
    half_quote = calculate_meal_price(
        menu_item=item,
        portion_id=half_portion.id,
    )
    assert half_quote.total_price == Decimal("100.00")
    assert half_quote.weight_g == Decimal("100.00")
    assert half_quote.ingredient_cost == Decimal("30.00")


def test_menu_and_portion_can_publish_explicit_bowl_weights():
    owner = make_owner()
    _, item, _, _ = make_published_item(owner)
    item.bowl_weight_g = Decimal("320.00")
    item.save(update_fields=("bowl_weight_g",))
    portion = MenuPortion.objects.create(
        menu_item=item,
        name="Full bowl",
        multiplier=Decimal("1.00"),
        bowl_weight_g=Decimal("350.00"),
    )

    base_quote = calculate_meal_price(menu_item=item)
    portion_quote = calculate_meal_price(
        menu_item=item,
        portion_id=portion.pk,
    )

    assert base_quote.weight_g == Decimal("320.00")
    assert base_quote.weight_is_estimated is False
    assert portion_quote.weight_g == Decimal("350.00")
    assert portion_quote.weight_is_estimated is False


def test_public_menu_excludes_unverified_available_customizations():
    owner = make_owner()
    kitchen, item, _, customization = make_published_item(owner)
    Ingredient.objects.filter(pk=customization.ingredient_id).update(
        is_verified=False,
    )

    response = APIClient().get(
        f"/api/v1/nutrition/kitchens/{kitchen.id}/menu/",
    )
    payload = response.data
    menu_items = (
        payload["results"]
        if isinstance(payload, dict) and "results" in payload
        else payload
    )

    assert response.status_code == 200
    assert item.id not in [menu_item["id"] for menu_item in menu_items]


def test_public_menu_serializes_verified_nutrition_and_serving_details():
    owner = make_owner()
    kitchen, item, _, _ = make_published_item(owner)
    item.goal_category = MenuItem.GoalCategory.WEIGHT_LOSS
    item.bowl_weight_g = Decimal("280.00")
    item.save(update_fields=("goal_category", "bowl_weight_g"))

    response = APIClient().get(
        f"/api/v1/nutrition/kitchens/{kitchen.id}/menu/",
    )

    assert response.status_code == 200
    result = response.data["results"][0]
    assert result["id"] == item.id
    assert result["goal_category"] == MenuItem.GoalCategory.WEIGHT_LOSS
    assert result["weight_g"] == "280.00"
    assert result["weight_is_estimated"] is False
    assert result["ingredients"][0]["amount_g"] == "200.00"
    assert result["nutrition"]["calories_kcal"] == "330.00"


def test_unverified_ingredients_cannot_be_published_or_quoted():
    owner = make_owner()
    kitchen = Kitchen.objects.create(
        name="Unverified Kitchen",
        slug="unverified-kitchen",
        ownership_type=Kitchen.OwnershipType.PARTNER,
        status=Kitchen.Status.ACTIVE,
        city="Kanpur",
        state="Uttar Pradesh",
        address="3 Food Street",
        registered_by=owner,
    )
    ingredient = Ingredient.objects.create(
        kitchen=kitchen,
        name="Unknown ingredient",
        calories_kcal_per_100g=Decimal("100"),
        protein_g_per_100g=Decimal("5"),
        carbohydrates_g_per_100g=Decimal("10"),
        fat_g_per_100g=Decimal("2"),
        source_label="Unverified supplier data",
    )
    item = MenuItem.objects.create(
        kitchen=kitchen,
        name="Unverified meal",
        base_price=Decimal("100.00"),
    )
    MenuItemIngredient.objects.create(
        menu_item=item,
        ingredient=ingredient,
        amount_g=Decimal("100"),
    )

    with pytest.raises(ValidationError):
        publish_menu_item(menu_item=item)

    item.status = MenuItem.Status.PUBLISHED
    item.save(update_fields=("status",))
    with pytest.raises(ValidationError):
        calculate_meal_price(menu_item=item)


def test_only_platform_staff_can_verify_ingredient_data():
    owner = make_owner()
    kitchen = Kitchen.objects.create(
        name="Partner Kitchen",
        slug="partner-kitchen",
        ownership_type=Kitchen.OwnershipType.PARTNER,
        city="Kanpur",
        state="Uttar Pradesh",
        address="4 Food Street",
        registered_by=owner,
    )
    ingredient = Ingredient.objects.create(
        kitchen=kitchen,
        name="Oats",
        calories_kcal_per_100g=Decimal("389"),
        protein_g_per_100g=Decimal("16.9"),
        carbohydrates_g_per_100g=Decimal("66.3"),
        fat_g_per_100g=Decimal("6.9"),
        source_label="Supplier label",
    )

    with pytest.raises(PermissionDenied):
        verify_ingredient(ingredient=ingredient, verified_by=owner)


def test_quote_api_uses_database_price_instead_of_client_price():
    owner = make_owner()
    _, item, portion, customization = make_published_item(owner)

    response = APIClient().post(
        f"/api/v1/nutrition/menu-items/{item.id}/quote/",
        {
            "portion_id": portion.id,
            "customization_ids": [customization.id],
            "price": "0.01",
        },
        format="json",
    )

    assert response.status_code == 200
    assert response.data["total_price"] == "250.00"
    assert response.data["weight_g"] == "375.00"
    assert response.data["weight_is_estimated"] is True
    assert response.data["nutrition"]["calories_kcal"] == "795.00"

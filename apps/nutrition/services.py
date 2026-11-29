from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from .models import (
    Ingredient,
    Kitchen,
    MenuCustomization,
    MenuItem,
    MenuItemIngredient,
    MenuPortion,
)

ZERO = Decimal("0.00")
HUNDRED = Decimal("100")
NUTRITION_FIELDS = {
    "calories_kcal": "calories_kcal_per_100g",
    "protein_g": "protein_g_per_100g",
    "carbohydrates_g": "carbohydrates_g_per_100g",
    "fat_g": "fat_g_per_100g",
    "fiber_g": "fiber_g_per_100g",
    "sodium_mg": "sodium_mg_per_100g",
}


def _has_verified_nutrition(ingredient):
    return (
        ingredient.is_verified
        and ingredient.verified_by_id is not None
        and ingredient.verified_by.is_staff
        and ingredient.verified_at is not None
        and bool(ingredient.source_label.strip())
    )


@dataclass(frozen=True)
class MealQuote:
    total_price: Decimal
    currency: str
    weight_g: Decimal
    weight_is_estimated: bool
    ingredient_cost: Decimal
    nutrition: dict
    allergens: tuple


@dataclass(frozen=True)
class RecipeEstimate:
    weight_g: Decimal
    ingredient_cost: Decimal


@transaction.atomic
def create_kitchen(*, registered_by, data):
    values = dict(data)
    base_slug = slugify(values["name"]) or "kitchen"
    kitchen = Kitchen(
        **values,
        slug=f"{base_slug}-{uuid4().hex[:8]}",
        ownership_type=Kitchen.OwnershipType.PARTNER,
        status=Kitchen.Status.PENDING,
        registered_by=registered_by,
    )
    kitchen.full_clean()
    kitchen.save()
    return kitchen


@transaction.atomic
def create_ingredient(*, kitchen, data):
    values = dict(data)
    allergens = values.pop("allergens", [])
    ingredient = Ingredient(kitchen=kitchen, **values)
    ingredient.full_clean()
    ingredient.save()
    ingredient.allergens.set(allergens)
    return ingredient


@transaction.atomic
def create_menu_item(*, kitchen, data):
    values = dict(data)
    recipe_data = values.pop("ingredients")
    portions_data = values.pop("portions", [])
    customizations_data = values.pop("customizations", [])

    ingredient_ids = {row["ingredient"].pk for row in recipe_data}
    if not recipe_data:
        raise ValidationError("A menu item needs at least one recipe ingredient.")
    if len(ingredient_ids) != len(recipe_data):
        raise ValidationError("An ingredient can only appear once in the recipe.")
    portion_names = [row["name"].casefold() for row in portions_data]
    if len(portion_names) != len(set(portion_names)):
        raise ValidationError("Portion names must be unique.")
    customization_names = [row["name"].casefold() for row in customizations_data]
    if len(customization_names) != len(set(customization_names)):
        raise ValidationError("Customization names must be unique.")

    for row in recipe_data:
        if row["ingredient"].kitchen_id != kitchen.pk:
            raise ValidationError("Recipe ingredients must belong to this kitchen.")
    for option in customizations_data:
        if option["ingredient"].kitchen_id != kitchen.pk:
            raise ValidationError(
                "Customization ingredients must belong to this kitchen."
            )
        if (
            option["action"] == MenuCustomization.Action.REMOVE_INGREDIENT
            and option["ingredient"].pk not in ingredient_ids
        ):
            raise ValidationError(
                "A removal option must refer to an ingredient in the recipe."
            )

    item = MenuItem(kitchen=kitchen, **values)
    item.full_clean()
    item.save()

    recipe = [
        MenuItemIngredient(
            menu_item=item,
            ingredient=row["ingredient"],
            amount_g=row["amount_g"],
        )
        for row in recipe_data
    ]
    for entry in recipe:
        entry.full_clean()
    MenuItemIngredient.objects.bulk_create(recipe)

    portions = [
        MenuPortion(menu_item=item, **portion) for portion in portions_data
    ]
    for portion in portions:
        portion.full_clean()
    MenuPortion.objects.bulk_create(portions)

    customizations = [
        MenuCustomization(menu_item=item, **option)
        for option in customizations_data
    ]
    for option in customizations:
        option.full_clean()
    MenuCustomization.objects.bulk_create(customizations)
    return item


def estimate_recipe_cost(*, menu_item):
    recipe = menu_item.recipe_ingredients.select_related("ingredient")
    weight_g = ZERO
    ingredient_cost = ZERO
    for entry in recipe:
        weight_g += entry.amount_g
        ingredient_cost += (
            entry.ingredient.rate_per_kg * entry.amount_g / Decimal("1000")
        )
    return RecipeEstimate(
        weight_g=weight_g.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        ingredient_cost=ingredient_cost.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        ),
    )


@transaction.atomic
def verify_ingredient(*, ingredient, verified_by):
    if not verified_by.is_staff:
        raise PermissionDenied("Only platform staff can verify nutrition data.")
    if not ingredient.source_label.strip():
        raise ValidationError("A nutrition source is required for verification.")

    ingredient.is_verified = True
    ingredient.verified_by = verified_by
    ingredient.verified_at = timezone.now()
    ingredient.full_clean()
    ingredient.save(
        update_fields=("is_verified", "verified_by", "verified_at"),
    )
    return ingredient


@transaction.atomic
def publish_menu_item(*, menu_item):
    menu_item = (
        MenuItem.objects.select_for_update()
        .select_related("kitchen")
        .get(pk=menu_item.pk)
    )
    if menu_item.kitchen.status != Kitchen.Status.ACTIVE:
        raise ValidationError("Only active kitchens can publish menu items.")

    recipe = list(
        MenuItemIngredient.objects.filter(menu_item=menu_item).select_related(
            "ingredient__verified_by",
        )
    )
    if not recipe:
        raise ValidationError("A menu item needs at least one recipe ingredient.")
    if any(entry.ingredient.kitchen_id != menu_item.kitchen_id for entry in recipe):
        raise ValidationError("Recipe ingredients must belong to the menu item's kitchen.")
    if any(not _has_verified_nutrition(entry.ingredient) for entry in recipe):
        raise ValidationError("All recipe ingredients must have verified nutrition data.")

    customizations = MenuCustomization.objects.filter(
        menu_item=menu_item,
        is_available=True,
    ).select_related("ingredient__verified_by")
    if any(
        option.ingredient.kitchen_id != menu_item.kitchen_id
        for option in customizations
    ):
        raise ValidationError(
            "Customization ingredients must belong to the menu item's kitchen."
        )
    if any(not _has_verified_nutrition(option.ingredient) for option in customizations):
        raise ValidationError(
            "All available customization ingredients must be verified."
        )

    recipe_ids = {entry.ingredient_id for entry in recipe}
    for option in customizations:
        if (
            option.action == MenuCustomization.Action.REMOVE_INGREDIENT
            and option.ingredient_id not in recipe_ids
        ):
            raise ValidationError(
                f"{option.name} removes an ingredient that is not in the recipe."
            )

    menu_item.status = MenuItem.Status.PUBLISHED
    menu_item.save(update_fields=("status", "updated_at"))
    return menu_item


def calculate_meal_price(*, menu_item, portion_id=None, customization_ids=()):
    if (
        menu_item.status != MenuItem.Status.PUBLISHED
        or menu_item.kitchen.status != Kitchen.Status.ACTIVE
    ):
        raise ValidationError("This menu item is not available for ordering.")

    prefetched_objects = getattr(menu_item, "_prefetched_objects_cache", {})
    if "recipe_ingredients" in prefetched_objects:
        recipe = prefetched_objects["recipe_ingredients"]
    else:
        recipe = list(
            menu_item.recipe_ingredients.select_related("ingredient__verified_by")
            .prefetch_related("ingredient__allergens")
        )
    if not recipe:
        raise ValidationError("This menu item has no verified recipe.")
    if any(entry.ingredient.kitchen_id != menu_item.kitchen_id for entry in recipe):
        raise ValidationError("Recipe ingredients must belong to the menu item's kitchen.")
    if any(not _has_verified_nutrition(entry.ingredient) for entry in recipe):
        raise ValidationError("Nutrition data for this item is not verified.")

    if portion_id is None:
        multiplier = Decimal("1.00")
        portion_price = ZERO
        specified_weight = menu_item.bowl_weight_g
    else:
        try:
            portion = MenuPortion.objects.get(
                pk=portion_id,
                menu_item=menu_item,
                is_available=True,
            )
        except MenuPortion.DoesNotExist as exc:
            raise ValidationError("The selected portion is not available.") from exc
        multiplier = portion.multiplier
        portion_price = portion.price_delta
        specified_weight = portion.bowl_weight_g
        if specified_weight is None and menu_item.bowl_weight_g is not None:
            specified_weight = menu_item.bowl_weight_g * multiplier

    requested_ids = list(customization_ids)
    if len(requested_ids) != len(set(requested_ids)):
        raise ValidationError("A customization cannot be selected more than once.")

    if requested_ids:
        if "customizations" in prefetched_objects:
            all_options = prefetched_objects["customizations"]
        else:
            all_options = MenuCustomization.objects.filter(
                menu_item=menu_item,
            ).select_related("ingredient__verified_by").prefetch_related(
                "ingredient__allergens"
            )
        options_by_id = {option.pk: option for option in all_options}
        options = [
            options_by_id[option_id]
            for option_id in requested_ids
            if option_id in options_by_id and options_by_id[option_id].is_available
        ]
    else:
        options = []
    if len(options) != len(requested_ids):
        raise ValidationError("One or more customizations are unavailable.")
    if any(
        option.ingredient.kitchen_id != menu_item.kitchen_id
        for option in options
    ):
        raise ValidationError(
            "Customization ingredients must belong to the menu item's kitchen."
        )
    if any(not _has_verified_nutrition(option.ingredient) for option in options):
        raise ValidationError("Customization nutrition data is not verified.")

    recipe_amounts = {
        entry.ingredient_id: entry.amount_g * multiplier
        for entry in recipe
    }
    remove_ids = set()
    additions = {}
    option_ingredients = {}
    for option in options:
        option_ingredients[option.ingredient_id] = option.ingredient
        if option.action == MenuCustomization.Action.REMOVE_INGREDIENT:
            if option.ingredient_id not in recipe_amounts:
                raise ValidationError(
                    "A selected option removes an ingredient that is not in the recipe."
                )
            if option.ingredient_id in remove_ids:
                raise ValidationError("An ingredient cannot be removed more than once.")
            remove_ids.add(option.ingredient_id)
        else:
            if option.ingredient_id in remove_ids:
                raise ValidationError(
                    "An ingredient cannot be both removed and added in one meal."
                )
            additions[option.ingredient_id] = (
                additions.get(option.ingredient_id, Decimal("0"))
                + option.amount_g * multiplier
            )

    if remove_ids.intersection(additions):
        raise ValidationError(
            "An ingredient cannot be both removed and added in one meal."
        )

    ingredient_amounts = {
        entry.ingredient_id: (
            entry.ingredient,
            recipe_amounts[entry.ingredient_id],
        )
        for entry in recipe
        if entry.ingredient_id not in remove_ids
    }
    for ingredient_id, amount in additions.items():
        existing = ingredient_amounts.get(ingredient_id)
        if existing is None:
            ingredient_amounts[ingredient_id] = (
                option_ingredients[ingredient_id],
                amount,
            )
        else:
            ingredient_amounts[ingredient_id] = (
                existing[0],
                existing[1] + amount,
            )

    totals = {name: Decimal("0") for name in NUTRITION_FIELDS}
    allergens = set()
    weight_g = ZERO
    ingredient_cost = ZERO
    for ingredient, amount_g in ingredient_amounts.values():
        weight_g += amount_g
        ingredient_cost += (
            ingredient.rate_per_kg * amount_g / Decimal("1000")
        )
        for output_name, field_name in NUTRITION_FIELDS.items():
            totals[output_name] += (
                getattr(ingredient, field_name) * amount_g / HUNDRED
            )
        allergens.update(
            allergen.name for allergen in ingredient.allergens.all()
        )

    nutrition = {
        name: value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        for name, value in totals.items()
    }
    total_price = menu_item.base_price + portion_price + sum(
        (option.price_delta for option in options),
        ZERO,
    )
    if total_price < ZERO:
        raise ValidationError("The selected menu options cannot have a negative price.")
    return MealQuote(
        total_price=total_price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        currency=menu_item.currency,
        weight_g=(
            specified_weight if specified_weight is not None else weight_g
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        weight_is_estimated=specified_weight is None,
        ingredient_cost=ingredient_cost.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        ),
        nutrition=nutrition,
        allergens=tuple(sorted(allergens)),
    )

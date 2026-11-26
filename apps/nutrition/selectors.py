from django.db.models import Count, F, Q

from .models import Kitchen, MenuItem


def list_kitchens(*, user=None):
    kitchens = Kitchen.objects.filter(status=Kitchen.Status.ACTIVE)
    if user is not None and user.is_authenticated:
        kitchens = kitchens | Kitchen.objects.filter(registered_by=user)
    return kitchens.distinct().order_by("name")


def _published_menu_items():
    verified_ingredient = Q(
        recipe_ingredients__ingredient__is_verified=True,
        recipe_ingredients__ingredient__verified_by__is_staff=True,
        recipe_ingredients__ingredient__verified_at__isnull=False,
        recipe_ingredients__ingredient__source_label__gt="",
    )
    verified_customization = Q(
        customizations__is_available=True,
        customizations__ingredient__is_verified=True,
        customizations__ingredient__verified_by__is_staff=True,
        customizations__ingredient__verified_at__isnull=False,
        customizations__ingredient__source_label__gt="",
    )
    return (
        MenuItem.objects.filter(
            kitchen__status=Kitchen.Status.ACTIVE,
            status=MenuItem.Status.PUBLISHED,
        )
        .annotate(
            recipe_count=Count("recipe_ingredients", distinct=True),
            verified_recipe_count=Count(
                "recipe_ingredients",
                filter=verified_ingredient,
                distinct=True,
            ),
            customization_count=Count(
                "customizations",
                filter=Q(customizations__is_available=True),
                distinct=True,
            ),
            verified_customization_count=Count(
                "customizations",
                filter=verified_customization,
                distinct=True,
            ),
        )
        .filter(
            recipe_count__gt=0,
            recipe_count=F("verified_recipe_count"),
            customization_count=F("verified_customization_count"),
        )
        .select_related("kitchen")
        .prefetch_related(
            "recipe_ingredients__ingredient__allergens",
            "recipe_ingredients__ingredient__verified_by",
            "portions",
            "customizations__ingredient",
            "customizations__ingredient__allergens",
            "customizations__ingredient__verified_by",
        )
        .order_by("name")
    )


def list_public_menu_items(*, kitchen_id):
    return _published_menu_items().filter(kitchen_id=kitchen_id)


def get_public_menu_item(*, menu_item_id):
    return _published_menu_items().filter(pk=menu_item_id).first()

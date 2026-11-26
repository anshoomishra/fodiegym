from django.contrib import admin
from django.db import transaction

from .models import (
    Allergen,
    Ingredient,
    Kitchen,
    MenuCustomization,
    MenuItem,
    MenuItemIngredient,
    MenuPortion,
)
from .services import verify_ingredient


class MenuItemIngredientInline(admin.TabularInline):
    model = MenuItemIngredient
    extra = 0


class MenuPortionInline(admin.TabularInline):
    model = MenuPortion
    extra = 0


class MenuCustomizationInline(admin.TabularInline):
    model = MenuCustomization
    extra = 0


@admin.register(Kitchen)
class KitchenAdmin(admin.ModelAdmin):
    list_display = ("name", "ownership_type", "city", "status", "registered_by")
    list_filter = ("ownership_type", "status", "city")
    search_fields = ("name", "city", "registered_by__email")


@admin.register(Allergen)
class AllergenAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "kitchen",
        "rate_per_kg",
        "is_verified",
        "verified_by",
        "verified_at",
    )
    list_filter = ("is_verified", "kitchen__city")
    search_fields = ("name", "kitchen__name", "source_label")
    readonly_fields = ("is_verified", "verified_by", "verified_at")
    actions = ("verify_selected_ingredients",)

    @admin.action(description="Verify selected nutrition data")
    def verify_selected_ingredients(self, request, queryset):
        with transaction.atomic():
            for ingredient in queryset:
                verify_ingredient(
                    ingredient=ingredient,
                    verified_by=request.user,
                )


@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "kitchen",
        "category",
        "veg_type",
        "base_price",
        "currency",
        "status",
    )
    list_filter = ("status", "kitchen__city")
    search_fields = ("name", "kitchen__name")
    inlines = (
        MenuItemIngredientInline,
        MenuPortionInline,
        MenuCustomizationInline,
    )

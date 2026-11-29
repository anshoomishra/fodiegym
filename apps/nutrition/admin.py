from django.contrib import admin
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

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
    autocomplete_fields = ("ingredient",)
    show_change_link = True


class MenuPortionInline(admin.TabularInline):
    model = MenuPortion
    extra = 0
    show_change_link = True


class MenuCustomizationInline(admin.TabularInline):
    model = MenuCustomization
    extra = 0
    autocomplete_fields = ("ingredient",)
    show_change_link = True


@admin.register(Kitchen)
class KitchenAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "ownership_type",
        "city",
        "state",
        "status",
        "registered_by",
        "created_at",
    )
    list_filter = ("ownership_type", "status", "city", "state")
    list_editable = ("status",)
    search_fields = (
        "name",
        "slug",
        "city",
        "state",
        "address",
        "registered_by__email",
        "contact_email",
        "contact_phone",
    )
    list_select_related = ("registered_by",)
    raw_id_fields = ("registered_by",)
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "created_at"
    list_per_page = 50
    fieldsets = (
        (
            "Kitchen",
            {
                "fields": (
                    "name",
                    "slug",
                    "ownership_type",
                    "status",
                    "description",
                    "registered_by",
                )
            },
        ),
        (
            "Location and contact",
            {
                "fields": (
                    "address",
                    "city",
                    "state",
                    "contact_email",
                    "contact_phone",
                )
            },
        ),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )


@admin.register(Allergen)
class AllergenAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)
    ordering = ("name",)
    list_per_page = 50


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
    actions = ("verify_selected_ingredients",)
    list_select_related = ("kitchen", "verified_by")
    raw_id_fields = ("kitchen", "verified_by")
    filter_horizontal = ("allergens",)
    date_hierarchy = "created_at"
    list_per_page = 50
    fieldsets = (
        (
            "Ingredient",
            {
                "fields": (
                    "kitchen",
                    "name",
                    "rate_per_kg",
                    "allergens",
                )
            },
        ),
        (
            "Verified nutrition per 100 g",
            {
                "fields": (
                    "calories_kcal_per_100g",
                    "protein_g_per_100g",
                    "carbohydrates_g_per_100g",
                    "fat_g_per_100g",
                    "fiber_g_per_100g",
                    "sodium_mg_per_100g",
                )
            },
        ),
        (
            "Verification",
            {
                "fields": (
                    "source_label",
                    "is_verified",
                    "verified_by",
                    "verified_at",
                )
            },
        ),
        ("Created", {"fields": ("created_at",)}),
    )
    readonly_fields = ("is_verified", "verified_by", "verified_at", "created_at")
    show_full_result_count = False

    @admin.action(description="Verify selected nutrition data")
    def verify_selected_ingredients(self, request, queryset):
        verified = 0
        failures = []
        for ingredient in queryset:
            try:
                with transaction.atomic():
                    verify_ingredient(
                        ingredient=ingredient,
                        verified_by=request.user,
                    )
            except ValidationError as exc:
                failures.append(f"{ingredient}: {', '.join(exc.messages)}")
            else:
                verified += 1

        if verified:
            self.message_user(
                request,
                f"Verified nutrition for {verified} ingredient(s).",
                level=messages.SUCCESS,
            )
        for failure in failures:
            self.message_user(request, failure, level=messages.ERROR)


@admin.register(MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "kitchen",
        "category",
        "veg_type",
        "goal_category",
        "bowl_weight_g",
        "base_price",
        "currency",
        "status",
    )
    list_filter = (
        "status",
        "category",
        "veg_type",
        "goal_category",
        "kitchen__city",
        "kitchen__status",
    )
    list_editable = ("base_price",)
    search_fields = (
        "name",
        "description",
        "kitchen__name",
        "recipe_ingredients__ingredient__name",
    )
    list_select_related = ("kitchen",)
    autocomplete_fields = ("kitchen",)
    readonly_fields = ("status", "created_at", "updated_at")
    date_hierarchy = "created_at"
    list_per_page = 50
    show_full_result_count = False
    inlines = (
        MenuItemIngredientInline,
        MenuPortionInline,
        MenuCustomizationInline,
    )
    actions = ("publish_selected_menu_items", "archive_selected_menu_items")
    fieldsets = (
        (
            "Dish",
            {
                "fields": (
                    "kitchen",
                    "name",
                    "description",
                    "status",
                    "category",
                    "veg_type",
                    "goal_category",
                )
            },
        ),
        (
            "Serving and price",
            {"fields": ("bowl_weight_g", "base_price", "currency")},
        ),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )

    @admin.action(description="Publish selected dishes after validation")
    def publish_selected_menu_items(self, request, queryset):
        published = 0
        failures = []
        for menu_item in queryset:
            try:
                publish_menu_item(menu_item=menu_item)
            except ValidationError as exc:
                failures.append(f"{menu_item}: {', '.join(exc.messages)}")
            else:
                published += 1

        if published:
            self.message_user(
                request,
                f"Published {published} menu item(s).",
                level=messages.SUCCESS,
            )
        for failure in failures:
            self.message_user(request, failure, level=messages.ERROR)

    @admin.action(description="Archive selected dishes")
    def archive_selected_menu_items(self, request, queryset):
        archived = 0
        for menu_item in queryset:
            if menu_item.status != MenuItem.Status.ARCHIVED:
                menu_item.status = MenuItem.Status.ARCHIVED
                menu_item.updated_at = timezone.now()
                menu_item.save(update_fields=("status", "updated_at"))
                archived += 1
        self.message_user(
            request,
            f"Archived {archived} menu item(s).",
            level=messages.SUCCESS,
        )


@admin.register(MenuItemIngredient)
class MenuItemIngredientAdmin(admin.ModelAdmin):
    list_display = ("menu_item", "ingredient", "amount_g", "kitchen")
    list_filter = ("menu_item__kitchen__city",)
    search_fields = (
        "menu_item__name",
        "ingredient__name",
        "menu_item__kitchen__name",
    )
    autocomplete_fields = ("menu_item", "ingredient")
    list_select_related = ("menu_item", "ingredient", "menu_item__kitchen")
    list_per_page = 50
    show_full_result_count = False

    @admin.display(description="Kitchen", ordering="menu_item__kitchen__name")
    def kitchen(self, obj):
        return obj.menu_item.kitchen


@admin.register(MenuPortion)
class MenuPortionAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "menu_item",
        "multiplier",
        "bowl_weight_g",
        "price_delta",
        "is_available",
    )
    list_filter = ("is_available", "menu_item__kitchen__city")
    list_editable = ("price_delta", "is_available")
    search_fields = ("name", "menu_item__name", "menu_item__kitchen__name")
    autocomplete_fields = ("menu_item",)
    list_select_related = ("menu_item", "menu_item__kitchen")
    list_per_page = 50
    show_full_result_count = False


@admin.register(MenuCustomization)
class MenuCustomizationAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "menu_item",
        "action",
        "ingredient",
        "amount_g",
        "price_delta",
        "is_available",
    )
    list_filter = ("action", "is_available", "menu_item__kitchen__city")
    list_editable = ("price_delta", "is_available")
    search_fields = (
        "name",
        "menu_item__name",
        "ingredient__name",
        "menu_item__kitchen__name",
    )
    autocomplete_fields = ("menu_item", "ingredient")
    list_select_related = ("menu_item", "ingredient", "menu_item__kitchen")
    list_per_page = 50
    show_full_result_count = False

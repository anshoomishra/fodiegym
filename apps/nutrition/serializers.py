from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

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
    create_ingredient,
    create_kitchen,
    create_menu_item,
    estimate_recipe_cost,
)


def _run_service(service, **kwargs):
    try:
        return service(**kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise serializers.ValidationError(detail) from exc


class KitchenRegistrationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Kitchen
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "address",
            "city",
            "state",
            "contact_email",
            "contact_phone",
            "ownership_type",
            "status",
        )
        read_only_fields = ("id", "slug", "ownership_type", "status")

    def create(self, validated_data):
        return _run_service(
            create_kitchen,
            registered_by=self.context["request"].user,
            data=validated_data,
        )


class KitchenSerializer(serializers.ModelSerializer):
    class Meta:
        model = Kitchen
        fields = (
            "id",
            "name",
            "slug",
            "ownership_type",
            "description",
            "address",
            "city",
            "state",
            "contact_email",
            "contact_phone",
            "status",
        )
        read_only_fields = fields


class IngredientSerializer(serializers.ModelSerializer):
    allergens = serializers.StringRelatedField(many=True, read_only=True)

    class Meta:
        model = Ingredient
        fields = (
            "id",
            "name",
            "calories_kcal_per_100g",
            "protein_g_per_100g",
            "carbohydrates_g_per_100g",
            "fat_g_per_100g",
            "rate_per_kg",
            "fiber_g_per_100g",
            "sodium_mg_per_100g",
            "source_label",
            "allergens",
            "is_verified",
        )
        read_only_fields = ("id", "is_verified")


class IngredientCreateSerializer(serializers.ModelSerializer):
    rate_per_kg = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0"),
    )
    allergen_ids = serializers.PrimaryKeyRelatedField(
        source="allergens",
        queryset=Allergen.objects.all(),
        many=True,
        required=False,
    )

    class Meta:
        model = Ingredient
        fields = (
            "id",
            "name",
            "calories_kcal_per_100g",
            "protein_g_per_100g",
            "carbohydrates_g_per_100g",
            "fat_g_per_100g",
            "rate_per_kg",
            "fiber_g_per_100g",
            "sodium_mg_per_100g",
            "source_label",
            "allergen_ids",
            "is_verified",
        )
        read_only_fields = ("id", "is_verified")

    def create(self, validated_data):
        return _run_service(
            create_ingredient,
            kitchen=self.context["kitchen"],
            data=validated_data,
        )


class MenuItemIngredientSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="ingredient.name", read_only=True)
    allergens = serializers.SerializerMethodField()
    is_verified = serializers.BooleanField(
        source="ingredient.is_verified",
        read_only=True,
    )
    calories_kcal_per_100g = serializers.DecimalField(
        source="ingredient.calories_kcal_per_100g",
        max_digits=8,
        decimal_places=2,
        read_only=True,
    )
    protein_g_per_100g = serializers.DecimalField(
        source="ingredient.protein_g_per_100g",
        max_digits=8,
        decimal_places=2,
        read_only=True,
    )
    carbohydrates_g_per_100g = serializers.DecimalField(
        source="ingredient.carbohydrates_g_per_100g",
        max_digits=8,
        decimal_places=2,
        read_only=True,
    )
    fat_g_per_100g = serializers.DecimalField(
        source="ingredient.fat_g_per_100g",
        max_digits=8,
        decimal_places=2,
        read_only=True,
    )
    fiber_g_per_100g = serializers.DecimalField(
        source="ingredient.fiber_g_per_100g",
        max_digits=8,
        decimal_places=2,
        read_only=True,
    )
    sodium_mg_per_100g = serializers.DecimalField(
        source="ingredient.sodium_mg_per_100g",
        max_digits=8,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = MenuItemIngredient
        fields = (
            "name",
            "amount_g",
            "calories_kcal_per_100g",
            "protein_g_per_100g",
            "carbohydrates_g_per_100g",
            "fat_g_per_100g",
            "fiber_g_per_100g",
            "sodium_mg_per_100g",
            "allergens",
            "is_verified",
        )
        read_only_fields = fields

    def get_allergens(self, obj):
        return sorted(allergen.name for allergen in obj.ingredient.allergens.all())


class RecipeIngredientInputSerializer(serializers.Serializer):
    ingredient_id = serializers.PrimaryKeyRelatedField(
        source="ingredient",
        queryset=Ingredient.objects.all(),
    )
    amount_g = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )


class MenuPortionInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    multiplier = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )
    bowl_weight_g = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
    )
    price_delta = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )


class MenuCustomizationInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    action = serializers.ChoiceField(choices=MenuCustomization.Action.choices)
    ingredient_id = serializers.PrimaryKeyRelatedField(
        source="ingredient",
        queryset=Ingredient.objects.all(),
    )
    amount_g = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
    )
    price_delta = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=0,
        default=0,
    )

    def validate(self, attrs):
        action = attrs["action"]
        amount = attrs.get("amount_g")
        if action == MenuCustomization.Action.ADD_INGREDIENT and amount is None:
            raise serializers.ValidationError(
                "Adding an ingredient requires amount_g."
            )
        if action == MenuCustomization.Action.REMOVE_INGREDIENT and amount is not None:
            raise serializers.ValidationError(
                "Removing a recipe ingredient must not specify amount_g."
            )
        return attrs


class MenuItemCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    category = serializers.ChoiceField(
        choices=MenuItem.Category.choices,
        default=MenuItem.Category.OTHER,
    )
    veg_type = serializers.ChoiceField(
        choices=MenuItem.VegType.choices,
        default=MenuItem.VegType.UNSPECIFIED,
    )
    goal_category = serializers.ChoiceField(
        choices=MenuItem.GoalCategory.choices,
        default=MenuItem.GoalCategory.GENERAL_FITNESS,
    )
    bowl_weight_g = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
    )
    base_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=0,
    )
    currency = serializers.CharField(max_length=3, default="INR")
    ingredients = RecipeIngredientInputSerializer(many=True, allow_empty=False)
    portions = MenuPortionInputSerializer(many=True, required=False, default=list)
    customizations = MenuCustomizationInputSerializer(
        many=True,
        required=False,
        default=list,
    )

    def validate(self, attrs):
        kitchen = self.context["kitchen"]
        ingredients = attrs["ingredients"]
        ingredient_ids = [row["ingredient"].pk for row in ingredients]
        if len(ingredient_ids) != len(set(ingredient_ids)):
            raise serializers.ValidationError(
                {"ingredients": "An ingredient can only appear once in the recipe."}
            )
        if any(row["ingredient"].kitchen_id != kitchen.pk for row in ingredients):
            raise serializers.ValidationError(
                {"ingredients": "Recipe ingredients must belong to this kitchen."}
            )

        portion_names = [row["name"].casefold() for row in attrs["portions"]]
        if len(portion_names) != len(set(portion_names)):
            raise serializers.ValidationError(
                {"portions": "Portion names must be unique."}
            )

        customization_names = [
            row["name"].casefold() for row in attrs["customizations"]
        ]
        if len(customization_names) != len(set(customization_names)):
            raise serializers.ValidationError(
                {"customizations": "Customization names must be unique."}
            )

        recipe_ingredient_ids = set(ingredient_ids)
        for option in attrs["customizations"]:
            ingredient = option["ingredient"]
            if ingredient.kitchen_id != kitchen.pk:
                raise serializers.ValidationError(
                    {"customizations": "Ingredients must belong to this kitchen."}
                )
            if (
                option["action"] == MenuCustomization.Action.REMOVE_INGREDIENT
                and ingredient.pk not in recipe_ingredient_ids
            ):
                raise serializers.ValidationError(
                    {
                        "customizations": (
                            "A removal option must refer to a recipe ingredient."
                        )
                    }
                )
        return attrs

    def create(self, validated_data):
        return _run_service(
            create_menu_item,
            kitchen=self.context["kitchen"],
            data=validated_data,
        )


class MenuPortionSerializer(serializers.ModelSerializer):
    class Meta:
        model = MenuPortion
        fields = ("id", "name", "multiplier", "bowl_weight_g", "price_delta")
        read_only_fields = fields


class MenuCustomizationSerializer(serializers.ModelSerializer):
    ingredient_name = serializers.CharField(
        source="ingredient.name",
        read_only=True,
    )

    class Meta:
        model = MenuCustomization
        fields = (
            "id",
            "name",
            "action",
            "ingredient_name",
            "amount_g",
            "price_delta",
        )
        read_only_fields = fields


class MenuItemSerializer(serializers.ModelSerializer):
    ingredients = MenuItemIngredientSerializer(
        source="recipe_ingredients",
        many=True,
        read_only=True,
    )
    portions = serializers.SerializerMethodField()
    customizations = serializers.SerializerMethodField()
    nutrition = serializers.SerializerMethodField()
    weight_g = serializers.SerializerMethodField()
    weight_is_estimated = serializers.SerializerMethodField()
    allergens = serializers.SerializerMethodField()

    class Meta:
        model = MenuItem
        fields = (
            "id",
            "name",
            "description",
            "category",
            "veg_type",
            "goal_category",
            "base_price",
            "currency",
            "weight_g",
            "weight_is_estimated",
            "ingredients",
            "portions",
            "customizations",
            "nutrition",
            "allergens",
        )
        read_only_fields = fields

    def get_portions(self, obj):
        portions = [portion for portion in obj.portions.all() if portion.is_available]
        return MenuPortionSerializer(portions, many=True).data

    def get_customizations(self, obj):
        options = [
            option for option in obj.customizations.all() if option.is_available
        ]
        return MenuCustomizationSerializer(options, many=True).data

    def _base_quote(self, obj):
        if not hasattr(obj, "_nutrition_quote"):
            obj._nutrition_quote = calculate_meal_price(menu_item=obj)
        return obj._nutrition_quote

    def get_nutrition(self, obj):
        return NutritionFactsSerializer(self._base_quote(obj).nutrition).data

    def get_weight_g(self, obj):
        return format(self._base_quote(obj).weight_g, ".2f")

    def get_weight_is_estimated(self, obj):
        return self._base_quote(obj).weight_is_estimated

    def get_allergens(self, obj):
        return list(self._base_quote(obj).allergens)


class MenuItemManagementSerializer(serializers.ModelSerializer):
    ingredients = MenuItemIngredientSerializer(
        source="recipe_ingredients",
        many=True,
        read_only=True,
    )
    portions = MenuPortionSerializer(many=True, read_only=True)
    customizations = MenuCustomizationSerializer(many=True, read_only=True)
    recipe_weight_g = serializers.SerializerMethodField()
    estimated_ingredient_cost = serializers.SerializerMethodField()

    class Meta:
        model = MenuItem
        fields = (
            "id",
            "name",
            "description",
            "category",
            "veg_type",
            "goal_category",
            "bowl_weight_g",
            "base_price",
            "currency",
            "status",
            "recipe_weight_g",
            "estimated_ingredient_cost",
            "ingredients",
            "portions",
            "customizations",
        )
        read_only_fields = fields

    def get_recipe_weight_g(self, obj):
        return format(self._recipe_estimate(obj).weight_g, ".2f")

    def get_estimated_ingredient_cost(self, obj):
        return format(self._recipe_estimate(obj).ingredient_cost, ".2f")

    def _recipe_estimate(self, obj):
        if not hasattr(obj, "_recipe_estimate"):
            obj._recipe_estimate = estimate_recipe_cost(menu_item=obj)
        return obj._recipe_estimate


class MealQuoteRequestSerializer(serializers.Serializer):
    portion_id = serializers.IntegerField(required=False, allow_null=True)
    customization_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
    )


class NutritionFactsSerializer(serializers.Serializer):
    calories_kcal = serializers.DecimalField(max_digits=16, decimal_places=2)
    protein_g = serializers.DecimalField(max_digits=16, decimal_places=2)
    carbohydrates_g = serializers.DecimalField(max_digits=16, decimal_places=2)
    fat_g = serializers.DecimalField(max_digits=16, decimal_places=2)
    fiber_g = serializers.DecimalField(max_digits=16, decimal_places=2)
    sodium_mg = serializers.DecimalField(max_digits=16, decimal_places=2)


class MealQuoteResponseSerializer(serializers.Serializer):
    total_price = serializers.DecimalField(max_digits=16, decimal_places=2)
    currency = serializers.CharField(max_length=3)
    weight_g = serializers.DecimalField(max_digits=16, decimal_places=2)
    weight_is_estimated = serializers.BooleanField()
    nutrition = NutritionFactsSerializer()
    allergens = serializers.ListField(child=serializers.CharField())

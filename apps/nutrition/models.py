from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


class Kitchen(models.Model):
    class OwnershipType(models.TextChoices):
        PLATFORM = "platform", "GymTech AI kitchen"
        PARTNER = "partner", "Partner kitchen"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"

    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True)
    ownership_type = models.CharField(
        max_length=12,
        choices=OwnershipType.choices,
        default=OwnershipType.PARTNER,
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    description = models.TextField(blank=True)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100, db_index=True)
    state = models.CharField(max_length=100)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=32, blank=True)
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="registered_kitchens",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        indexes = [
            models.Index(
                fields=("status", "city"),
                name="kitchen_status_city_idx",
            ),
        ]

    def __str__(self):
        return self.name


class Allergen(models.Model):
    name = models.CharField(max_length=80, unique=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Ingredient(models.Model):
    kitchen = models.ForeignKey(
        Kitchen,
        on_delete=models.CASCADE,
        related_name="ingredients",
    )
    name = models.CharField(max_length=120)
    calories_kcal_per_100g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    protein_g_per_100g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    carbohydrates_g_per_100g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    fat_g_per_100g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    rate_per_kg = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    fiber_g_per_100g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    sodium_mg_per_100g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    source_label = models.CharField(max_length=240)
    is_verified = models.BooleanField(default=False)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="verified_ingredients",
        null=True,
        blank=True,
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    allergens = models.ManyToManyField(Allergen, blank=True, related_name="ingredients")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=("kitchen", "name"),
                name="unique_kitchen_ingredient_name",
            ),
        ]

    def clean(self):
        super().clean()
        if self.is_verified and (self.verified_by_id is None or self.verified_at is None):
            raise ValidationError(
                "Verified ingredients require a verifier and verification timestamp."
            )

    def __str__(self):
        return self.name


class MenuItem(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    class Category(models.TextChoices):
        BREAKFAST = "breakfast", "Breakfast"
        LUNCH = "lunch", "Lunch"
        DINNER = "dinner", "Dinner"
        SNACK = "snack", "Snack"
        BEVERAGE = "beverage", "Beverage"
        DESSERT = "dessert", "Dessert"
        OTHER = "other", "Other"

    class VegType(models.TextChoices):
        VEGETARIAN = "vegetarian", "Vegetarian"
        VEGAN = "vegan", "Vegan"
        EGG = "egg", "Egg"
        NON_VEGETARIAN = "non_vegetarian", "Non-vegetarian"
        UNSPECIFIED = "unspecified", "Unspecified"

    class GoalCategory(models.TextChoices):
        WEIGHT_GAIN = "weight_gain", "Weight gain"
        WEIGHT_LOSS = "weight_loss", "Weight loss"
        WEIGHT_MAINTENANCE = "weight_maintenance", "Weight maintenance"
        MUSCLE_BUILDING = "muscle_building", "Muscle building"
        GENERAL_FITNESS = "general_fitness", "General fitness"

    kitchen = models.ForeignKey(
        Kitchen,
        on_delete=models.CASCADE,
        related_name="menu_items",
    )
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    category = models.CharField(
        max_length=16,
        choices=Category.choices,
        default=Category.OTHER,
    )
    veg_type = models.CharField(
        max_length=16,
        choices=VegType.choices,
        default=VegType.UNSPECIFIED,
    )
    goal_category = models.CharField(
        max_length=24,
        choices=GoalCategory.choices,
        default=GoalCategory.GENERAL_FITNESS,
    )
    bowl_weight_g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0.01)],
    )
    base_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=("kitchen", "name"),
                name="unique_kitchen_menu_item_name",
            ),
        ]
        indexes = [
            models.Index(
                fields=("kitchen", "status"),
                name="menu_kitchen_status_idx",
            ),
        ]

    def __str__(self):
        return self.name


class MenuItemIngredient(models.Model):
    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.CASCADE,
        related_name="recipe_ingredients",
    )
    ingredient = models.ForeignKey(
        Ingredient,
        on_delete=models.PROTECT,
        related_name="menu_recipes",
    )
    amount_g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )

    class Meta:
        ordering = ("ingredient__name",)
        constraints = [
            models.UniqueConstraint(
                fields=("menu_item", "ingredient"),
                name="unique_menu_item_ingredient",
            ),
        ]

    def clean(self):
        super().clean()
        if (
            self.menu_item_id
            and self.ingredient_id
            and self.menu_item.kitchen_id != self.ingredient.kitchen_id
        ):
            raise ValidationError("Recipe ingredients must belong to the same kitchen.")

    def __str__(self):
        return f"{self.ingredient} in {self.menu_item}"


class MenuPortion(models.Model):
    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.CASCADE,
        related_name="portions",
    )
    name = models.CharField(max_length=80)
    multiplier = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    bowl_weight_g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0.01)],
    )
    price_delta = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )
    is_available = models.BooleanField(default=True)

    class Meta:
        ordering = ("multiplier", "name")
        constraints = [
            models.UniqueConstraint(
                fields=("menu_item", "name"),
                name="unique_menu_portion_name",
            ),
        ]

    def __str__(self):
        return f"{self.menu_item}: {self.name}"


class MenuCustomization(models.Model):
    class Action(models.TextChoices):
        ADD_INGREDIENT = "add", "Add ingredient"
        REMOVE_INGREDIENT = "remove", "Remove ingredient"

    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.CASCADE,
        related_name="customizations",
    )
    name = models.CharField(max_length=100)
    action = models.CharField(max_length=8, choices=Action.choices)
    ingredient = models.ForeignKey(
        Ingredient,
        on_delete=models.PROTECT,
        related_name="menu_customizations",
    )
    amount_g = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0.01)],
    )
    price_delta = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    is_available = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=("menu_item", "name"),
                name="unique_menu_customization_name",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(action="add", amount_g__isnull=False)
                    | models.Q(action="remove", amount_g__isnull=True)
                ),
                name="menu_custom_action_amount",
            ),
        ]

    def clean(self):
        super().clean()
        if self.menu_item_id and self.ingredient_id:
            if self.menu_item.kitchen_id != self.ingredient.kitchen_id:
                raise ValidationError(
                    "Customization ingredients must belong to the same kitchen."
                )
            if (
                self.action == self.Action.REMOVE_INGREDIENT
                and not self.menu_item.recipe_ingredients.filter(
                    ingredient_id=self.ingredient_id,
                ).exists()
            ):
                raise ValidationError(
                    "A removed ingredient must be part of the menu item recipe."
                )

    def __str__(self):
        return f"{self.menu_item}: {self.name}"

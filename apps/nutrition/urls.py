from django.urls import path

from .views import (
    KitchenIngredientListCreateView,
    KitchenListCreateView,
    KitchenMenuItemListCreateView,
    KitchenMenuView,
    MealQuoteView,
    PublishMenuItemView,
)


app_name = "nutrition"

urlpatterns = [
    path("kitchens/", KitchenListCreateView.as_view(), name="kitchen-list"),
    path(
        "kitchens/<int:kitchen_id>/menu/",
        KitchenMenuView.as_view(),
        name="kitchen-menu",
    ),
    path(
        "kitchens/<int:kitchen_id>/ingredients/",
        KitchenIngredientListCreateView.as_view(),
        name="kitchen-ingredients",
    ),
    path(
        "kitchens/<int:kitchen_id>/menu-items/",
        KitchenMenuItemListCreateView.as_view(),
        name="kitchen-menu-items",
    ),
    path(
        "menu-items/<int:menu_item_id>/publish/",
        PublishMenuItemView.as_view(),
        name="menu-item-publish",
    ),
    path(
        "menu-items/<int:menu_item_id>/quote/",
        MealQuoteView.as_view(),
        name="menu-item-quote",
    ),
]

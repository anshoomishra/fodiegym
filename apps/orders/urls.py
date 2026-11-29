from django.urls import path

from .views import (
    CancelOrderView,
    CartItemDetailView,
    CartItemsView,
    CartView,
    OrderDetailView,
    OrderListCreateView,
    OrderPreviewView,
    RepeatOrderPreviewView,
    RepeatOrderView,
)


app_name = "orders"

urlpatterns = [
    path("", OrderListCreateView.as_view(), name="order-list"),
    path("cart/", CartView.as_view(), name="cart"),
    path("cart/items/", CartItemsView.as_view(), name="cart-items"),
    path(
        "cart/items/<int:item_id>/",
        CartItemDetailView.as_view(),
        name="cart-item-detail",
    ),
    path("preview/", OrderPreviewView.as_view(), name="order-preview"),
    path(
        "<uuid:order_id>/repeat-preview/",
        RepeatOrderPreviewView.as_view(),
        name="order-repeat-preview",
    ),
    path(
        "<uuid:order_id>/cancel/",
        CancelOrderView.as_view(),
        name="order-cancel",
    ),
    path("<uuid:order_id>/repeat/", RepeatOrderView.as_view(), name="order-repeat"),
    path("<uuid:public_id>/", OrderDetailView.as_view(), name="order-detail"),
]

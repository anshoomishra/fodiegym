from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import ListAPIView, ListCreateAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.status import HTTP_200_OK
from rest_framework.views import APIView

from .models import Ingredient, Kitchen, MenuItem
from .selectors import (
    get_public_menu_item,
    list_kitchens,
    list_public_menu_items,
)
from .serializers import (
    IngredientCreateSerializer,
    IngredientSerializer,
    KitchenRegistrationSerializer,
    KitchenSerializer,
    MealQuoteRequestSerializer,
    MealQuoteResponseSerializer,
    MenuItemCreateSerializer,
    MenuItemManagementSerializer,
    MenuItemSerializer,
)
from .services import calculate_meal_price, publish_menu_item


class KitchenListCreateView(ListCreateAPIView):
    def get_queryset(self):
        user = self.request.user if self.request.user.is_authenticated else None
        return list_kitchens(user=user)

    def get_serializer_class(self):
        if self.request.method == "POST":
            return KitchenRegistrationSerializer
        return KitchenSerializer

    def get_permissions(self):
        permission_class = (
            IsAuthenticated if self.request.method == "POST" else AllowAny
        )
        return [permission_class()]


class KitchenMenuView(ListAPIView):
    serializer_class = MenuItemSerializer
    permission_classes = (AllowAny,)

    def get_queryset(self):
        get_object_or_404(
            Kitchen.objects.filter(status=Kitchen.Status.ACTIVE),
            pk=self.kwargs["kitchen_id"],
        )
        return list_public_menu_items(kitchen_id=self.kwargs["kitchen_id"])


class KitchenIngredientListCreateView(ListCreateAPIView):
    permission_classes = (IsAuthenticated,)

    def get_kitchen(self):
        kitchens = Kitchen.objects.all()
        if not self.request.user.is_staff:
            kitchens = kitchens.filter(registered_by=self.request.user)
        return get_object_or_404(kitchens, pk=self.kwargs["kitchen_id"])

    def get_queryset(self):
        return Ingredient.objects.filter(kitchen=self.get_kitchen()).prefetch_related(
            "allergens",
        )

    def get_serializer_class(self):
        if self.request.method == "POST":
            return IngredientCreateSerializer
        return IngredientSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["kitchen"] = self.get_kitchen()
        return context


class KitchenMenuItemListCreateView(ListCreateAPIView):
    permission_classes = (IsAuthenticated,)

    def get_kitchen(self):
        kitchens = Kitchen.objects.all()
        if not self.request.user.is_staff:
            kitchens = kitchens.filter(registered_by=self.request.user)
        return get_object_or_404(kitchens, pk=self.kwargs["kitchen_id"])

    def get_queryset(self):
        return (
            MenuItem.objects.filter(kitchen=self.get_kitchen())
            .prefetch_related(
                "recipe_ingredients__ingredient__allergens",
                "portions",
                "customizations__ingredient__allergens",
            )
            .order_by("name")
        )

    def get_serializer_class(self):
        if self.request.method == "POST":
            return MenuItemCreateSerializer
        return MenuItemManagementSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["kitchen"] = self.get_kitchen()
        return context

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        menu_item = serializer.save()
        return Response(
            MenuItemManagementSerializer(menu_item).data,
            status=status.HTTP_201_CREATED,
        )


class PublishMenuItemView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, menu_item_id):
        menu_item = get_object_or_404(
            MenuItem.objects.select_related("kitchen"),
            pk=menu_item_id,
        )
        if (
            not request.user.is_staff
            and menu_item.kitchen.registered_by_id != request.user.pk
        ):
            raise PermissionDenied("You do not manage this kitchen.")
        try:
            menu_item = publish_menu_item(menu_item=menu_item)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return Response(MenuItemManagementSerializer(menu_item).data)


class MealQuoteView(APIView):
    permission_classes = (AllowAny,)

    def post(self, request, menu_item_id):
        menu_item = get_public_menu_item(menu_item_id=menu_item_id)
        if menu_item is None:
            return Response(
                {"detail": "Menu item not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        request_serializer = MealQuoteRequestSerializer(data=request.data)
        request_serializer.is_valid(raise_exception=True)
        try:
            quote = calculate_meal_price(
                menu_item=menu_item,
                portion_id=request_serializer.validated_data.get("portion_id"),
                customization_ids=request_serializer.validated_data.get(
                    "customization_ids",
                    [],
                ),
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc

        return Response(
            MealQuoteResponseSerializer(quote).data,
            status=HTTP_200_OK,
        )

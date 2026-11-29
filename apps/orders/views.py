from rest_framework.exceptions import NotFound
from rest_framework import status
from rest_framework.generics import ListCreateAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Order
from .selectors import get_user_order, list_user_orders
from .serializers import (
    CartItemWriteSerializer,
    CartQuantitySerializer,
    CartResponseSerializer,
    OrderCreateSerializer,
    OrderPreviewRequestSerializer,
    OrderPreviewResponseSerializer,
    OrderSerializer,
    RepeatOrderPreviewRequestSerializer,
    RepeatOrderSerializer,
)
from .services import (
    cancel_order,
    clear_cart,
    get_cart,
    remove_cart_item,
)


class OrderListCreateView(ListCreateAPIView):
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return list_user_orders(user=self.request.user)

    def get_serializer_class(self):
        if self.request.method == "POST":
            return OrderCreateSerializer
        return OrderSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        orders = serializer.save()
        return Response(
            OrderSerializer(orders, many=True).data,
            status=status.HTTP_201_CREATED,
        )


class OrderDetailView(RetrieveAPIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = OrderSerializer
    lookup_field = "public_id"

    def get_queryset(self):
        return list_user_orders(user=self.request.user)


class OrderPreviewView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        serializer = OrderPreviewRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preview = serializer.save()
        return Response(OrderPreviewResponseSerializer(preview).data)


class RepeatOrderView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, order_id):
        source_order = get_user_order(
            user=request.user,
            public_id=order_id,
        )
        if source_order is None:
            raise NotFound("Order not found.")
        serializer = RepeatOrderSerializer(
            data=request.data,
            context={
                "request": request,
                "source_order": source_order,
            },
        )
        serializer.is_valid(raise_exception=True)
        orders = serializer.save()
        return Response(
            OrderSerializer(orders, many=True).data,
            status=status.HTTP_201_CREATED,
        )


class RepeatOrderPreviewView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, order_id):
        source_order = get_user_order(user=request.user, public_id=order_id)
        if source_order is None:
            raise NotFound("Order not found.")
        serializer = RepeatOrderPreviewRequestSerializer(
            data=request.data,
            context={"request": request, "source_order": source_order},
        )
        serializer.is_valid(raise_exception=True)
        preview = serializer.save()
        return Response(OrderPreviewResponseSerializer(preview).data)


class CartView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        return Response(CartResponseSerializer(get_cart(user=request.user)).data)

    def delete(self, request):
        clear_cart(user=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CartItemsView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        serializer = CartItemWriteSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(CartResponseSerializer(get_cart(user=request.user)).data)


class CartItemDetailView(APIView):
    permission_classes = (IsAuthenticated,)

    def patch(self, request, item_id):
        serializer = CartQuantitySerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.update(item_id, serializer.validated_data)
        return Response(CartResponseSerializer(get_cart(user=request.user)).data)

    def delete(self, request, item_id):
        remove_cart_item(user=request.user, item_id=item_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CancelOrderView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, order_id):
        order, cancelled = cancel_order(
            user=request.user,
            public_id=order_id,
        )
        if order is None:
            raise NotFound("Order not found.")
        if not cancelled:
            return Response(
                {
                    "detail": (
                        "The cancellation window has expired or this order is not "
                        "cancellable."
                    ),
                    "order": OrderSerializer(order).data,
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(OrderSerializer(order).data)

from rest_framework.exceptions import NotFound
from rest_framework import status
from rest_framework.generics import ListCreateAPIView, RetrieveAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Order
from .selectors import get_user_order, list_user_orders
from .serializers import (
    OrderCreateSerializer,
    OrderSerializer,
    RepeatOrderSerializer,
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

from rest_framework import mixins, status
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from .permissions import GymAccessPermission
from .selectors import list_gyms
from .serializers import (
    GymCreateSerializer,
    GymDiscoveryQuerySerializer,
    GymSerializer,
)
from .services import create_gym


class GymViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    lookup_field = "slug"
    permission_classes = (GymAccessPermission,)

    def get_queryset(self):
        query_serializer = GymDiscoveryQuerySerializer(
            data=self.request.query_params,
        )
        query_serializer.is_valid(raise_exception=True)
        user = self.request.user if self.request.user.is_authenticated else None
        return list_gyms(user=user, **query_serializer.validated_data)

    def get_serializer_class(self):
        if self.action == "create":
            return GymCreateSerializer
        return GymSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        gym = create_gym(owner=request.user, data=serializer.validated_data)
        response_serializer = GymSerializer(
            gym,
            context=self.get_serializer_context(),
        )
        return Response(
            response_serializer.data,
            status=status.HTTP_201_CREATED,
        )

from rest_framework import serializers

from .models import Gym


class GymCreateSerializer(serializers.ModelSerializer):
    latitude = serializers.FloatField(
        required=False,
        allow_null=True,
        min_value=-90,
        max_value=90,
    )
    longitude = serializers.FloatField(
        required=False,
        allow_null=True,
        min_value=-180,
        max_value=180,
    )
    facilities = serializers.ListField(
        child=serializers.CharField(max_length=100),
        required=False,
        default=list,
    )
    services = serializers.ListField(
        child=serializers.CharField(max_length=100),
        required=False,
        default=list,
    )

    class Meta:
        model = Gym
        fields = (
            "name",
            "description",
            "address",
            "city",
            "state",
            "postal_code",
            "latitude",
            "longitude",
            "starting_price",
            "contact_email",
            "contact_phone",
            "facilities",
            "services",
        )

    def validate(self, attrs):
        if (attrs.get("latitude") is None) != (attrs.get("longitude") is None):
            raise serializers.ValidationError(
                "Latitude and longitude must be provided together."
            )
        return attrs

    def validate_facilities(self, values):
        if len({value.casefold() for value in values}) != len(values):
            raise serializers.ValidationError("Facility names must be unique.")
        return values

    def validate_services(self, values):
        if len({value.casefold() for value in values}) != len(values):
            raise serializers.ValidationError("Service names must be unique.")
        return values


class GymDiscoveryQuerySerializer(serializers.Serializer):
    city = serializers.CharField(required=False, max_length=100)
    service = serializers.CharField(required=False, max_length=100)
    facility = serializers.CharField(required=False, max_length=100)
    min_price = serializers.DecimalField(
        required=False,
        max_digits=10,
        decimal_places=2,
        min_value=0,
    )
    max_price = serializers.DecimalField(
        required=False,
        max_digits=10,
        decimal_places=2,
        min_value=0,
    )
    min_rating = serializers.FloatField(required=False, min_value=1, max_value=5)
    latitude = serializers.FloatField(required=False, min_value=-90, max_value=90)
    longitude = serializers.FloatField(required=False, min_value=-180, max_value=180)
    radius_km = serializers.FloatField(
        required=False,
        default=10,
        min_value=0.1,
        max_value=100,
    )

    def validate(self, attrs):
        has_latitude = "latitude" in attrs
        has_longitude = "longitude" in attrs
        if has_latitude != has_longitude:
            raise serializers.ValidationError(
                "Latitude and longitude must be provided together."
            )
        if "radius_km" in self.initial_data and not has_latitude:
            raise serializers.ValidationError(
                "A radius requires both latitude and longitude."
            )
        if (
            attrs.get("min_price") is not None
            and attrs.get("max_price") is not None
            and attrs["min_price"] > attrs["max_price"]
        ):
            raise serializers.ValidationError(
                "min_price cannot be greater than max_price."
            )
        return attrs


class GymSerializer(serializers.ModelSerializer):
    latitude = serializers.SerializerMethodField()
    longitude = serializers.SerializerMethodField()
    facilities = serializers.SerializerMethodField()
    services = serializers.SerializerMethodField()
    average_rating = serializers.FloatField(
        read_only=True,
        allow_null=True,
        default=None,
    )
    distance_km = serializers.SerializerMethodField()

    class Meta:
        model = Gym
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "address",
            "city",
            "state",
            "postal_code",
            "latitude",
            "longitude",
            "starting_price",
            "currency",
            "contact_email",
            "contact_phone",
            "status",
            "facilities",
            "services",
            "average_rating",
            "distance_km",
        )
        read_only_fields = fields

    def get_latitude(self, obj):
        return obj.location.y if obj.location else None

    def get_longitude(self, obj):
        return obj.location.x if obj.location else None

    def get_facilities(self, obj):
        return [facility.name for facility in obj.facilities.all()]

    def get_services(self, obj):
        return [service.name for service in obj.services.all()]

    def get_distance_km(self, obj):
        distance = getattr(obj, "distance", None)
        return distance.km if distance is not None else None

from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.contrib.gis.db.models.functions import Distance
from django.db.models import Avg, Q

from .models import Gym


def list_gyms(
    *,
    user=None,
    city=None,
    service=None,
    facility=None,
    min_price=None,
    max_price=None,
    min_rating=None,
    latitude=None,
    longitude=None,
    radius_km=10,
):
    visibility = Q(status=Gym.Status.ACTIVE)
    if user is not None and user.is_authenticated:
        visibility |= Q(
            memberships__user=user,
            memberships__status="active",
        )

    gyms = Gym.objects.filter(visibility).distinct()
    if city:
        gyms = gyms.filter(city__iexact=city)
    if service:
        gyms = gyms.filter(services__name__iexact=service)
    if facility:
        gyms = gyms.filter(facilities__name__iexact=facility)
    if min_price is not None:
        gyms = gyms.filter(starting_price__gte=min_price)
    if max_price is not None:
        gyms = gyms.filter(starting_price__lte=max_price)

    gyms = gyms.annotate(average_rating=Avg("reviews__rating"))
    if min_rating is not None:
        gyms = gyms.filter(average_rating__gte=min_rating)
    if latitude is not None and longitude is not None:
        point = Point(longitude, latitude, srid=4326)
        gyms = gyms.filter(location__distance_lte=(point, D(km=radius_km)))
        gyms = gyms.annotate(distance=Distance("location", point))

    return gyms.prefetch_related("facilities", "services").order_by("name")

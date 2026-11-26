from uuid import uuid4

from django.contrib.gis.geos import Point
from django.db import transaction
from django.utils.text import slugify

from .models import Gym, GymFacility, GymMembership, GymService


@transaction.atomic
def create_gym(*, owner, data):
    values = dict(data)
    latitude = values.pop("latitude", None)
    longitude = values.pop("longitude", None)
    facilities = list(dict.fromkeys(values.pop("facilities", [])))
    services = list(dict.fromkeys(values.pop("services", [])))

    location = None
    if latitude is not None and longitude is not None:
        location = Point(longitude, latitude, srid=4326)

    base_slug = slugify(values["name"]) or "gym"
    gym = Gym.objects.create(
        **values,
        slug=f"{base_slug}-{uuid4().hex[:8]}",
        location=location,
        created_by=owner,
    )
    GymMembership.objects.create(
        gym=gym,
        user=owner,
        role=GymMembership.Role.OWNER,
    )
    GymFacility.objects.bulk_create(
        [GymFacility(gym=gym, name=name) for name in facilities]
    )
    GymService.objects.bulk_create(
        [GymService(gym=gym, name=name) for name in services]
    )
    return gym

from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User

from .models import Gym, GymReview
from .services import create_gym


pytestmark = pytest.mark.django_db


def create_owner(email):
    return User.objects.create_user(
        email=email,
        password="Secure-Password-903!",
    )


def create_active_gym(owner, *, name, latitude, longitude, services, facilities):
    gym = create_gym(
        owner=owner,
        data={
            "name": name,
            "address": "1 Fitness Road",
            "city": "Kanpur",
            "state": "Uttar Pradesh",
            "starting_price": Decimal("1500.00"),
            "latitude": latitude,
            "longitude": longitude,
            "services": services,
            "facilities": facilities,
        },
    )
    gym.status = Gym.Status.ACTIVE
    gym.save(update_fields=("status",))
    return gym


def test_gym_creation_is_atomic_and_registers_owner_membership():
    owner = create_owner("owner@example.com")

    gym = create_gym(
        owner=owner,
        data={
            "name": "Kanpur Strength Club",
            "address": "1 Fitness Road",
            "city": "Kanpur",
            "state": "Uttar Pradesh",
            "latitude": 26.4499,
            "longitude": 80.3319,
            "services": ["Yoga", "Strength training"],
            "facilities": ["Weights"],
        },
    )

    assert gym.status == Gym.Status.PENDING
    assert gym.location.x == pytest.approx(80.3319)
    assert gym.location.y == pytest.approx(26.4499)
    assert gym.memberships.get(user=owner).role == "owner"
    assert list(gym.services.values_list("name", flat=True)) == [
        "Strength training",
        "Yoga",
    ]
    assert list(gym.facilities.values_list("name", flat=True)) == ["Weights"]


def test_only_active_gyms_are_public_and_owners_can_see_their_pending_gym():
    owner = create_owner("owner@example.com")
    other_owner = create_owner("other@example.com")
    pending = create_gym(
        owner=owner,
        data={
            "name": "Pending Club",
            "address": "1 Fitness Road",
            "city": "Kanpur",
            "state": "Uttar Pradesh",
        },
    )
    create_gym(
        owner=other_owner,
        data={
            "name": "Other Pending Club",
            "address": "2 Fitness Road",
            "city": "Kanpur",
            "state": "Uttar Pradesh",
        },
    )

    public_response = APIClient().get("/api/v1/gyms/")
    owner_client = APIClient()
    owner_client.force_authenticate(owner)
    owner_response = owner_client.get("/api/v1/gyms/")

    assert public_response.status_code == 200
    assert public_response.data["results"] == []
    assert [gym["id"] for gym in owner_response.data["results"]] == [pending.id]


def test_discovery_filters_active_gyms_by_location_service_and_rating():
    owner = create_owner("owner@example.com")
    nearby = create_active_gym(
        owner,
        name="Nearby Yoga",
        latitude=26.4499,
        longitude=80.3319,
        services=["Yoga"],
        facilities=["Weights"],
    )
    far_away = create_active_gym(
        owner,
        name="Far Away Yoga",
        latitude=27.2,
        longitude=80.3319,
        services=["Yoga"],
        facilities=["Weights"],
    )
    GymReview.objects.create(gym=nearby, user=owner, rating=5)
    GymReview.objects.create(gym=far_away, user=owner, rating=5)

    response = APIClient().get(
        "/api/v1/gyms/",
        {
            "city": "kanpur",
            "service": "yoga",
            "facility": "weights",
            "min_price": "1000",
            "max_price": "2000",
            "min_rating": "4",
            "latitude": "26.4499",
            "longitude": "80.3319",
            "radius_km": "5",
        },
    )

    assert response.status_code == 200
    assert [gym["id"] for gym in response.data["results"]] == [nearby.id]
    assert response.data["results"][0]["distance_km"] == pytest.approx(0, abs=0.01)

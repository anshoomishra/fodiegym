import pytest
from rest_framework.test import APIClient

from .models import User


pytestmark = pytest.mark.django_db


def test_registration_creates_email_user_and_jwt_login():
    client = APIClient()
    registration = client.post(
        "/api/v1/auth/register/",
        {
            "email": "member@example.com",
            "password": "Secure-Password-903!",
            "first_name": "Asha",
        },
        format="json",
    )

    assert registration.status_code == 201
    user = User.objects.get(email="member@example.com")
    assert user.check_password("Secure-Password-903!")
    assert User.USERNAME_FIELD == "email"

    login = client.post(
        "/api/v1/auth/token/",
        {
            "email": "member@example.com",
            "password": "Secure-Password-903!",
        },
        format="json",
    )

    assert login.status_code == 200
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    current_user = client.get("/api/v1/auth/me/")

    assert current_user.status_code == 200
    assert current_user.data["email"] == "member@example.com"


def test_account_email_is_normalized():
    user = User.objects.create_user(
        email="Member@Example.COM",
        password="Secure-Password-903!",
    )

    assert user.email == "member@example.com"


def test_logout_blacklists_only_the_authenticated_users_refresh_token():
    user = User.objects.create_user(
        email="member@example.com",
        password="Secure-Password-903!",
    )
    client = APIClient()
    login = client.post(
        "/api/v1/auth/token/",
        {"email": user.email, "password": "Secure-Password-903!"},
        format="json",
    )
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

    logout = client.post(
        "/api/v1/auth/logout/",
        {"refresh": login.data["refresh"]},
        format="json",
    )
    refresh = client.post(
        "/api/v1/auth/token/refresh/",
        {"refresh": login.data["refresh"]},
        format="json",
    )

    assert logout.status_code == 204
    assert refresh.status_code == 401


def test_registration_rejects_short_password():
    response = APIClient().post(
        "/api/v1/auth/register/",
        {"email": "member@example.com", "password": "short"},
        format="json",
    )

    assert response.status_code == 400
    assert "password" in response.data

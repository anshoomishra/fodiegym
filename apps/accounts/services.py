from django.db import transaction

from .models import User


@transaction.atomic
def create_account(*, email, password, first_name="", last_name="", phone_number=""):
    return User.objects.create_user(
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        phone_number=phone_number,
    )

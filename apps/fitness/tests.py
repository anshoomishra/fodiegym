from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib import admin
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.gyms.models import Gym, GymMembership
from apps.gyms.services import create_gym

from .models import (
    DailyCheckIn,
    ExerciseLog,
    ExerciseTarget,
    FitnessBuddyConnection,
    FitnessEnrollment,
    FitnessProgram,
    FitnessProgramDay,
    MealLog,
    ProgressMeasurement,
)
from .services import create_fitness_program


pytestmark = pytest.mark.django_db


def create_user(email):
    return User.objects.create_user(
        email=email,
        password="Secure-Password-903!",
    )


def create_active_gym(owner, name="Kanpur Fitness Club"):
    gym = create_gym(
        owner=owner,
        data={
            "name": name,
            "address": "1 Fitness Road",
            "city": "Kanpur",
            "state": "Uttar Pradesh",
        },
    )
    gym.status = Gym.Status.ACTIVE
    gym.save(update_fields=("status",))
    return gym


def create_program(trainer, gym, *, price=Decimal("0.00"), schedule=None, title=None):
    return create_fitness_program(
        trainer=trainer,
        data={
            "gym": gym,
            "title": title or f"{gym.name} Strength Plan",
            "description": "A coach-led training block.",
            "goal": "muscle_building",
            "duration_days": 28,
            "max_participants": 10,
            "subscription_price": price,
            "currency": "INR",
            "weekly_schedule": schedule
            if schedule is not None
            else [
                {
                    "day_number": 1,
                    "title": "Foundation strength",
                    "workout_notes": "Use the assigned form and rest between sets.",
                    "meal_guidance": "Follow your coach-provided meal notes.",
                    "recovery_notes": "Take a rest break if needed.",
                    "exercise_targets": [
                        {
                            "name": "Push-ups",
                            "target_sets": 3,
                            "target_reps": 10,
                            "ordering": 0,
                        }
                    ],
                }
            ],
        },
    )


def test_trainer_can_publish_program_and_public_list_shows_coach_plan():
    owner = create_user("owner@example.com")
    trainer = create_user("trainer@example.com")
    gym = create_active_gym(owner)
    GymMembership.objects.create(
        gym=gym,
        user=trainer,
        role=GymMembership.Role.TRAINER,
        status=GymMembership.Status.ACTIVE,
    )
    client = APIClient()
    client.force_authenticate(trainer)

    response = client.post(
        "/api/v1/fitness/programs/",
        {
            "gym": gym.pk,
            "title": "Kanpur Muscle Builder",
            "goal": "muscle_building",
            "duration_days": 28,
            "subscription_price": "499.00",
            "weekly_schedule": [
                {
                    "day_number": 1,
                    "title": "Upper body",
                    "workout_notes": "Coach-set session.",
                    "meal_guidance": "Use the meal notes from your trainer.",
                    "exercise_targets": [
                        {
                            "name": "Chin-ups",
                            "target_sets": 3,
                            "target_reps": 5,
                        }
                    ],
                }
            ],
        },
        format="json",
    )

    assert response.status_code == 201
    assert response.data["status"] == "published"
    assert response.data["weekly_schedule"][0]["exercise_targets"][0]["name"] == "Chin-ups"

    public_response = APIClient().get("/api/v1/fitness/programs/")
    assert public_response.status_code == 200
    assert public_response.data["results"][0]["title"] == "Kanpur Muscle Builder"
    assert public_response.data["results"][0]["trainer_name"] == "Gym trainer"
    assert "trainer_email" not in public_response.data["results"][0]


def test_paid_enrollment_is_locked_until_trainer_records_payment():
    owner = create_user("owner@example.com")
    member = create_user("member@example.com")
    gym = create_active_gym(owner)
    program = create_program(owner, gym, price=Decimal("499.00"))
    member_client = APIClient()
    member_client.force_authenticate(member)

    enrolled = member_client.post(
        f"/api/v1/fitness/programs/{program.pk}/enroll/",
        {},
        format="json",
    )
    assert enrolled.status_code == 201
    assert enrolled.data["status"] == FitnessEnrollment.Status.PENDING_PAYMENT
    assert enrolled.data["payment_status"] == FitnessEnrollment.PaymentStatus.PENDING
    assert enrolled.data["start_date"] is None

    blocked_check_in = member_client.post(
        f"/api/v1/fitness/enrollments/{enrolled.data['id']}/check-ins/",
        {"exercise_logs": []},
        format="json",
    )
    assert blocked_check_in.status_code == 400

    trainer_client = APIClient()
    trainer_client.force_authenticate(owner)
    payment_response = trainer_client.post(
        f"/api/v1/fitness/trainer/enrollments/{enrolled.data['id']}/confirm-payment/",
        {},
        format="json",
    )
    assert payment_response.status_code == 200
    assert payment_response.data["status"] == FitnessEnrollment.Status.ACTIVE
    assert payment_response.data["payment_status"] == FitnessEnrollment.PaymentStatus.PAID
    assert payment_response.data["start_date"] is not None


def test_free_enrollment_activates_and_open_enrollment_capacity_is_enforced():
    owner = create_user("owner@example.com")
    first_member = create_user("first@example.com")
    second_member = create_user("second@example.com")
    gym = create_active_gym(owner)
    program = create_program(owner, gym)
    program.max_participants = 1
    program.save(update_fields=("max_participants",))

    client = APIClient()
    client.force_authenticate(first_member)
    response = client.post(
        f"/api/v1/fitness/programs/{program.pk}/enroll/",
        {},
        format="json",
    )
    assert response.status_code == 201
    assert response.data["status"] == FitnessEnrollment.Status.ACTIVE
    assert response.data["payment_status"] == FitnessEnrollment.PaymentStatus.NOT_REQUIRED
    assert response.data["start_date"] is not None
    assert response.data["end_date"] is not None

    duplicate = client.post(
        f"/api/v1/fitness/programs/{program.pk}/enroll/",
        {},
        format="json",
    )
    assert duplicate.status_code == 400

    other_client = APIClient()
    other_client.force_authenticate(second_member)
    full_program = other_client.post(
        f"/api/v1/fitness/programs/{program.pk}/enroll/",
        {},
        format="json",
    )
    assert full_program.status_code == 400


def test_expired_enrollment_is_completed_and_member_can_renew():
    owner = create_user("owner@example.com")
    member = create_user("member@example.com")
    gym = create_active_gym(owner)
    program = create_program(owner, gym)
    expired = FitnessEnrollment.objects.create(
        program=program,
        member=member,
        status=FitnessEnrollment.Status.ACTIVE,
        payment_status=FitnessEnrollment.PaymentStatus.NOT_REQUIRED,
        price_at_enrollment=Decimal("0.00"),
        start_date=timezone.localdate() - timedelta(days=28),
        end_date=timezone.localdate() - timedelta(days=1),
    )
    client = APIClient()
    client.force_authenticate(member)

    enrollment_list = client.get("/api/v1/fitness/enrollments/")
    assert enrollment_list.data["results"][0]["status"] == FitnessEnrollment.Status.COMPLETED

    renewal = client.post(
        f"/api/v1/fitness/programs/{program.pk}/enroll/",
        {},
        format="json",
    )
    assert renewal.status_code == 201
    assert renewal.data["status"] == FitnessEnrollment.Status.ACTIVE
    expired.refresh_from_db()
    assert expired.status == FitnessEnrollment.Status.COMPLETED


def test_check_in_and_next_day_schedule_use_logged_adherence_and_trainer_targets():
    owner = create_user("owner@example.com")
    member = create_user("member@example.com")
    gym = create_active_gym(owner)
    program = create_program(
        owner,
        gym,
        schedule=[
            {
                "day_number": 1,
                "title": "Strength A",
                "workout_notes": "Complete the assigned sets.",
                "meal_guidance": "Trainer's verified plan.",
                "exercise_targets": [
                    {
                        "name": "Push-ups",
                        "target_sets": 3,
                        "target_reps": 10,
                    }
                ],
            },
            {
                "day_number": 2,
                "title": "Strength B",
                "workout_notes": "Follow the next coach-set session.",
                "meal_guidance": "Use the meal notes provided by your trainer.",
                "exercise_targets": [
                    {
                        "name": "Chin-ups",
                        "target_sets": 2,
                        "target_reps": 5,
                    }
                ],
            },
        ],
    )
    enrollment = FitnessEnrollment.objects.create(
        program=program,
        member=member,
        status=FitnessEnrollment.Status.ACTIVE,
        payment_status=FitnessEnrollment.PaymentStatus.NOT_REQUIRED,
        price_at_enrollment=Decimal("0.00"),
        start_date=timezone.localdate(),
        end_date=timezone.localdate() + timedelta(days=27),
    )
    client = APIClient()
    client.force_authenticate(member)

    check_in = client.post(
        f"/api/v1/fitness/enrollments/{enrollment.pk}/check-ins/",
        {
            "energy_level": 4,
            "exercise_logs": [
                {
                    "exercise_name": "Push-ups",
                    "sets": 3,
                    "reps_per_set": 8,
                }
            ],
            "meal_logs": [
                {
                    "meal_name": "Lunch",
                    "meal_type": "lunch",
                    "status": "skipped",
                }
            ],
        },
        format="json",
    )
    assert check_in.status_code == 201
    assert check_in.data["exercise_logs"][0]["reps_per_set"] == 8
    assert check_in.data["meal_logs"][0]["status"] == "skipped"

    schedule_response = client.get(
        f"/api/v1/fitness/enrollments/{enrollment.pk}/schedule/"
    )
    assert schedule_response.status_code == 200
    assert schedule_response.data["title"] == "Strength B"
    assert schedule_response.data["exercise_targets"][0]["name"] == "Chin-ups"
    assert schedule_response.data["adherence"]["meals_skipped"] == 1
    assert "marked 1 meal" in schedule_response.data["adherence"]["note"]

    measurement = client.post(
        f"/api/v1/fitness/enrollments/{enrollment.pk}/measurements/",
        {"weight_kg": "74.50"},
        format="json",
    )
    assert measurement.status_code == 201
    assert measurement.data["weight_kg"] == "74.50"


def test_members_cannot_read_other_members_private_logs():
    owner = create_user("owner@example.com")
    member = create_user("member@example.com")
    other_member = create_user("other@example.com")
    gym = create_active_gym(owner)
    program = create_program(owner, gym)
    enrollment = FitnessEnrollment.objects.create(
        program=program,
        member=member,
        status=FitnessEnrollment.Status.ACTIVE,
        payment_status=FitnessEnrollment.PaymentStatus.NOT_REQUIRED,
        price_at_enrollment=Decimal("0.00"),
        start_date=timezone.localdate(),
        end_date=timezone.localdate() + timedelta(days=27),
    )
    client = APIClient()
    client.force_authenticate(other_member)

    response = client.get(f"/api/v1/fitness/enrollments/{enrollment.pk}/")
    assert response.status_code == 404


def test_buddy_summary_requires_opt_in_and_never_contains_meals_or_measurements():
    owner = create_user("owner@example.com")
    member = create_user("member@example.com")
    buddy = create_user("buddy@example.com")
    gym = create_active_gym(owner)
    program = create_program(owner, gym)
    enrollment = FitnessEnrollment.objects.create(
        program=program,
        member=member,
        status=FitnessEnrollment.Status.ACTIVE,
        payment_status=FitnessEnrollment.PaymentStatus.NOT_REQUIRED,
        price_at_enrollment=Decimal("0.00"),
        start_date=timezone.localdate(),
        end_date=timezone.localdate() + timedelta(days=27),
    )
    member_client = APIClient()
    member_client.force_authenticate(member)
    check_in = member_client.post(
        f"/api/v1/fitness/enrollments/{enrollment.pk}/check-ins/",
        {
            "exercise_logs": [
                {
                    "exercise_name": "Push-ups",
                    "sets": 2,
                    "reps_per_set": 10,
                }
            ],
            "meal_logs": [
                {"meal_name": "Private lunch", "meal_type": "lunch", "status": "taken"}
            ],
        },
        format="json",
    )
    assert check_in.status_code == 201

    invitation = member_client.post(
        "/api/v1/fitness/buddies/",
        {"recipient_email": buddy.email},
        format="json",
    )
    assert invitation.status_code == 201
    assert invitation.data["share_progress"] is False
    connection_id = invitation.data["id"]

    buddy_client = APIClient()
    buddy_client.force_authenticate(buddy)
    accepted = buddy_client.post(
        f"/api/v1/fitness/buddies/{connection_id}/accept/",
        {},
        format="json",
    )
    assert accepted.status_code == 200
    hidden_summary = buddy_client.get(
        f"/api/v1/fitness/buddies/{connection_id}/summary/"
    )
    assert hidden_summary.status_code == 400

    shared = member_client.patch(
        f"/api/v1/fitness/buddies/{connection_id}/sharing/",
        {"share_progress": True},
        format="json",
    )
    assert shared.status_code == 200
    summary = buddy_client.get(
        f"/api/v1/fitness/buddies/{connection_id}/summary/"
    )
    assert summary.status_code == 200
    assert summary.data["programs"][0]["check_ins_last_7_days"] == 1
    assert "Private lunch" not in str(summary.data)
    assert "weight_kg" not in summary.data
    connection = FitnessBuddyConnection.objects.get(pk=connection_id)
    sharing_enabled = (
        connection.user_one_shares_summary
        if member.pk == connection.user_one_id
        else connection.user_two_shares_summary
    )
    assert sharing_enabled is True


def test_fitness_models_are_registered_in_admin():
    assert all(
        admin.site.is_registered(model)
        for model in (
            FitnessProgram,
            FitnessProgramDay,
            ExerciseTarget,
            FitnessEnrollment,
            DailyCheckIn,
            ExerciseLog,
            MealLog,
            ProgressMeasurement,
            FitnessBuddyConnection,
        )
    )

from django.db.models import Q

from apps.gyms.models import Gym, GymMembership

from .models import (
    FitnessBuddyConnection,
    FitnessEnrollment,
    FitnessProgram,
)


def list_published_programs():
    return (
        FitnessProgram.objects.filter(
            status=FitnessProgram.Status.PUBLISHED,
            gym__status=Gym.Status.ACTIVE,
        )
        .select_related("gym", "trainer")
        .prefetch_related("weekly_schedule__exercise_targets")
        .order_by("title")
    )


def list_member_enrollments(*, member):
    return (
        FitnessEnrollment.objects.filter(member=member)
        .select_related("program__gym", "program__trainer")
        .order_by("-created_at")
    )


def list_trainer_enrollments(*, trainer):
    if trainer.is_superuser:
        queryset = FitnessEnrollment.objects.all()
    else:
        trainer_gym_ids = GymMembership.objects.filter(
            user=trainer,
            status=GymMembership.Status.ACTIVE,
            role=GymMembership.Role.TRAINER,
        ).values_list("gym_id", flat=True)
        owner_gym_ids = GymMembership.objects.filter(
            user=trainer,
            status=GymMembership.Status.ACTIVE,
            role=GymMembership.Role.OWNER,
        ).values_list("gym_id", flat=True)
        queryset = FitnessEnrollment.objects.filter(
            Q(
                program__trainer=trainer,
                program__gym_id__in=trainer_gym_ids,
            )
            | Q(program__gym_id__in=owner_gym_ids)
        )
    return queryset.select_related(
        "member",
        "program__gym",
        "program__trainer",
    ).order_by("-created_at")


def list_buddy_connections(*, user):
    return (
        FitnessBuddyConnection.objects.filter(
            Q(user_one=user) | Q(user_two=user)
        )
        .select_related("user_one", "user_two", "requested_by")
        .order_by("-created_at")
    )

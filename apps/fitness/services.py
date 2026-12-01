from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.gyms.models import Gym, GymMembership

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


def _is_program_manager(user, gym):
    if user.is_superuser:
        return True
    return GymMembership.objects.filter(
        gym=gym,
        user=user,
        status=GymMembership.Status.ACTIVE,
        role__in=(GymMembership.Role.OWNER, GymMembership.Role.TRAINER),
    ).exists()


def _is_enrollment_trainer(user, enrollment):
    if user.is_superuser or user.is_staff:
        return True
    is_owner = GymMembership.objects.filter(
        gym=enrollment.program.gym,
        user=user,
        status=GymMembership.Status.ACTIVE,
        role=GymMembership.Role.OWNER,
    ).exists()
    return is_owner or (
        enrollment.program.trainer_id == user.pk
        and _is_program_manager(user, enrollment.program.gym)
    )


def _run_program_day_create(program, day_data):
    exercise_targets = day_data.pop("exercise_targets", [])
    day = FitnessProgramDay.objects.create(program=program, **day_data)
    ExerciseTarget.objects.bulk_create(
        [
            ExerciseTarget(program_day=day, **target_data)
            for target_data in exercise_targets
        ]
    )


@transaction.atomic
def create_fitness_program(*, trainer, data):
    values = dict(data)
    gym = values.pop("gym")
    weekly_schedule = values.pop("weekly_schedule", [])
    if gym.status != Gym.Status.ACTIVE:
        raise ValidationError("Programs can only be created for active gyms.")
    if not _is_program_manager(trainer, gym):
        raise ValidationError("You must be an active trainer or owner at this gym.")

    program = FitnessProgram.objects.create(
        gym=gym,
        trainer=trainer,
        status=FitnessProgram.Status.PUBLISHED,
        **values,
    )
    for day_data in weekly_schedule:
        _run_program_day_create(program, dict(day_data))
    return program


def _enrollment_dates(program, start_date):
    return start_date, start_date + timedelta(days=program.duration_days - 1)


@transaction.atomic
def enroll_member(*, program, member):
    try:
        program = FitnessProgram.objects.select_for_update().select_related(
            "gym"
        ).get(
            pk=program.pk,
            status=FitnessProgram.Status.PUBLISHED,
            gym__status=Gym.Status.ACTIVE,
        )
    except FitnessProgram.DoesNotExist as exc:
        raise ValidationError("This fitness program is not available.") from exc

    FitnessEnrollment.objects.filter(
        program=program,
        member=member,
        status=FitnessEnrollment.Status.ACTIVE,
        end_date__lt=timezone.localdate(),
    ).update(
        status=FitnessEnrollment.Status.COMPLETED,
        updated_at=timezone.now(),
    )

    if FitnessEnrollment.objects.filter(
        program=program,
        member=member,
        status__in=(
            FitnessEnrollment.Status.PENDING_PAYMENT,
            FitnessEnrollment.Status.ACTIVE,
        ),
    ).exists():
        raise ValidationError("You already have an open enrollment for this program.")

    if program.max_participants is not None:
        current_count = FitnessEnrollment.objects.filter(
            program=program,
            status__in=(
                FitnessEnrollment.Status.PENDING_PAYMENT,
                FitnessEnrollment.Status.ACTIVE,
            ),
        ).count()
        if current_count >= program.max_participants:
            raise ValidationError("This program has reached its participant limit.")

    price = program.subscription_price
    if price == 0:
        start_date = timezone.localdate()
        start_date, end_date = _enrollment_dates(program, start_date)
        return FitnessEnrollment.objects.create(
            program=program,
            member=member,
            status=FitnessEnrollment.Status.ACTIVE,
            payment_status=FitnessEnrollment.PaymentStatus.NOT_REQUIRED,
            price_at_enrollment=price,
            start_date=start_date,
            end_date=end_date,
        )

    return FitnessEnrollment.objects.create(
        program=program,
        member=member,
        status=FitnessEnrollment.Status.PENDING_PAYMENT,
        payment_status=FitnessEnrollment.PaymentStatus.PENDING,
        price_at_enrollment=price,
    )


@transaction.atomic
def activate_enrollment_after_payment(*, enrollment):
    enrollment = FitnessEnrollment.objects.select_for_update().select_related(
        "program"
    ).get(pk=enrollment.pk)
    if (
        enrollment.status != FitnessEnrollment.Status.PENDING_PAYMENT
        or enrollment.payment_status != FitnessEnrollment.PaymentStatus.PENDING
    ):
        raise ValidationError("This enrollment is not awaiting payment.")

    start_date = timezone.localdate()
    start_date, end_date = _enrollment_dates(enrollment.program, start_date)
    enrollment.payment_status = FitnessEnrollment.PaymentStatus.PAID
    enrollment.status = FitnessEnrollment.Status.ACTIVE
    enrollment.start_date = start_date
    enrollment.end_date = end_date
    enrollment.save(
        update_fields=(
            "payment_status",
            "status",
            "start_date",
            "end_date",
            "updated_at",
        )
    )
    return enrollment


@transaction.atomic
def record_enrollment_payment(*, enrollment, recorded_by):
    enrollment = FitnessEnrollment.objects.select_for_update().select_related(
        "program__gym"
    ).get(pk=enrollment.pk)
    if not _is_enrollment_trainer(recorded_by, enrollment):
        raise ValidationError(
            "Only the assigned trainer, gym owner, or an administrator can record payment."
        )
    return activate_enrollment_after_payment(enrollment=enrollment)


@transaction.atomic
def submit_daily_checkin(*, enrollment, member, data):
    enrollment = FitnessEnrollment.objects.select_for_update().select_related(
        "program"
    ).get(pk=enrollment.pk, member=member)
    if enrollment.status != FitnessEnrollment.Status.ACTIVE:
        raise ValidationError("Only active program enrollments can be logged.")

    values = dict(data)
    logged_on = values.pop("logged_on", timezone.localdate())
    today = timezone.localdate()
    if logged_on > today:
        raise ValidationError("A check-in cannot be recorded for a future date.")
    if enrollment.start_date is None or logged_on < enrollment.start_date:
        raise ValidationError("The check-in date is outside this enrollment.")
    if enrollment.end_date is not None and logged_on > enrollment.end_date:
        raise ValidationError("The check-in date is outside this enrollment.")

    exercise_logs = values.pop("exercise_logs", [])
    meal_logs = values.pop("meal_logs", [])
    check_in, created = DailyCheckIn.objects.get_or_create(
        enrollment=enrollment,
        logged_on=logged_on,
        defaults=values,
    )
    if not created:
        raise ValidationError("A check-in already exists for this date.")

    ExerciseLog.objects.bulk_create(
        [ExerciseLog(check_in=check_in, **log_data) for log_data in exercise_logs]
    )
    meal_objects = []
    for log_data in meal_logs:
        meal = dict(log_data)
        menu_item = meal.pop("menu_item", None)
        if menu_item is not None and not meal.get("meal_name"):
            meal["meal_name"] = menu_item.name
        meal_objects.append(
            MealLog(check_in=check_in, menu_item=menu_item, **meal)
        )
    MealLog.objects.bulk_create(meal_objects)
    return check_in


@transaction.atomic
def record_progress_measurement(*, enrollment, member, data):
    enrollment = (
        FitnessEnrollment.objects.select_for_update()
        .filter(
            pk=enrollment.pk,
            member=member,
            status=FitnessEnrollment.Status.ACTIVE,
        )
        .first()
    )
    if enrollment is None:
        raise ValidationError("Only your active program enrollments can be updated.")
    values = dict(data)
    recorded_on = values.pop("recorded_on", timezone.localdate())
    today = timezone.localdate()
    if recorded_on > today:
        raise ValidationError("A measurement cannot be recorded for a future date.")
    if enrollment.start_date is None or recorded_on < enrollment.start_date:
        raise ValidationError("The measurement date is outside this enrollment.")
    if enrollment.end_date is not None and recorded_on > enrollment.end_date:
        raise ValidationError("The measurement date is outside this enrollment.")
    if not any(
        values.get(field) is not None
        for field in ("weight_kg", "waist_cm", "hip_cm", "chest_cm")
    ):
        raise ValidationError("Enter at least one body measurement.")
    if ProgressMeasurement.objects.filter(
        enrollment=enrollment,
        recorded_on=recorded_on,
    ).exists():
        raise ValidationError("A measurement already exists for this date.")
    return ProgressMeasurement.objects.create(
        enrollment=enrollment,
        recorded_on=recorded_on,
        **values,
    )


def generate_next_day_schedule(*, enrollment, today=None):
    enrollment = (
        FitnessEnrollment.objects.select_related("program")
        .filter(pk=enrollment.pk, status=FitnessEnrollment.Status.ACTIVE)
        .first()
    )
    if enrollment is None:
        raise ValidationError("A next-day schedule requires an active enrollment.")
    today = today or timezone.localdate()
    scheduled_for = today + timedelta(days=1)
    if enrollment.start_date is None or enrollment.end_date is None:
        raise ValidationError("The enrollment does not have an active date range.")
    if not enrollment.start_date <= today <= enrollment.end_date:
        raise ValidationError("The enrollment is not active today.")
    if scheduled_for > enrollment.end_date:
        return {
            "scheduled_for": scheduled_for,
            "program_day": None,
            "title": None,
            "workout_notes": "",
            "meal_guidance": "",
            "recovery_notes": "",
            "exercise_targets": [],
            "source": "program_ends_today",
            "adherence": _daily_adherence(enrollment, today),
        }

    program_day_number = ((scheduled_for - enrollment.start_date).days % 7) + 1
    program_day = (
        FitnessProgramDay.objects.filter(
            program=enrollment.program,
            day_number=program_day_number,
        )
        .prefetch_related("exercise_targets")
        .first()
    )
    adherence = _daily_adherence(enrollment, today)
    if program_day is None:
        return {
            "scheduled_for": scheduled_for,
            "program_day": program_day_number,
            "title": None,
            "workout_notes": "",
            "meal_guidance": "",
            "recovery_notes": "",
            "exercise_targets": [],
            "source": "no_trainer_plan",
            "adherence": adherence,
        }
    return {
        "scheduled_for": scheduled_for,
        "program_day": program_day_number,
        "title": program_day.title,
        "workout_notes": program_day.workout_notes,
        "meal_guidance": program_day.meal_guidance,
        "recovery_notes": program_day.recovery_notes,
        "exercise_targets": [
            {
                "name": target.name,
                "target_sets": target.target_sets,
                "target_reps": target.target_reps,
                "target_duration_minutes": target.target_duration_minutes,
            }
            for target in program_day.exercise_targets.all()
        ],
        "source": "trainer_plan",
        "adherence": adherence,
    }


def _daily_adherence(enrollment, date):
    check_in = (
        DailyCheckIn.objects.filter(enrollment=enrollment, logged_on=date)
        .prefetch_related("exercise_logs", "meal_logs")
        .first()
    )
    if check_in is None:
        return {
            "check_in_recorded": False,
            "exercise_entries": 0,
            "meals_logged": 0,
            "meals_taken": 0,
            "meals_skipped": 0,
            "note": "No check-in was recorded today. Follow the next coach-set plan at your own pace.",
        }

    exercises = list(check_in.exercise_logs.all())
    meals = list(check_in.meal_logs.all())
    taken = sum(meal.status == MealLog.Status.TAKEN for meal in meals)
    skipped = sum(meal.status == MealLog.Status.SKIPPED for meal in meals)
    if skipped:
        note = (
            f"You marked {skipped} meal(s) as not taken today. "
            "The meal guidance below stays as written by your trainer."
        )
    elif exercises:
        note = (
            f"You recorded {len(exercises)} exercise item(s) today. "
            "Tomorrow's targets remain based on your trainer's plan."
        )
    else:
        note = "Your coach-set plan is unchanged; log activity if you completed it."
    return {
        "check_in_recorded": True,
        "exercise_entries": len(exercises),
        "meals_logged": len(meals),
        "meals_taken": taken,
        "meals_skipped": skipped,
        "note": note,
    }


@transaction.atomic
def invite_fitness_buddy(*, requester, recipient_email):
    User = get_user_model()
    recipient = User.objects.filter(email__iexact=recipient_email).first()
    if recipient is None or not recipient.is_active:
        raise ValidationError("No active account was found for that email.")
    if recipient.pk == requester.pk:
        raise ValidationError("You cannot invite your own account.")

    user_one, user_two = sorted((requester, recipient), key=lambda user: user.pk)
    connection, created = FitnessBuddyConnection.objects.get_or_create(
        user_one=user_one,
        user_two=user_two,
        defaults={
            "requested_by": requester,
            "status": FitnessBuddyConnection.Status.PENDING,
        },
    )
    if created:
        return connection
    if connection.status != FitnessBuddyConnection.Status.DECLINED:
        raise ValidationError("A buddy invitation or connection already exists.")

    connection.requested_by = requester
    connection.status = FitnessBuddyConnection.Status.PENDING
    connection.user_one_shares_summary = False
    connection.user_two_shares_summary = False
    connection.accepted_at = None
    connection.save(
        update_fields=(
            "requested_by",
            "status",
            "user_one_shares_summary",
            "user_two_shares_summary",
            "accepted_at",
        )
    )
    return connection


@transaction.atomic
def accept_fitness_buddy_invitation(*, connection, user):
    connection = FitnessBuddyConnection.objects.select_for_update().get(
        pk=connection.pk
    )
    if user.pk not in (connection.user_one_id, connection.user_two_id):
        raise ValidationError("This invitation is not addressed to you.")
    if connection.requested_by_id == user.pk:
        raise ValidationError("Only the invited user can accept this invitation.")
    if connection.status != FitnessBuddyConnection.Status.PENDING:
        raise ValidationError("This invitation is no longer pending.")
    connection.status = FitnessBuddyConnection.Status.ACCEPTED
    connection.accepted_at = timezone.now()
    connection.save(update_fields=("status", "accepted_at"))
    return connection


@transaction.atomic
def set_buddy_summary_sharing(*, connection, user, enabled):
    connection = FitnessBuddyConnection.objects.select_for_update().get(
        pk=connection.pk
    )
    if user.pk not in (connection.user_one_id, connection.user_two_id):
        raise ValidationError("This connection does not belong to you.")
    if connection.status != FitnessBuddyConnection.Status.ACCEPTED:
        raise ValidationError("Accept the buddy invitation before sharing a summary.")
    field = (
        "user_one_shares_summary"
        if user.pk == connection.user_one_id
        else "user_two_shares_summary"
    )
    setattr(connection, field, enabled)
    connection.save(update_fields=(field,))
    return connection


def get_buddy_progress_summary(*, connection, viewer):
    if (
        connection.status != FitnessBuddyConnection.Status.ACCEPTED
        or viewer.pk not in (connection.user_one_id, connection.user_two_id)
    ):
        raise ValidationError("An accepted buddy connection is required.")

    if viewer.pk == connection.user_one_id:
        buddy_id = connection.user_two_id
        sharing_enabled = connection.user_two_shares_summary
    else:
        buddy_id = connection.user_one_id
        sharing_enabled = connection.user_one_shares_summary
    if not sharing_enabled:
        raise ValidationError("Your buddy has not shared a progress summary.")

    today = timezone.localdate()
    week_start = today - timedelta(days=6)
    enrollments = FitnessEnrollment.objects.filter(
        member_id=buddy_id,
        status=FitnessEnrollment.Status.ACTIVE,
        end_date__gte=today,
    ).select_related("program")
    programs = []
    for enrollment in enrollments:
        programs.append(
            {
                "program_title": enrollment.program.title,
                "goal": enrollment.program.goal,
                "check_ins_last_7_days": DailyCheckIn.objects.filter(
                    enrollment=enrollment,
                    logged_on__gte=week_start,
                    logged_on__lte=today,
                ).count(),
            }
        )
    buddy = get_user_model().objects.get(pk=buddy_id)
    return {
        "display_name": buddy.get_full_name() or "Your gym buddy",
        "programs": programs,
        "shared_fields": ("program goals", "check-ins in the last 7 days"),
    }


@transaction.atomic
def mark_buddy_declined(*, connection, user):
    connection = FitnessBuddyConnection.objects.select_for_update().get(
        pk=connection.pk
    )
    if user.pk not in (connection.user_one_id, connection.user_two_id):
        raise ValidationError("This invitation is not addressed to you.")
    if connection.requested_by_id == user.pk:
        raise ValidationError("The invitation sender cannot decline their own request.")
    if connection.status != FitnessBuddyConnection.Status.PENDING:
        raise ValidationError("This invitation is no longer pending.")
    connection.status = FitnessBuddyConnection.Status.DECLINED
    connection.save(update_fields=("status",))
    return connection

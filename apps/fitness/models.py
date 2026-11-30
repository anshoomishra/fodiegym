from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q


class FitnessProgram(models.Model):
    class Goal(models.TextChoices):
        MUSCLE_BUILDING = "muscle_building", "Muscle building"
        WEIGHT_LOSS = "weight_loss", "Weight loss"
        WEIGHT_GAIN = "weight_gain", "Weight gain"
        WEIGHT_MAINTENANCE = "weight_maintenance", "Weight maintenance"
        GENERAL_FITNESS = "general_fitness", "General fitness"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    gym = models.ForeignKey(
        "gyms.Gym",
        on_delete=models.PROTECT,
        related_name="fitness_programs",
    )
    trainer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="fitness_programs",
    )
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    goal = models.CharField(max_length=24, choices=Goal.choices)
    duration_days = models.PositiveSmallIntegerField(
        default=28,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
    )
    max_participants = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    subscription_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("title",)
        indexes = [
            models.Index(
                fields=("status", "goal"),
                name="fit_prog_status_goal_idx",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.gym.name})"


class FitnessProgramDay(models.Model):
    program = models.ForeignKey(
        FitnessProgram,
        on_delete=models.CASCADE,
        related_name="weekly_schedule",
    )
    day_number = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(7)],
    )
    title = models.CharField(max_length=120)
    workout_notes = models.TextField(blank=True)
    meal_guidance = models.TextField(blank=True)
    recovery_notes = models.TextField(blank=True)

    class Meta:
        ordering = ("day_number",)
        constraints = [
            models.UniqueConstraint(
                fields=("program", "day_number"),
                name="fitness_program_unique_weekday",
            ),
        ]

    def __str__(self):
        return f"{self.program.title} - day {self.day_number}: {self.title}"


class ExerciseTarget(models.Model):
    program_day = models.ForeignKey(
        FitnessProgramDay,
        on_delete=models.CASCADE,
        related_name="exercise_targets",
    )
    name = models.CharField(max_length=100)
    target_sets = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    target_reps = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    target_duration_minutes = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    ordering = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("ordering", "id")
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(target_reps__isnull=False)
                    | Q(target_duration_minutes__isnull=False)
                ),
                name="fit_target_has_dose",
            ),
        ]

    def __str__(self):
        return self.name


class FitnessEnrollment(models.Model):
    class Status(models.TextChoices):
        PENDING_PAYMENT = "pending_payment", "Pending payment"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class PaymentStatus(models.TextChoices):
        NOT_REQUIRED = "not_required", "Not required"
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"

    program = models.ForeignKey(
        FitnessProgram,
        on_delete=models.PROTECT,
        related_name="enrollments",
    )
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="fitness_enrollments",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_PAYMENT,
        db_index=True,
    )
    payment_status = models.CharField(
        max_length=16,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
    )
    price_at_enrollment = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("program", "member"),
                condition=Q(
                    status__in=("pending_payment", "active"),
                ),
                name="fitness_one_open_enrollment",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="active")
                    | (
                        Q(payment_status__in=("not_required", "paid"))
                        & Q(start_date__isnull=False)
                        & Q(end_date__isnull=False)
                    )
                ),
                name="fit_active_enroll_dates",
            ),
        ]
        indexes = [
            models.Index(
                fields=("member", "status"),
                name="fit_enroll_member_status_idx",
            ),
        ]

    def __str__(self):
        return f"{self.member} - {self.program.title} ({self.status})"


class DailyCheckIn(models.Model):
    enrollment = models.ForeignKey(
        FitnessEnrollment,
        on_delete=models.CASCADE,
        related_name="check_ins",
    )
    logged_on = models.DateField()
    energy_level = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-logged_on",)
        constraints = [
            models.UniqueConstraint(
                fields=("enrollment", "logged_on"),
                name="fitness_unique_daily_checkin",
            ),
        ]

    def __str__(self):
        return f"{self.enrollment.member} - {self.logged_on}"


class ExerciseLog(models.Model):
    check_in = models.ForeignKey(
        DailyCheckIn,
        on_delete=models.CASCADE,
        related_name="exercise_logs",
    )
    exercise_name = models.CharField(max_length=100)
    sets = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    reps_per_set = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    duration_minutes = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    weight_kg = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )

    class Meta:
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(reps_per_set__isnull=False)
                    | Q(duration_minutes__isnull=False)
                ),
                name="fit_log_has_dose",
            ),
        ]

    def __str__(self):
        return f"{self.exercise_name} - {self.check_in.logged_on}"


class MealLog(models.Model):
    class MealType(models.TextChoices):
        BREAKFAST = "breakfast", "Breakfast"
        LUNCH = "lunch", "Lunch"
        DINNER = "dinner", "Dinner"
        SNACK = "snack", "Snack"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        TAKEN = "taken", "Taken"
        SKIPPED = "skipped", "Skipped"

    check_in = models.ForeignKey(
        DailyCheckIn,
        on_delete=models.CASCADE,
        related_name="meal_logs",
    )
    menu_item = models.ForeignKey(
        "nutrition.MenuItem",
        on_delete=models.SET_NULL,
        related_name="fitness_meal_logs",
        null=True,
        blank=True,
    )
    meal_name = models.CharField(max_length=160, blank=True)
    meal_type = models.CharField(
        max_length=12,
        choices=MealType.choices,
        default=MealType.OTHER,
    )
    status = models.CharField(
        max_length=8,
        choices=Status.choices,
        default=Status.TAKEN,
    )
    notes = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=Q(menu_item__isnull=False) | ~Q(meal_name=""),
                name="fitness_meal_log_has_name",
            ),
        ]

    def __str__(self):
        return self.meal_name or str(self.menu_item)


class ProgressMeasurement(models.Model):
    enrollment = models.ForeignKey(
        FitnessEnrollment,
        on_delete=models.CASCADE,
        related_name="measurements",
    )
    recorded_on = models.DateField()
    weight_kg = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    waist_cm = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    hip_cm = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    chest_cm = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    notes = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-recorded_on",)
        constraints = [
            models.UniqueConstraint(
                fields=("enrollment", "recorded_on"),
                name="fitness_unique_measurement_day",
            ),
            models.CheckConstraint(
                condition=(
                    Q(weight_kg__isnull=False)
                    | Q(waist_cm__isnull=False)
                    | Q(hip_cm__isnull=False)
                    | Q(chest_cm__isnull=False)
                ),
                name="fitness_measurement_has_value",
            ),
        ]

    def __str__(self):
        return f"{self.enrollment.member} - measurement {self.recorded_on}"


class FitnessBuddyConnection(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"

    user_one = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="fitness_buddy_connections_as_one",
    )
    user_two = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="fitness_buddy_connections_as_two",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="fitness_buddy_requests",
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    user_one_shares_summary = models.BooleanField(default=False)
    user_two_shares_summary = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("user_one", "user_two"),
                name="fitness_unique_buddy_pair",
            ),
            models.CheckConstraint(
                condition=Q(user_one__lt=F("user_two")),
                name="fitness_buddy_users_ordered",
            ),
            models.CheckConstraint(
                condition=Q(requested_by=F("user_one"))
                | Q(requested_by=F("user_two")),
                name="fit_buddy_request_member",
            ),
        ]

    def __str__(self):
        return f"{self.user_one} and {self.user_two} ({self.status})"

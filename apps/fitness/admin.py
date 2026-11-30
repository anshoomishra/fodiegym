from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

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
from .services import record_enrollment_payment


class FitnessProgramDayInline(admin.TabularInline):
    model = FitnessProgramDay
    extra = 0
    show_change_link = True


class ExerciseLogInline(admin.TabularInline):
    model = ExerciseLog
    extra = 0


class MealLogInline(admin.TabularInline):
    model = MealLog
    extra = 0
    autocomplete_fields = ("menu_item",)


@admin.register(FitnessProgram)
class FitnessProgramAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "gym",
        "trainer",
        "goal",
        "duration_days",
        "subscription_price",
        "status",
        "created_at",
    )
    list_filter = ("status", "goal", "gym__city", "gym")
    search_fields = ("title", "gym__name", "trainer__email", "description")
    list_select_related = ("gym", "trainer")
    raw_id_fields = ("gym", "trainer")
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "created_at"
    list_per_page = 50
    inlines = (FitnessProgramDayInline,)


@admin.register(FitnessProgramDay)
class FitnessProgramDayAdmin(admin.ModelAdmin):
    list_display = ("program", "day_number", "title")
    list_filter = ("day_number", "program__goal", "program__gym__city")
    search_fields = ("program__title", "program__gym__name", "title")
    list_select_related = ("program", "program__gym")
    raw_id_fields = ("program",)
    list_per_page = 50


@admin.register(ExerciseTarget)
class ExerciseTargetAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "program_day",
        "target_sets",
        "target_reps",
        "target_duration_minutes",
        "ordering",
    )
    list_filter = ("program_day__program__goal", "program_day__program__gym__city")
    search_fields = ("name", "program_day__program__title")
    list_select_related = ("program_day", "program_day__program")
    raw_id_fields = ("program_day",)
    list_per_page = 50


@admin.register(FitnessEnrollment)
class FitnessEnrollmentAdmin(admin.ModelAdmin):
    list_display = (
        "member",
        "program",
        "status",
        "payment_status",
        "price_at_enrollment",
        "start_date",
        "end_date",
        "created_at",
    )
    list_filter = (
        "status",
        "payment_status",
        "program__goal",
        "program__gym__city",
    )
    search_fields = (
        "member__email",
        "program__title",
        "program__gym__name",
    )
    list_select_related = ("member", "program", "program__gym")
    raw_id_fields = ("member", "program")
    readonly_fields = (
        "status",
        "payment_status",
        "price_at_enrollment",
        "start_date",
        "end_date",
        "created_at",
        "updated_at",
    )
    date_hierarchy = "created_at"
    list_per_page = 50
    actions = ("record_payment_for_selected", "cancel_selected_enrollments")

    @admin.action(description="Record payment and activate selected enrollments")
    def record_payment_for_selected(self, request, queryset):
        activated = 0
        failures = []
        for enrollment in queryset.select_related("program__gym"):
            try:
                record_enrollment_payment(
                    enrollment=enrollment,
                    recorded_by=request.user,
                )
            except ValidationError as exc:
                failures.append(f"{enrollment}: {', '.join(exc.messages)}")
            else:
                activated += 1
        if activated:
            self.message_user(
                request,
                f"Activated {activated} enrollment(s) after payment was recorded.",
                level=messages.SUCCESS,
            )
        for failure in failures:
            self.message_user(request, failure, level=messages.ERROR)

    @admin.action(description="Cancel selected pending or active enrollments")
    @transaction.atomic
    def cancel_selected_enrollments(self, request, queryset):
        updated = queryset.filter(
            status__in=(
                FitnessEnrollment.Status.PENDING_PAYMENT,
                FitnessEnrollment.Status.ACTIVE,
            )
        ).update(
            status=FitnessEnrollment.Status.CANCELLED,
            updated_at=timezone.now(),
        )
        self.message_user(
            request,
            f"Cancelled {updated} enrollment(s); payment records were not changed.",
            level=messages.SUCCESS,
        )


@admin.register(DailyCheckIn)
class DailyCheckInAdmin(admin.ModelAdmin):
    list_display = ("enrollment", "logged_on", "energy_level", "created_at")
    list_filter = (
        "logged_on",
        "enrollment__program__goal",
        "enrollment__program__gym__city",
    )
    search_fields = (
        "enrollment__member__email",
        "enrollment__program__title",
        "notes",
    )
    list_select_related = ("enrollment", "enrollment__member", "enrollment__program")
    raw_id_fields = ("enrollment",)
    readonly_fields = ("created_at",)
    date_hierarchy = "logged_on"
    list_per_page = 50
    inlines = (ExerciseLogInline, MealLogInline)


@admin.register(ExerciseLog)
class ExerciseLogAdmin(admin.ModelAdmin):
    list_display = (
        "exercise_name",
        "check_in",
        "sets",
        "reps_per_set",
        "duration_minutes",
        "weight_kg",
    )
    list_filter = ("check_in__logged_on", "check_in__enrollment__program__goal")
    search_fields = (
        "exercise_name",
        "check_in__enrollment__member__email",
        "check_in__enrollment__program__title",
    )
    list_select_related = ("check_in", "check_in__enrollment", "check_in__enrollment__member")
    raw_id_fields = ("check_in",)
    list_per_page = 50


@admin.register(MealLog)
class MealLogAdmin(admin.ModelAdmin):
    list_display = ("meal_name", "meal_type", "status", "check_in", "menu_item")
    list_filter = (
        "meal_type",
        "status",
        "check_in__logged_on",
        "check_in__enrollment__program__goal",
    )
    search_fields = (
        "meal_name",
        "menu_item__name",
        "check_in__enrollment__member__email",
    )
    list_select_related = ("menu_item", "check_in", "check_in__enrollment")
    raw_id_fields = ("check_in", "menu_item")
    list_per_page = 50


@admin.register(ProgressMeasurement)
class ProgressMeasurementAdmin(admin.ModelAdmin):
    list_display = (
        "enrollment",
        "recorded_on",
        "weight_kg",
        "waist_cm",
        "hip_cm",
        "chest_cm",
    )
    list_filter = ("recorded_on", "enrollment__program__goal")
    search_fields = (
        "enrollment__member__email",
        "enrollment__program__title",
    )
    list_select_related = ("enrollment", "enrollment__member")
    raw_id_fields = ("enrollment",)
    readonly_fields = ("created_at",)
    date_hierarchy = "recorded_on"
    list_per_page = 50


@admin.register(FitnessBuddyConnection)
class FitnessBuddyConnectionAdmin(admin.ModelAdmin):
    list_display = (
        "user_one",
        "user_two",
        "status",
        "requested_by",
        "user_one_shares_summary",
        "user_two_shares_summary",
        "created_at",
    )
    list_filter = ("status", "user_one_shares_summary", "user_two_shares_summary")
    search_fields = ("user_one__email", "user_two__email", "requested_by__email")
    list_select_related = ("user_one", "user_two", "requested_by")
    raw_id_fields = ("user_one", "user_two", "requested_by")
    readonly_fields = ("created_at", "accepted_at")
    date_hierarchy = "created_at"
    list_per_page = 50

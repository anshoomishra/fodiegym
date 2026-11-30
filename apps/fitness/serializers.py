from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers

from apps.gyms.models import Gym
from apps.nutrition.models import MenuItem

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


def _run_service(service, **kwargs):
    try:
        return service(**kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise serializers.ValidationError(detail) from exc


class ExerciseTargetSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExerciseTarget
        fields = (
            "id",
            "name",
            "target_sets",
            "target_reps",
            "target_duration_minutes",
            "ordering",
        )
        read_only_fields = fields


class FitnessProgramDaySerializer(serializers.ModelSerializer):
    exercise_targets = ExerciseTargetSerializer(many=True, read_only=True)

    class Meta:
        model = FitnessProgramDay
        fields = (
            "day_number",
            "title",
            "workout_notes",
            "meal_guidance",
            "recovery_notes",
            "exercise_targets",
        )
        read_only_fields = fields


class ExerciseTargetInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    target_sets = serializers.IntegerField(min_value=1, max_value=99, default=1)
    target_reps = serializers.IntegerField(
        min_value=1,
        max_value=999,
        required=False,
        allow_null=True,
    )
    target_duration_minutes = serializers.IntegerField(
        min_value=1,
        max_value=1440,
        required=False,
        allow_null=True,
    )
    ordering = serializers.IntegerField(min_value=0, max_value=999, default=0)

    def validate(self, attrs):
        if (
            attrs.get("target_reps") is None
            and attrs.get("target_duration_minutes") is None
        ):
            raise serializers.ValidationError(
                "Enter a rep target, a duration target, or both."
            )
        return attrs


class FitnessProgramDayInputSerializer(serializers.Serializer):
    day_number = serializers.IntegerField(min_value=1, max_value=7)
    title = serializers.CharField(max_length=120)
    workout_notes = serializers.CharField(required=False, allow_blank=True, default="")
    meal_guidance = serializers.CharField(required=False, allow_blank=True, default="")
    recovery_notes = serializers.CharField(required=False, allow_blank=True, default="")
    exercise_targets = ExerciseTargetInputSerializer(
        many=True,
        required=False,
        default=list,
    )


class FitnessProgramSerializer(serializers.ModelSerializer):
    gym_name = serializers.CharField(source="gym.name", read_only=True)
    city = serializers.CharField(source="gym.city", read_only=True)
    trainer_name = serializers.SerializerMethodField()
    weekly_schedule = FitnessProgramDaySerializer(many=True, read_only=True)
    enrolled_count = serializers.SerializerMethodField()

    class Meta:
        model = FitnessProgram
        fields = (
            "id",
            "gym",
            "gym_name",
            "city",
            "trainer_name",
            "title",
            "description",
            "goal",
            "duration_days",
            "max_participants",
            "subscription_price",
            "currency",
            "status",
            "enrolled_count",
            "weekly_schedule",
        )
        read_only_fields = fields

    def get_trainer_name(self, obj):
        return obj.trainer.get_full_name() or "Gym trainer"

    def get_enrolled_count(self, obj):
        enrolled_count = getattr(obj, "enrolled_count", None)
        if enrolled_count is not None:
            return enrolled_count
        return obj.enrollments.filter(
            status__in=(
                FitnessEnrollment.Status.PENDING_PAYMENT,
                FitnessEnrollment.Status.ACTIVE,
            )
        ).count()


class FitnessProgramCreateSerializer(serializers.Serializer):
    gym = serializers.PrimaryKeyRelatedField(
        queryset=Gym.objects.filter(status=Gym.Status.ACTIVE),
    )
    title = serializers.CharField(max_length=160)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    goal = serializers.ChoiceField(choices=FitnessProgram.Goal.choices)
    duration_days = serializers.IntegerField(min_value=1, max_value=365, default=28)
    max_participants = serializers.IntegerField(
        min_value=1,
        max_value=9999,
        required=False,
        allow_null=True,
    )
    subscription_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0"),
        default=0,
    )
    currency = serializers.CharField(max_length=3, default="INR")
    weekly_schedule = FitnessProgramDayInputSerializer(
        many=True,
        required=False,
        default=list,
    )

    def validate_weekly_schedule(self, values):
        day_numbers = [day["day_number"] for day in values]
        if len(day_numbers) != len(set(day_numbers)):
            raise serializers.ValidationError(
                "Each weekly schedule day can only be defined once."
            )
        return values

    def create(self, validated_data):
        return _run_service(
            create_fitness_program,
            trainer=self.context["request"].user,
            data=validated_data,
        )


class FitnessProgramSummarySerializer(serializers.ModelSerializer):
    gym_name = serializers.CharField(source="gym.name", read_only=True)

    class Meta:
        model = FitnessProgram
        fields = (
            "id",
            "title",
            "goal",
            "duration_days",
            "subscription_price",
            "currency",
            "gym_name",
        )
        read_only_fields = fields


class FitnessEnrollmentSerializer(serializers.ModelSerializer):
    program = FitnessProgramSummarySerializer(read_only=True)
    status = serializers.SerializerMethodField()

    class Meta:
        model = FitnessEnrollment
        fields = (
            "id",
            "program",
            "status",
            "payment_status",
            "price_at_enrollment",
            "start_date",
            "end_date",
            "created_at",
        )
        read_only_fields = fields

    def get_status(self, obj):
        if (
            obj.status == FitnessEnrollment.Status.ACTIVE
            and obj.end_date is not None
            and obj.end_date < timezone.localdate()
        ):
            return FitnessEnrollment.Status.COMPLETED
        return obj.status


class TrainerEnrollmentSerializer(FitnessEnrollmentSerializer):
    member_id = serializers.IntegerField(read_only=True)
    member_email = serializers.EmailField(source="member.email", read_only=True)

    class Meta(FitnessEnrollmentSerializer.Meta):
        fields = FitnessEnrollmentSerializer.Meta.fields + (
            "member_id",
            "member_email",
        )


class ExerciseLogInputSerializer(serializers.Serializer):
    exercise_name = serializers.CharField(max_length=100)
    sets = serializers.IntegerField(min_value=1, max_value=99, default=1)
    reps_per_set = serializers.IntegerField(
        min_value=1,
        max_value=999,
        required=False,
        allow_null=True,
    )
    duration_minutes = serializers.IntegerField(
        min_value=1,
        max_value=1440,
        required=False,
        allow_null=True,
    )
    weight_kg = serializers.DecimalField(
        max_digits=6,
        decimal_places=2,
        min_value=Decimal("0"),
        required=False,
        allow_null=True,
    )

    def validate(self, attrs):
        if (
            attrs.get("reps_per_set") is None
            and attrs.get("duration_minutes") is None
        ):
            raise serializers.ValidationError(
                "Enter reps per set or duration for this exercise."
            )
        return attrs


class MealLogInputSerializer(serializers.Serializer):
    menu_item = serializers.PrimaryKeyRelatedField(
        queryset=MenuItem.objects.all(),
        required=False,
        allow_null=True,
    )
    meal_name = serializers.CharField(
        max_length=160,
        required=False,
        allow_blank=True,
        default="",
    )
    meal_type = serializers.ChoiceField(
        choices=MealLog.MealType.choices,
        default=MealLog.MealType.OTHER,
    )
    status = serializers.ChoiceField(
        choices=MealLog.Status.choices,
        default=MealLog.Status.TAKEN,
    )
    notes = serializers.CharField(max_length=240, required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs.get("menu_item") is None and not attrs.get("meal_name", "").strip():
            raise serializers.ValidationError(
                "Choose a menu item or enter a meal name."
            )
        return attrs


class DailyCheckInCreateSerializer(serializers.Serializer):
    logged_on = serializers.DateField(required=False)
    energy_level = serializers.IntegerField(
        min_value=1,
        max_value=5,
        required=False,
        allow_null=True,
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    exercise_logs = ExerciseLogInputSerializer(
        many=True,
        required=False,
        default=list,
    )
    meal_logs = MealLogInputSerializer(many=True, required=False, default=list)


class ExerciseLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExerciseLog
        fields = (
            "exercise_name",
            "sets",
            "reps_per_set",
            "duration_minutes",
            "weight_kg",
        )
        read_only_fields = fields


class MealLogSerializer(serializers.ModelSerializer):
    menu_item_id = serializers.IntegerField(
        source="menu_item.id",
        read_only=True,
        allow_null=True,
    )
    menu_item_name = serializers.CharField(
        source="menu_item.name",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = MealLog
        fields = (
            "meal_name",
            "menu_item_id",
            "menu_item_name",
            "meal_type",
            "status",
            "notes",
        )
        read_only_fields = fields


class DailyCheckInSerializer(serializers.ModelSerializer):
    exercise_logs = ExerciseLogSerializer(many=True, read_only=True)
    meal_logs = MealLogSerializer(many=True, read_only=True)

    class Meta:
        model = DailyCheckIn
        fields = (
            "id",
            "logged_on",
            "energy_level",
            "notes",
            "exercise_logs",
            "meal_logs",
        )
        read_only_fields = fields


class ProgressMeasurementSerializer(serializers.ModelSerializer):
    recorded_on = serializers.DateField(default=timezone.localdate)

    class Meta:
        model = ProgressMeasurement
        fields = (
            "id",
            "recorded_on",
            "weight_kg",
            "waist_cm",
            "hip_cm",
            "chest_cm",
            "notes",
        )
        read_only_fields = ("id",)

    def validate(self, attrs):
        if self.instance is None and not any(
            attrs.get(field) is not None
            for field in ("weight_kg", "waist_cm", "hip_cm", "chest_cm")
        ):
            raise serializers.ValidationError(
                "Enter at least one body measurement."
            )
        return attrs


class BuddyInvitationCreateSerializer(serializers.Serializer):
    recipient_email = serializers.EmailField()


class BuddyConnectionSerializer(serializers.ModelSerializer):
    peer_id = serializers.SerializerMethodField()
    peer_email = serializers.SerializerMethodField()
    incoming = serializers.SerializerMethodField()
    share_progress = serializers.SerializerMethodField()
    buddy_shares_progress = serializers.SerializerMethodField()

    class Meta:
        model = FitnessBuddyConnection
        fields = (
            "id",
            "peer_id",
            "peer_email",
            "status",
            "incoming",
            "share_progress",
            "buddy_shares_progress",
            "created_at",
            "accepted_at",
        )
        read_only_fields = fields

    def _peer(self, obj):
        user = self.context["request"].user
        return obj.user_two if user.pk == obj.user_one_id else obj.user_one

    def get_peer_id(self, obj):
        return self._peer(obj).pk

    def get_peer_email(self, obj):
        return self._peer(obj).email

    def get_incoming(self, obj):
        return obj.requested_by_id != self.context["request"].user.pk

    def get_share_progress(self, obj):
        user = self.context["request"].user
        return (
            obj.user_one_shares_summary
            if user.pk == obj.user_one_id
            else obj.user_two_shares_summary
        )

    def get_buddy_shares_progress(self, obj):
        user = self.context["request"].user
        return (
            obj.user_two_shares_summary
            if user.pk == obj.user_one_id
            else obj.user_one_shares_summary
        )


class BuddySharingSerializer(serializers.Serializer):
    share_progress = serializers.BooleanField()

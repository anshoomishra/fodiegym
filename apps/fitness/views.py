from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from apps.payments.exceptions import (
    PaymentProviderErrorAPIException,
    PaymentProviderUnavailableAPIException,
)
from apps.payments.serializers import (
    FitnessPaymentOrderSerializer,
    FitnessPaymentVerificationInputSerializer,
    FitnessPaymentVerificationResultSerializer,
)
from apps.payments.services import (
    PaymentProviderError,
    PaymentProviderUnavailable,
    create_fitness_payment_order,
    verify_fitness_payment,
)

from .models import (
    DailyCheckIn,
    FitnessEnrollment,
    ProgressMeasurement,
)
from .permissions import FitnessProgramPermission
from .selectors import (
    list_buddy_connections,
    list_member_enrollments,
    list_published_programs,
    list_trainer_enrollments,
)
from .serializers import (
    BuddyConnectionSerializer,
    BuddyInvitationCreateSerializer,
    BuddySharingSerializer,
    DailyCheckInCreateSerializer,
    DailyCheckInSerializer,
    FitnessEnrollmentSerializer,
    FitnessProgramCreateSerializer,
    FitnessProgramSerializer,
    ProgressMeasurementSerializer,
    TrainerEnrollmentSerializer,
)
from .services import (
    accept_fitness_buddy_invitation,
    enroll_member,
    generate_next_day_schedule,
    get_buddy_progress_summary,
    invite_fitness_buddy,
    mark_buddy_declined,
    record_enrollment_payment,
    record_progress_measurement,
    set_buddy_summary_sharing,
    submit_daily_checkin,
)


def _run_service(service, **kwargs):
    try:
        return service(**kwargs)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise ValidationError(detail) from exc
    except PaymentProviderUnavailable as exc:
        raise PaymentProviderUnavailableAPIException(str(exc)) from exc
    except PaymentProviderError as exc:
        raise PaymentProviderErrorAPIException(str(exc)) from exc


class FitnessProgramViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    permission_classes = (FitnessProgramPermission,)

    def get_queryset(self):
        return list_published_programs().annotate(
            enrolled_count=Count(
                "enrollments",
                filter=Q(
                    enrollments__status__in=(
                        FitnessEnrollment.Status.PENDING_PAYMENT,
                        FitnessEnrollment.Status.ACTIVE,
                    )
                ),
            )
        )

    def get_serializer_class(self):
        if self.action == "create":
            return FitnessProgramCreateSerializer
        return FitnessProgramSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        program = serializer.save()
        response_serializer = FitnessProgramSerializer(
            program,
            context=self.get_serializer_context(),
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=("post",))
    def enroll(self, request, pk=None):
        program = self.get_object()
        enrollment = _run_service(
            enroll_member,
            program=program,
            member=request.user,
        )
        return Response(
            FitnessEnrollmentSerializer(
                enrollment,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_201_CREATED,
        )


class FitnessEnrollmentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    permission_classes = (IsAuthenticated,)
    serializer_class = FitnessEnrollmentSerializer

    def get_queryset(self):
        return list_member_enrollments(member=self.request.user)

    @action(detail=True, methods=("post",), url_path="create-payment")
    def create_payment(self, request, pk=None):
        enrollment = self.get_object()
        attempt = _run_service(
            create_fitness_payment_order,
            enrollment=enrollment,
        )
        return Response(
            FitnessPaymentOrderSerializer(
                {
                    "key_id": settings.RAZORPAY_KEY_ID,
                    "order_id": attempt.razorpay_order_id,
                    "amount": attempt.amount_paise,
                    "currency": attempt.currency,
                    "description": attempt.enrollment.program.title,
                }
            ).data
        )

    @action(detail=True, methods=("post",), url_path="verify-payment")
    def verify_payment(self, request, pk=None):
        enrollment = self.get_object()
        input_serializer = FitnessPaymentVerificationInputSerializer(
            data=request.data,
        )
        input_serializer.is_valid(raise_exception=True)
        attempt = _run_service(
            verify_fitness_payment,
            enrollment=enrollment,
            member=request.user,
            order_id=input_serializer.validated_data["razorpay_order_id"],
            payment_id=input_serializer.validated_data["razorpay_payment_id"],
            signature=input_serializer.validated_data["razorpay_signature"],
        )
        enrollment = FitnessEnrollment.objects.select_related(
            "program",
            "program__gym",
        ).get(pk=enrollment.pk)
        return Response(
            FitnessPaymentVerificationResultSerializer(
                {
                    "payment_status": attempt.status,
                    "enrollment": enrollment,
                }
            ).data
        )

    @action(detail=True, methods=("get", "post"), url_path="check-ins")
    def check_ins(self, request, pk=None):
        enrollment = self.get_object()
        if request.method == "GET":
            check_ins = (
                DailyCheckIn.objects.filter(enrollment=enrollment)
                .prefetch_related("exercise_logs", "meal_logs__menu_item")
                .order_by("-logged_on")
            )
            page = self.paginate_queryset(check_ins)
            if page is not None:
                data = DailyCheckInSerializer(
                    page,
                    many=True,
                    context=self.get_serializer_context(),
                ).data
                return self.get_paginated_response(data)
            return Response(
                DailyCheckInSerializer(
                    check_ins,
                    many=True,
                    context=self.get_serializer_context(),
                ).data
            )

        input_serializer = DailyCheckInCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        check_in = _run_service(
            submit_daily_checkin,
            enrollment=enrollment,
            member=request.user,
            data=input_serializer.validated_data,
        )
        check_in = (
            DailyCheckIn.objects.filter(pk=check_in.pk)
            .prefetch_related("exercise_logs", "meal_logs__menu_item")
            .get()
        )
        return Response(
            DailyCheckInSerializer(
                check_in,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=("get", "post"))
    def measurements(self, request, pk=None):
        enrollment = self.get_object()
        if request.method == "GET":
            measurements = ProgressMeasurement.objects.filter(
                enrollment=enrollment
            ).order_by("-recorded_on")
            page = self.paginate_queryset(measurements)
            if page is not None:
                data = ProgressMeasurementSerializer(page, many=True).data
                return self.get_paginated_response(data)
            return Response(
                ProgressMeasurementSerializer(measurements, many=True).data
            )

        input_serializer = ProgressMeasurementSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        measurement = _run_service(
            record_progress_measurement,
            enrollment=enrollment,
            member=request.user,
            data=input_serializer.validated_data,
        )
        return Response(
            ProgressMeasurementSerializer(measurement).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=("get",))
    def schedule(self, request, pk=None):
        schedule = _run_service(
            generate_next_day_schedule,
            enrollment=self.get_object(),
        )
        return Response(schedule)


class FitnessTrainerEnrollmentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    permission_classes = (IsAuthenticated,)
    serializer_class = TrainerEnrollmentSerializer

    def get_queryset(self):
        return list_trainer_enrollments(trainer=self.request.user)

    @action(detail=True, methods=("post",), url_path="confirm-payment")
    def confirm_payment(self, request, pk=None):
        enrollment = _run_service(
            record_enrollment_payment,
            enrollment=self.get_object(),
            recorded_by=request.user,
        )
        return Response(
            TrainerEnrollmentSerializer(
                enrollment,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=True, methods=("get",), url_path="check-ins")
    def check_ins(self, request, pk=None):
        enrollment = self.get_object()
        check_ins = (
            DailyCheckIn.objects.filter(enrollment=enrollment)
            .prefetch_related("exercise_logs", "meal_logs__menu_item")
            .order_by("-logged_on")
        )
        page = self.paginate_queryset(check_ins)
        if page is not None:
            data = DailyCheckInSerializer(
                page,
                many=True,
                context=self.get_serializer_context(),
            ).data
            return self.get_paginated_response(data)
        return Response(
            DailyCheckInSerializer(
                check_ins,
                many=True,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=True, methods=("get",), url_path="measurements")
    def measurements(self, request, pk=None):
        enrollment = self.get_object()
        measurements = ProgressMeasurement.objects.filter(
            enrollment=enrollment
        ).order_by("-recorded_on")
        page = self.paginate_queryset(measurements)
        if page is not None:
            data = ProgressMeasurementSerializer(page, many=True).data
            return self.get_paginated_response(data)
        return Response(ProgressMeasurementSerializer(measurements, many=True).data)


class FitnessBuddyViewSet(
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    mixins.ListModelMixin,
    GenericViewSet,
):
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return list_buddy_connections(user=self.request.user)

    def get_serializer_class(self):
        if self.action == "create":
            return BuddyInvitationCreateSerializer
        if self.action == "sharing":
            return BuddySharingSerializer
        return BuddyConnectionSerializer

    def create(self, request, *args, **kwargs):
        input_serializer = self.get_serializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        connection = _run_service(
            invite_fitness_buddy,
            requester=request.user,
            recipient_email=input_serializer.validated_data["recipient_email"],
        )
        return Response(
            BuddyConnectionSerializer(
                connection,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=("post",))
    def accept(self, request, pk=None):
        connection = _run_service(
            accept_fitness_buddy_invitation,
            connection=self.get_object(),
            user=request.user,
        )
        return Response(
            BuddyConnectionSerializer(
                connection,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=True, methods=("post",))
    def decline(self, request, pk=None):
        connection = _run_service(
            mark_buddy_declined,
            connection=self.get_object(),
            user=request.user,
        )
        return Response(
            BuddyConnectionSerializer(
                connection,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=True, methods=("patch",))
    def sharing(self, request, pk=None):
        input_serializer = self.get_serializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        connection = _run_service(
            set_buddy_summary_sharing,
            connection=self.get_object(),
            user=request.user,
            enabled=input_serializer.validated_data["share_progress"],
        )
        return Response(
            BuddyConnectionSerializer(
                connection,
                context=self.get_serializer_context(),
            ).data
        )

    @action(detail=True, methods=("get",), url_path="summary")
    def summary(self, request, pk=None):
        summary = _run_service(
            get_buddy_progress_summary,
            connection=self.get_object(),
            viewer=request.user,
        )
        return Response(summary)

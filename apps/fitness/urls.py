from rest_framework.routers import DefaultRouter

from .views import (
    FitnessBuddyViewSet,
    FitnessEnrollmentViewSet,
    FitnessProgramViewSet,
    FitnessTrainerEnrollmentViewSet,
)


app_name = "fitness"

router = DefaultRouter()
router.register("programs", FitnessProgramViewSet, basename="fitness-program")
router.register(
    "enrollments",
    FitnessEnrollmentViewSet,
    basename="fitness-enrollment",
)
router.register(
    "trainer/enrollments",
    FitnessTrainerEnrollmentViewSet,
    basename="fitness-trainer-enrollment",
)
router.register("buddies", FitnessBuddyViewSet, basename="fitness-buddy")

urlpatterns = router.urls

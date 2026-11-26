from rest_framework.routers import DefaultRouter

from .views import GymViewSet


app_name = "gyms"

router = DefaultRouter()
router.register("gyms", GymViewSet, basename="gym")

urlpatterns = router.urls

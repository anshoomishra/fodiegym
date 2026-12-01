from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path


def healthcheck(request):
    return HttpResponse("ok")


urlpatterns = [
    path("healthz/", healthcheck, name="healthcheck"),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.gyms.urls")),
    path("api/v1/fitness/", include("apps.fitness.urls")),
    path("api/v1/nutrition/", include("apps.nutrition.urls")),
    path("api/v1/orders/", include("apps.orders.urls")),
    path("api/v1/payments/", include("apps.payments.urls")),
    path("admin/", admin.site.urls),
]

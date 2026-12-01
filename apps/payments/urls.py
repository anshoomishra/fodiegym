from django.urls import path

from .views import RazorpayWebhookView

app_name = "payments"

urlpatterns = [
    path(
        "razorpay/webhook/",
        RazorpayWebhookView.as_view(),
        name="razorpay-webhook",
    ),
]

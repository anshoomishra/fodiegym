from django.urls import path

from .views import (
    OrderPaymentOrderView,
    OrderPaymentVerificationView,
    RazorpayWebhookView,
)

app_name = "payments"

urlpatterns = [
    path(
        "orders/<uuid:order_public_id>/create/",
        OrderPaymentOrderView.as_view(),
        name="order-payment-create",
    ),
    path(
        "orders/<uuid:order_public_id>/verify/",
        OrderPaymentVerificationView.as_view(),
        name="order-payment-verify",
    ),
    path(
        "razorpay/webhook/",
        RazorpayWebhookView.as_view(),
        name="razorpay-webhook",
    ),
]

from math import ceil

from celery import shared_task
from django.utils import timezone

from .models import Order
from .services import confirm_order, order_cancellation_deadline


@shared_task
def auto_confirm_order(public_id):
    order = Order.objects.filter(public_id=public_id).first()
    if (
        order is None
        or order.status != Order.Status.PLACED
        or order.payment_method != Order.PaymentMethod.COD
    ):
        return False

    deadline = order_cancellation_deadline(order)
    remaining = (deadline - timezone.now()).total_seconds()
    if remaining > 0:
        auto_confirm_order.apply_async(
            args=(str(public_id),),
            countdown=max(1, ceil(remaining)),
        )
        return False

    return confirm_order(public_id=public_id)

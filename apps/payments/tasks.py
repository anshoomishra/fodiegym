"""Asynchronous payment work delegated to Celery."""

from celery import shared_task


@shared_task(bind=True, max_retries=5)
def process_order_refund(self, refund_id):
    from .models import OrderRefund
    from .services import process_order_refund as process_refund

    processed = process_refund(refund_id=refund_id)
    if processed:
        return True

    refund = (
        OrderRefund.objects.select_related("payment_attempt")
        .filter(pk=refund_id)
        .first()
    )
    if refund is None:
        return False
    if (
        refund.status == OrderRefund.Status.REQUIRES_ACTION
        and refund.payment_attempt.razorpay_payment_id
        and self.request.retries < self.max_retries
    ):
        countdown = min(30 * 2**self.request.retries, 300)
        raise self.retry(countdown=countdown)
    return False

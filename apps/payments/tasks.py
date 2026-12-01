"""Asynchronous payment work delegated to Celery."""

from celery import shared_task


@shared_task
def process_order_refund(refund_id):
    from .services import process_order_refund as process_refund

    return process_refund(refund_id=refund_id)

"""Persist queued Celery tasks so they are visible before workers start them."""

from celery import states
from celery.signals import before_task_publish


def record_published_task(sender=None, headers=None, **kwargs):
    task_id = headers.get("id") if isinstance(headers, dict) else None
    if not task_id:
        return

    from django_celery_results.models import TaskResult

    TaskResult.objects.get_or_create(
        task_id=task_id,
        defaults={
            "task_name": sender,
            "status": states.PENDING,
            "content_type": "application/json",
            "content_encoding": "utf-8",
        },
    )


before_task_publish.connect(
    record_published_task,
    weak=False,
    dispatch_uid="apps.audit.record_published_task",
)

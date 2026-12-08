from celery import Celery

from app.core.config import get_settings

s = get_settings()
celery_app = Celery(
    "enterprise_rag", broker=s.celery_broker_url, backend=s.celery_result_backend, include=["app.workers.ingest_tasks"]
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_acks_late=True,  # a task is re-delivered if the worker dies mid-way
    worker_prefetch_multiplier=1,  # ingestion is slow; do not hoard tasks
    task_reject_on_worker_lost=True,
    result_expires=24 * 3600,
    task_time_limit=30 * 60,
    task_soft_time_limit=25 * 60,
)

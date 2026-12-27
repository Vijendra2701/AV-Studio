"""Optional Celery + Redis distributed worker definition for multi-node GPU/CPU production."""

from __future__ import annotations

import asyncio

from celery import Celery

from av_backend.config import get_settings

settings = get_settings()

celery_app = Celery(
    "av_studio",
    broker=settings.av_redis_url,
    backend=settings.av_redis_url,
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_track_started=True,
)


@celery_app.task(name="av_studio.process_job", bind=True, max_retries=3)
def process_job_task(self, job_id: str) -> dict:
    """Execute a ProcessingJob inside a Celery worker process."""
    from av_backend.workers.job_runner import execute_job_by_id

    try:
        asyncio.run(execute_job_by_id(job_id))
        return {"job_id": job_id, "status": "done"}
    except Exception as exc:
        raise self.retry(exc=exc, countdown=2 ** self.request.retries)

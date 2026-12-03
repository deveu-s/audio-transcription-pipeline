"""Background worker with Celery + Redis and exponential-backoff retry handling."""

import logging
import time
from celery import Celery
from sqlalchemy import delete
from app.config import get_settings
from app.database import SessionLocal
from app.models import JobStatus, TranscriptSegment, TranscriptionJob
from app.transcriber import transcribe_audio

logger = logging.getLogger(__name__)
settings = get_settings()

celery_app = Celery(
    "transcription_worker",
    broker=settings.redis_url,
    backend=settings.redis_url,
)


def _execute_job(job_id: str) -> None:
    """Mark job processing, run transcription, and persist transcript + segments."""
    with SessionLocal() as db:
        job = db.get(TranscriptionJob, job_id)
        if not job:
            raise ValueError(f"Transcription job '{job_id}' not found.")

        job.status = JobStatus.PROCESSING
        job.error_message = None
        db.commit()

        result = transcribe_audio(job.storage_path)

        # Clear any partial segments before saving to keep retries idempotent.
        db.execute(delete(TranscriptSegment).where(TranscriptSegment.job_id == job.id))
        for seg in result.segments:
            db.add(
                TranscriptSegment(
                    job_id=job.id,
                    segment_index=seg.index,
                    start_time=seg.start,
                    end_time=seg.end,
                    text=seg.text,
                )
            )

        job.transcript_text = result.text
        job.status = JobStatus.COMPLETED
        db.commit()


def _record_failure(job_id: str, error: Exception, retry_count: int, final: bool) -> None:
    """Update retry count, error message, and terminal failed state when retries exhaust."""
    with SessionLocal() as db:
        job = db.get(TranscriptionJob, job_id)
        if not job:
            return
        job.retry_count = retry_count
        job.error_message = str(error)
        if final:
            job.status = JobStatus.FAILED
        db.commit()


@celery_app.task(bind=True, max_retries=settings.max_retries, name="transcribe_audio_task")
def transcribe_audio_task(self, job_id: str) -> None:
    """Celery task that transcribes audio and retries with exponential backoff."""
    try:
        _execute_job(job_id)
    except Exception as exc:
        attempt = self.request.retries + 1
        if self.request.retries < self.max_retries:
            countdown = 5 * (2**self.request.retries)
            logger.warning("Job %s failed (attempt %s); retrying in %ss: %s", job_id, attempt, countdown, exc)
            _record_failure(job_id, exc, retry_count=attempt, final=False)
            raise self.retry(exc=exc, countdown=countdown)

        logger.exception("Job %s permanently failed after %s attempts", job_id, attempt)
        _record_failure(job_id, exc, retry_count=attempt, final=True)


def run_local_with_retry(job_id: str, base_delay_seconds: float = 0.5) -> None:
    """In-process fallback runner used when USE_CELERY=false (e.g., local dev/tests)."""
    max_retries = settings.max_retries
    for attempt in range(max_retries + 1):
        try:
            _execute_job(job_id)
            return
        except Exception as exc:
            is_final = attempt >= max_retries
            _record_failure(job_id, exc, retry_count=attempt + 1, final=is_final)
            if is_final:
                logger.exception("Local job %s failed after %s attempts", job_id, attempt + 1)
                return
            time.sleep(base_delay_seconds * (2**attempt))

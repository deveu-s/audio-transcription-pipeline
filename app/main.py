"""FastAPI REST API for uploading audio and retrieving transcription results."""

from contextlib import asynccontextmanager
from pathlib import Path
import uuid
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session
from app.auth import verify_api_key
from app.config import get_settings
from app.database import get_db, init_db
from app.models import JobStatus, TranscriptionJob
from app.schemas import SegmentItem, SegmentsResponse, TranscriptionResponse, UploadResponse
from app.storage import get_storage
from app.worker import run_local_with_retry, transcribe_audio_task

CHUNK_SIZE_BYTES = 1024 * 1024  # 1 MB


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Ensure database tables exist on application startup."""
    init_db()
    yield


app = FastAPI(
    title="Audio Transcription Pipeline",
    version="1.0.0",
    description="Async audio upload and background transcription API.",
    lifespan=lifespan,
)


async def _read_validated_audio(file: UploadFile) -> tuple[str, bytes]:
    """Validate extension and enforce the configured max upload size while streaming."""
    settings = get_settings()
    filename = Path(file.filename or "").name
    if not filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Filename is required.")

    extension = Path(filename).suffix.lower()
    if extension not in settings.allowed_extensions:
        allowed = ", ".join(settings.allowed_extensions)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format '{extension}'. Supported formats: {allowed}",
        )

    chunks: list[bytes] = []
    total_bytes = 0
    while chunk := await file.read(CHUNK_SIZE_BYTES):
        total_bytes += len(chunk)
        if total_bytes > settings.max_file_size_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds maximum allowed size of {settings.max_file_size_mb} MB.",
            )
        chunks.append(chunk)

    if total_bytes == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")

    return filename, b"".join(chunks)


def _get_job_or_404(db: Session, job_id: str) -> TranscriptionJob:
    """Fetch a transcription job by ID or raise 404."""
    job = db.get(TranscriptionJob, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transcription job not found.")
    return job


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    """Basic liveness endpoint."""
    return {"status": "ok"}


@app.post(
    "/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(verify_api_key)],
    tags=["transcriptions"],
)
async def upload_audio(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> UploadResponse:
    """Upload a single audio file (max 100 MB) and queue background transcription."""
    filename, data = await _read_validated_audio(file)
    job_id = str(uuid.uuid4())
    storage_path = get_storage().save(f"{job_id}_{filename}", data)

    job = TranscriptionJob(
        id=job_id,
        filename=filename,
        content_type=file.content_type,
        file_size_bytes=len(data),
        storage_path=storage_path,
        status=JobStatus.PENDING,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    settings = get_settings()
    if settings.use_celery:
        transcribe_audio_task.delay(job.id)
    else:
        background_tasks.add_task(run_local_with_retry, job.id)

    return UploadResponse.model_validate(job)


@app.get(
    "/transcriptions/{job_id}",
    response_model=TranscriptionResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["transcriptions"],
)
async def get_transcription(job_id: str, db: Session = Depends(get_db)) -> TranscriptionResponse:
    """Return job status, metadata, and full transcript text."""
    job = _get_job_or_404(db, job_id)
    return TranscriptionResponse.model_validate(job)


@app.get(
    "/transcriptions/{job_id}/segments",
    response_model=SegmentsResponse,
    dependencies=[Depends(verify_api_key)],
    tags=["transcriptions"],
)
async def get_transcription_segments(job_id: str, db: Session = Depends(get_db)) -> SegmentsResponse:
    """Return timestamped transcript segments for a job."""
    job = _get_job_or_404(db, job_id)
    return SegmentsResponse(
        id=job.id,
        status=job.status,
        segments=[SegmentItem.model_validate(seg) for seg in job.segments],
    )

"""Pydantic request/response schemas for the transcription API."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict
from app.models import JobStatus


class UploadResponse(BaseModel):
    """Response returned immediately after queueing an audio upload."""

    id: str
    filename: str
    file_size_bytes: int
    status: JobStatus
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TranscriptionResponse(BaseModel):
    """Job status, metadata, and full transcript text."""

    id: str
    filename: str
    content_type: str | None
    file_size_bytes: int
    status: JobStatus
    transcript_text: str | None
    retry_count: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SegmentItem(BaseModel):
    """Single timestamped transcript segment."""

    segment_index: int
    start_time: float
    end_time: float
    text: str

    model_config = ConfigDict(from_attributes=True)


class SegmentsResponse(BaseModel):
    """Collection of timestamped segments for a transcription job."""

    id: str
    status: JobStatus
    segments: list[SegmentItem]

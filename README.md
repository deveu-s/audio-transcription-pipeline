# Audio Transcription Pipeline

A lightweight asynchronous REST service for uploading audio files (up to 100 MB), processing transcriptions in the background, and querying full transcripts and timestamped segments.

## Architecture Overview

```text
Client ──POST /upload──▶ FastAPI (async validation + auth)
                             │
                             ├──▶ Object Storage (Local disk / S3 adapter)
                             ├──▶ Database (SQLite / PostgreSQL: jobs & segments)
                             └──▶ Queue (Celery + Redis, or in-process fallback)
                                       │
                                       ▼
                                 Worker (retries w/ exponential backoff)
                                       │
                                       ▼
                                 Transcriber (mock / faster-whisper)
```

---

## System Design Decisions

### 1. Handling Concurrent Uploads
- FastAPI's `async` endpoints handle concurrent HTTP connections without blocking the event loop.
- Uploaded files are validated in 1 MB streamed chunks and immediately offloaded to a background worker (`Celery + Redis` in distributed mode, or FastAPI `BackgroundTasks` for single-node local runs), returning `202 Accepted` right away.

### 2. Storing Audio & Transcripts
- **Audio files:** Stored via a pluggable `StorageBackend` (`app/storage.py`). Local disk is used out of the box for zero-setup runs, while production deployments swap in AWS S3 / object storage so application servers remain stateless.
- **Metadata & transcripts:** Stored in a relational database (`SQLAlchemy` with SQLite locally and PostgreSQL in production) across two tables:
  - `transcription_jobs`: `id`, `filename`, `file_size_bytes`, `storage_path`, `status`, `transcript_text`, `retry_count`, `error_message`, `created_at`, `updated_at`
  - `transcript_segments`: `id`, `job_id`, `segment_index`, `start_time`, `end_time`, `text`

### 3. Retry & Recovery for Failed Transcriptions
- Every job transitions through explicit persisted states: `pending` -> `processing` -> `completed` | `failed`.
- On transient failures, the worker retries automatically using **exponential backoff** (`5s * 2^retries`, up to `MAX_RETRIES=3`), updating `retry_count` and `error_message` in the database.
- Segment writes clear any prior rows for `job_id` before inserting, keeping retries idempotent.

### 4. REST API, Validation, Auth & Error Handling
- `POST /upload` — Validates supported extensions (`.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac`, `.webm`), rejects empty files (`400`) and files over `100 MB` (`413`), and queues the job.
- `GET /transcriptions/{id}` — Returns job status, metadata, retry info, and full transcript text (`404` if missing).
- `GET /transcriptions/{id}/segments` — Returns ordered timestamped segments (`start_time`, `end_time`, `text`).
- `GET /health` — Service liveness check.
- **Authentication:** Constant-time `X-API-Key` header verification (`401 Unauthorized` when missing/invalid).

---

## Quick Start (Local)

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
uvicorn app.main:app --reload
```

Open interactive API docs at `http://localhost:8000/docs`.

### Example Requests

```bash
# 1. Upload an audio file
curl -X POST http://localhost:8000/upload \
  -H "X-API-Key: dev-secret-key" \
  -F "file=@sample.mp3"

# 2. Check transcription status and full text
curl http://localhost:8000/transcriptions/<job_id> \
  -H "X-API-Key: dev-secret-key"

# 3. Fetch timestamped segments
curl http://localhost:8000/transcriptions/<job_id>/segments \
  -H "X-API-Key: dev-secret-key"
```

### Optional: Running with Redis + PostgreSQL + Celery

```bash
docker compose up -d
# In .env: set USE_CELERY=true and DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/transcriptions
celery -A app.worker.celery_app worker --loglevel=info
uvicorn app.main:app
```

To enable real local Whisper transcription instead of the lightweight `mock` backend, install `faster-whisper` and set `TRANSCRIBER_BACKEND=faster-whisper` in `.env`.

### Running Tests

```bash
pytest
```

---

## Project Structure

```text
app/
├── auth.py          # X-API-Key authentication dependency
├── config.py        # Environment-based settings (Pydantic)
├── database.py      # SQLAlchemy engine & session setup
├── main.py          # FastAPI routes & upload validation
├── models.py        # TranscriptionJob & TranscriptSegment ORM models
├── schemas.py       # API response schemas
├── storage.py       # StorageBackend interface + LocalStorage
├── transcriber.py   # Mock and faster-whisper transcription backends
└── worker.py        # Celery + exponential backoff retry logic
tests/
└── test_api.py      # Pytest API & validation tests
```

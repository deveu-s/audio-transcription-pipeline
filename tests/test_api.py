"""End-to-end API tests for upload validation, auth, and transcription retrieval."""

import os
import tempfile
from fastapi.testclient import TestClient

_tmp_dir = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_tmp_dir.name, 'test.db')}"
os.environ["UPLOAD_DIR"] = os.path.join(_tmp_dir.name, "uploads")
os.environ["API_KEY"] = "test-api-key"
os.environ["USE_CELERY"] = "false"
os.environ["TRANSCRIBER_BACKEND"] = "mock"

from app.main import app  # noqa: E402

AUTH_HEADERS = {"X-API-Key": "test-api-key"}


def test_health_check() -> None:
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_upload_requires_api_key() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/upload",
            files={"file": ("sample.mp3", b"fake-audio-bytes", "audio/mpeg")},
        )
    assert response.status_code == 401


def test_upload_rejects_unsupported_extension() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/upload",
            headers=AUTH_HEADERS,
            files={"file": ("notes.txt", b"not-audio", "text/plain")},
        )
    assert response.status_code == 400
    assert "Unsupported file format" in response.json()["detail"]


def test_upload_rejects_empty_file() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/upload",
            headers=AUTH_HEADERS,
            files={"file": ("empty.wav", b"", "audio/wav")},
        )
    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_upload_and_fetch_transcription_and_segments() -> None:
    with TestClient(app) as client:
        upload_resp = client.post(
            "/upload",
            headers=AUTH_HEADERS,
            files={"file": ("meeting.mp3", b"RIFF0000WAVE", "audio/mpeg")},
        )
        assert upload_resp.status_code == 202
        job_id = upload_resp.json()["id"]

        job_resp = client.get(f"/transcriptions/{job_id}", headers=AUTH_HEADERS)
        assert job_resp.status_code == 200
        job_data = job_resp.json()
        assert job_data["status"] == "completed"
        assert job_data["transcript_text"]

        seg_resp = client.get(f"/transcriptions/{job_id}/segments", headers=AUTH_HEADERS)
        assert seg_resp.status_code == 200
        seg_data = seg_resp.json()
        assert seg_data["id"] == job_id
        assert len(seg_data["segments"]) >= 1
        assert "start_time" in seg_data["segments"][0]
        assert "end_time" in seg_data["segments"][0]


def test_missing_job_returns_404() -> None:
    with TestClient(app) as client:
        response = client.get("/transcriptions/non-existent-id", headers=AUTH_HEADERS)
    assert response.status_code == 404

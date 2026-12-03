"""Audio transcription backends (mock for lightweight local runs, faster-whisper for real inference)."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from app.config import get_settings


@dataclass(frozen=True)
class SegmentData:
    """Normalized timestamped transcript segment."""

    index: int
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class TranscriptionResult:
    """Full transcript text and ordered timestamped segments."""

    text: str
    segments: list[SegmentData]


@lru_cache(maxsize=1)
def _load_whisper_model(model_name: str):
    """Lazily import and cache the faster-whisper model when enabled."""
    from faster_whisper import WhisperModel

    return WhisperModel(model_name, device="cpu", compute_type="int8")


def _transcribe_mock(audio_path: str) -> TranscriptionResult:
    """Produce deterministic sample segments for local testing without ML weights."""
    filename = Path(audio_path).name
    segments = [
        SegmentData(index=0, start=0.0, end=2.4, text=f"Sample transcript for {filename}."),
        SegmentData(index=1, start=2.4, end=5.1, text="Background transcription pipeline completed successfully."),
    ]
    full_text = " ".join(segment.text for segment in segments)
    return TranscriptionResult(text=full_text, segments=segments)


def _transcribe_whisper(audio_path: str, model_name: str) -> TranscriptionResult:
    """Transcribe audio with faster-whisper and extract timestamped segments."""
    model = _load_whisper_model(model_name)
    raw_segments, _ = model.transcribe(audio_path, beam_size=5)
    segments = [
        SegmentData(
            index=idx,
            start=round(float(seg.start), 2),
            end=round(float(seg.end), 2),
            text=seg.text.strip(),
        )
        for idx, seg in enumerate(raw_segments)
        if seg.text.strip()
    ]
    full_text = " ".join(segment.text for segment in segments)
    return TranscriptionResult(text=full_text, segments=segments)


def transcribe_audio(audio_path: str) -> TranscriptionResult:
    """Run the configured transcription backend on an audio file."""
    settings = get_settings()
    if settings.transcriber_backend == "mock":
        return _transcribe_mock(audio_path)
    if settings.transcriber_backend == "faster-whisper":
        return _transcribe_whisper(audio_path, settings.whisper_model)
    raise ValueError(f"Unsupported transcriber backend: {settings.transcriber_backend}")

"""Local, resumable speech transcription."""

from .faster_whisper import (
    TranscriptionConfig,
    TranscriptionError,
    iter_transcript_segments,
    transcribe_job,
)

__all__ = [
    "TranscriptionConfig",
    "TranscriptionError",
    "iter_transcript_segments",
    "transcribe_job",
]

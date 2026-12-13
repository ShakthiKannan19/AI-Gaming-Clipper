"""Intermediate transcript and audio evidence for gaming highlights."""

from .audio import AudioAnalysisConfig, AudioAnalysisError, analyze_audio_job
from .visual import VisualAnalysisConfig, VisualAnalysisError, analyze_visual_job
from .combined import CombinedAnalysisConfig, CombinedAnalysisError, ScoreWeights, combine_highlight_events
from .evaluation import aggregate_evaluation_results, evaluate_candidate_package, validate_reference_annotations

from .transcript import (
    TranscriptAnalysisConfig,
    TranscriptAnalysisError,
    analyze_transcript_job,
    detect_transcript_events,
)

__all__ = [
    "AudioAnalysisConfig",
    "AudioAnalysisError",
    "analyze_audio_job",
    "VisualAnalysisConfig",
    "VisualAnalysisError",
    "analyze_visual_job",
    "ScoreWeights",
    "CombinedAnalysisConfig",
    "CombinedAnalysisError",
    "combine_highlight_events",
    "evaluate_candidate_package",
    "aggregate_evaluation_results",
    "validate_reference_annotations",
    "TranscriptAnalysisConfig",
    "TranscriptAnalysisError",
    "analyze_transcript_job",
    "detect_transcript_events",
]

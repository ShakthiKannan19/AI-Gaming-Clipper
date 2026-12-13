"""Deterministic cross-modal candidate scoring and source-bounded clip selection."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..audio.extract import _sha256
from ..jobs.manifest import read_manifest
from .audio import AUDIO_ANALYZER_VERSION, AUDIO_EVENT_SCHEMA_VERSION
from .transcript import ANALYZER_VERSION as TRANSCRIPT_ANALYZER_VERSION, EVENT_SCHEMA_VERSION as TRANSCRIPT_EVENT_SCHEMA_VERSION
from .visual import VISUAL_ANALYZER_VERSION, VISUAL_EVENT_SCHEMA_VERSION

COMBINED_SCHEMA_VERSION = "1.0"
COMBINED_ANALYZER_NAME = "gaming-highlight-analysis"
COMBINED_ANALYZER_VERSION = "0.1.2"
SIGNALS = ("transcript", "audio", "visual")
MAX_INPUT_CHECKPOINT_BYTES = 32 * 1024 * 1024
MAX_PROPOSALS_PER_CHUNK = 5000
MAX_REJECTED_RECORDS = 2000
MAX_EVENT_ROWS_PER_SIGNAL = 2_000_000
MAX_TRANSCRIPT_CONTEXT_CHARS = 4000


class CombinedAnalysisError(RuntimeError):
    """Invalid combined-scoring settings or source job."""


@dataclass(frozen=True)
class ScoreWeights:
    transcript: float = 0.40
    audio: float = 0.30
    visual: float = 0.20
    context: float = 0.10

    def __post_init__(self) -> None:
        values = (self.transcript, self.audio, self.visual, self.context)
        if any(not math.isfinite(value) or value < 0 for value in values):
            raise ValueError("Scoring weights must be finite and non-negative")
        if abs(sum(values) - 1.0) > 1e-9:
            raise ValueError("Scoring weights must sum to 1.0")

    def as_dict(self) -> dict[str, float]:
        return asdict(self)

    @classmethod
    def lower_visual(cls) -> "ScoreWeights":
        return cls(transcript=0.40, audio=0.35, visual=0.15, context=0.10)


@dataclass(frozen=True)
class CombinedAnalysisConfig:
    weights: ScoreWeights = ScoreWeights()
    transcript_audio_window_seconds: float = 5.0
    transcript_visual_window_seconds: float = 8.0
    audio_visual_window_seconds: float = 3.0
    lead_in_seconds: float = 6.0
    follow_through_seconds: float = 10.0
    min_clip_seconds: float = 20.0
    max_clip_seconds: float = 60.0
    dialogue_alignment_seconds: float = 2.0
    min_combined_score: float = 30.0
    single_signal_score_cap: float = 45.0
    weak_single_signal_score_cap: float = 28.0
    processing_chunk_seconds: int = 300
    max_proposals_per_chunk: int = MAX_PROPOSALS_PER_CHUNK
    max_rejected_records: int = MAX_REJECTED_RECORDS
    max_input_checkpoint_bytes: int = MAX_INPUT_CHECKPOINT_BYTES
    max_candidate_checkpoint_bytes: int = 16 * 1024 * 1024

    def __post_init__(self) -> None:
        if not isinstance(self.weights, ScoreWeights):
            raise ValueError("weights must be a ScoreWeights instance")
        for name in ("transcript_audio_window_seconds", "transcript_visual_window_seconds", "audio_visual_window_seconds",
                     "lead_in_seconds", "follow_through_seconds", "min_clip_seconds", "max_clip_seconds",
                     "dialogue_alignment_seconds", "min_combined_score", "single_signal_score_cap", "weak_single_signal_score_cap"):
            value = getattr(self, name)
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")
        if not 0 < self.min_clip_seconds <= self.max_clip_seconds <= 60:
            raise ValueError("clip duration must satisfy 0 < min <= max <= 60")
        if not 0 <= self.min_combined_score <= 100 or not 0 <= self.weak_single_signal_score_cap <= self.single_signal_score_cap <= 100:
            raise ValueError("score thresholds and caps must be in 0..100")
        for name in ("processing_chunk_seconds", "max_proposals_per_chunk", "max_rejected_records", "max_input_checkpoint_bytes", "max_candidate_checkpoint_bytes"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "weights": self.weights.as_dict()}


def _canonical_hash(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_package_header(path: Path) -> dict[str, Any]:
    """Decode only package metadata before the events array; event data stays chunked."""
    try:
        with path.open("r", encoding="utf-8") as stream:
            data = stream.read(2 * 1024 * 1024)
    except OSError as exc:
        raise CombinedAnalysisError(f"Cannot read event package {path.name}: {exc}") from exc
    decoder = json.JSONDecoder()
    cursor = 0
    def ws(pos: int) -> int:
        while pos < len(data) and data[pos].isspace():
            pos += 1
        return pos
    cursor = ws(cursor)
    if cursor >= len(data) or data[cursor] != "{":
        raise CombinedAnalysisError(f"Malformed event package header: {path.name}")
    cursor += 1
    result: dict[str, Any] = {}
    while cursor < len(data):
        cursor = ws(cursor)
        if data[cursor:cursor + 1] == "}":
            break
        key, cursor = decoder.raw_decode(data, cursor)
        cursor = ws(cursor)
        if data[cursor:cursor + 1] != ":":
            raise CombinedAnalysisError(f"Malformed event package header: {path.name}")
        cursor = ws(cursor + 1)
        if key == "events":
            if data[cursor:cursor + 1] != "[":
                raise CombinedAnalysisError(f"Event package has no events array: {path.name}")
            return result
        try:
            value, cursor = decoder.raw_decode(data, cursor)
        except json.JSONDecodeError as exc:
            raise CombinedAnalysisError(f"Event package header exceeds the bounded header reader: {path.name}") from exc
        result[key] = value
        cursor = ws(cursor)
        if data[cursor:cursor + 1] == ",":
            cursor += 1
        elif data[cursor:cursor + 1] == "}":
            break
        else:
            raise CombinedAnalysisError(f"Malformed event package header: {path.name}")
    raise CombinedAnalysisError(f"Event package is missing its events array: {path.name}")


def _expected_signal_meta(signal: str) -> tuple[str, str, str]:
    if signal == "transcript":
        return TRANSCRIPT_EVENT_SCHEMA_VERSION, "transcript-highlight-analysis", TRANSCRIPT_ANALYZER_VERSION
    if signal == "audio":
        return AUDIO_EVENT_SCHEMA_VERSION, "adaptive-audio-activity", AUDIO_ANALYZER_VERSION
    return VISUAL_EVENT_SCHEMA_VERSION, "sparse-visual-activity", VISUAL_ANALYZER_VERSION


def _finite_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _validate_event(signal: str, event: Any, identity: str, duration: float) -> bool:
    if not isinstance(event, dict) or event.get("source_identity") != identity or not isinstance(event.get("event_id"), str):
        return False
    try:
        start = float(event["start_seconds"])
        end = float(event["end_seconds"])
        score_key = {"transcript": "transcript_score", "audio": "audio_score", "visual": "visual_score"}[signal]
        score = float(event[score_key])
    except (KeyError, TypeError, ValueError):
        return False
    if not all(math.isfinite(v) for v in (start, end, score)) or start < 0 or end < start or end > duration + 1e-3 or not 0 <= score <= 100:
        return False
    if (not isinstance(event.get("category"), str) or not isinstance(event.get("quality_warnings", []), list)
            or any(not isinstance(item, str) for item in event.get("quality_warnings", []))
            or not isinstance(event.get("selection_reasons", []), list)):
        return False
    if signal == "transcript":
        try:
            trigger_start, trigger_end = float(event["trigger_start_seconds"]), float(event["trigger_end_seconds"])
        except (KeyError, TypeError, ValueError):
            return False
        if not all(math.isfinite(v) for v in (trigger_start, trigger_end)) or trigger_start < 0 or trigger_end < trigger_start or trigger_end > duration + 1e-3:
            return False
        if not isinstance(event.get("transcript_context"), list) or not isinstance(event.get("evidence"), list):
            return False
        for segment in event["transcript_context"]:
            if not isinstance(segment, dict) or not isinstance(segment.get("text"), str):
                return False
            try:
                ss, se = float(segment["start_seconds"]), float(segment["end_seconds"])
            except (KeyError, TypeError, ValueError):
                return False
            if not math.isfinite(ss) or not math.isfinite(se) or ss < 0 or se < ss or se > duration + 1e-3:
                return False
    else:
        try:
            peak = float(event["peak_timestamp_seconds"])
        except (KeyError, TypeError, ValueError):
            return False
        if not math.isfinite(peak) or peak < start - 1e-3 or peak > end + 1e-3:
            return False
    return event.get("evidence_strength") in {"weak", "moderate", "strong"}


def _validate_input_signal(job_dir: Path, manifest: dict[str, Any], signal: str, identity: str, duration: float,
                           max_bytes: int) -> tuple[dict[str, Any] | None, list[tuple[Path, str]], list[str]]:
    folder, package_name = {
        "transcript": ("transcript-analysis", "transcript-events-v1.json"),
        "audio": ("audio-analysis", "audio-events-v1.json"),
        "visual": ("visual-analysis", "visual-events-v1.json"),
    }[signal]
    base = job_dir / "highlights" / folder
    package = base / package_name
    if not package.is_file():
        return None, [], [f"{signal}_analysis_unavailable"]
    try:
        header = _read_package_header(package)
        schema, analyzer_name, version = _expected_signal_meta(signal)
        analyzer = header.get("analyzer")
        if (header.get("schema_version") != schema or header.get("analysis_stage") != f"{signal}_analysis"
                or header.get("job_id") != manifest.get("job_id") or header.get("source", {}).get("identity") != identity
                or abs(float(header.get("source", {}).get("duration_seconds")) - duration) > 1e-3
                or not isinstance(analyzer, dict) or analyzer.get("name") != analyzer_name or analyzer.get("version") != version
                or not isinstance(analyzer.get("config_sha256"), str)
                or header.get("available_signals") != [signal]
                or set(header.get("unavailable_signals", [])) != set(SIGNALS) - {signal}):
            raise CombinedAnalysisError(f"{signal} package identity, schema, or analyzer configuration is incompatible")
        statuses = header.get("chunk_statuses")
        if not isinstance(statuses, list) or any(not isinstance(item, dict) or item.get("status") not in {"processed", "reused"} for item in statuses):
            raise CombinedAnalysisError(f"{signal} package has incomplete chunk statuses")
        records: list[tuple[Path, str]] = []
        fingerprint: list[str] = []
        seen_chunks: set[str] = set()
        for status in statuses:
            chunk_id = status.get("chunk_id")
            if not isinstance(chunk_id, str) or not chunk_id.startswith("chunk-"):
                raise CombinedAnalysisError(f"{signal} package contains invalid chunk metadata")
            if chunk_id in seen_chunks:
                raise CombinedAnalysisError(f"{signal} package contains duplicate chunk IDs")
            seen_chunks.add(chunk_id)
            checkpoint = base / "chunks" / f"{chunk_id}.json"
            if not checkpoint.is_file() or checkpoint.stat().st_size > max_bytes:
                raise CombinedAnalysisError(f"{signal} checkpoint is missing or exceeds size limit: {chunk_id}")
            record = json.loads(checkpoint.read_text(encoding="utf-8"))
            if record.get("status") != "complete":
                raise CombinedAnalysisError(f"{signal} checkpoint is not complete: {chunk_id}")
            events = record.get("events")
            if not isinstance(events, list) or any(not _validate_event(signal, event, identity, duration) for event in events):
                raise CombinedAnalysisError(f"{signal} checkpoint event data is malformed: {chunk_id}")
            if signal == "transcript":
                transcription = manifest.get("transcription", {})
                if transcription.get("status") != "complete" or transcription.get("configuration", {}).get("language") != "en" or transcription.get("configuration", {}).get("task") != "transcribe":
                    raise CombinedAnalysisError("transcript checkpoint is not a completed English transcription")
                transcription_chunk = manifest.get("transcription", {}).get("chunks", {}).get(chunk_id, {})
                transcript_path = Path(transcription_chunk.get("path", ""))
                try:
                    transcript_path.resolve().relative_to(job_dir)
                except ValueError:
                    raise CombinedAnalysisError("transcript checkpoint path escapes the source job")
                if (record.get("source_identity") != identity or record.get("chunk_id") != chunk_id
                        or record.get("config_sha256") != analyzer["config_sha256"]
                        or record.get("transcript_sha256") != transcription_chunk.get("document_sha256")
                        or not transcript_path.is_file() or _file_sha256(transcript_path) != record.get("transcript_sha256")):
                    raise CombinedAnalysisError(f"transcript checkpoint dependency mismatch: {chunk_id}")
            elif signal == "audio":
                try:
                    index = int(chunk_id.rsplit("-", 1)[1])
                    audio_chunk = next(row for row in manifest.get("chunks", []) if int(row.get("index", -1)) == index)
                except (ValueError, StopIteration):
                    raise CombinedAnalysisError(f"audio checkpoint refers to an unknown source chunk: {chunk_id}")
                if (record.get("schema_version") != schema or record.get("algorithm_version") != version
                        or record.get("source_identity") != identity or record.get("audio_sha256") != audio_chunk.get("sha256")
                        or abs(float(record.get("source_duration_seconds")) - duration) > 1e-3
                        or abs(float(record.get("chunk_start_seconds")) - float(audio_chunk.get("start_seconds"))) > 1e-3
                        or abs(float(record.get("chunk_end_seconds")) - float(audio_chunk.get("end_seconds"))) > 1e-3
                        or record.get("config_sha256") != analyzer["config_sha256"]
                        or record.get("next_state_sha256") != _canonical_hash(record.get("next_state"))):
                    raise CombinedAnalysisError(f"audio checkpoint integrity or configuration mismatch: {chunk_id}")
            else:
                if (record.get("schema_version") != schema or record.get("algorithm_version") != version
                        or record.get("source_identity") != identity or record.get("config_sha256") != analyzer["config_sha256"]
                        or record.get("source_sha256") != header.get("source", {}).get("sha256")
                        or not _finite_number(record.get("start_seconds")) or not _finite_number(record.get("end_seconds"))
                        or not 0 <= record["start_seconds"] < record["end_seconds"] <= duration + 1e-3
                        or record.get("next_state_sha256") != _canonical_hash(record.get("next_state"))):
                    raise CombinedAnalysisError(f"visual checkpoint integrity or configuration mismatch: {chunk_id}")
            digest = _file_sha256(checkpoint)
            records.append((checkpoint, digest))
            fingerprint.append(f"{checkpoint.name}:{digest}")
        if signal in {"transcript", "audio"}:
            expected_ids = {f"chunk-{int(item['index']):05d}" for item in manifest.get("chunks", []) if item.get("status") == "complete"}
        else:
            visual_chunk_seconds = analyzer.get("configuration", {}).get("chunk_seconds")
            if isinstance(visual_chunk_seconds, bool) or not isinstance(visual_chunk_seconds, int) or visual_chunk_seconds <= 0:
                raise CombinedAnalysisError("visual checkpoint chunk configuration is invalid")
            expected_ids = {f"chunk-{index:05d}" for index in range(math.ceil(duration / visual_chunk_seconds))}
        if seen_chunks != expected_ids:
            raise CombinedAnalysisError(f"{signal} checkpoint set does not cover the configured source chunks")
        return {"header": header, "header_sha256": _file_sha256(package), "analyzer_config_sha256": analyzer["config_sha256"]}, records, fingerprint
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError, CombinedAnalysisError) as exc:
        return None, [], [f"{signal}_checkpoint_invalid:{type(exc).__name__}:{str(exc)[:120]}"]


def _anchor(signal: str, event: dict[str, Any]) -> float:
    if signal == "transcript":
        return (float(event["trigger_start_seconds"]) + float(event["trigger_end_seconds"])) / 2
    return float(event["peak_timestamp_seconds"])


def _event_payload(db: sqlite3.Connection, event_id: int) -> dict[str, Any]:
    row = db.execute("SELECT event_json FROM events WHERE row_id=?", (event_id,)).fetchone()
    return json.loads(row[0])


def _related(signal_a: str, event_a: dict[str, Any], signal_b: str, event_b: dict[str, Any], config: CombinedAnalysisConfig) -> bool:
    bounds_a = (float(event_a["start_seconds"]), float(event_a["end_seconds"]))
    bounds_b = (float(event_b["start_seconds"]), float(event_b["end_seconds"]))
    if bounds_a[0] <= bounds_b[1] and bounds_b[0] <= bounds_a[1]:
        return True
    gap = max(bounds_b[0] - bounds_a[1], bounds_a[0] - bounds_b[1], 0.0)
    pair = {signal_a, signal_b}
    tolerance = (config.transcript_audio_window_seconds if pair == {"transcript", "audio"} else
                 config.transcript_visual_window_seconds if pair == {"transcript", "visual"} else
                 config.audio_visual_window_seconds)
    if gap > tolerance:
        return False
    events = {signal_a: event_a, signal_b: event_b}
    if pair == {"transcript", "audio"}:
        text, sound = events["transcript"], events["audio"]
        # Delayed commentary can corroborate activity; an isolated weak interjection
        # needs a short transient/energy-change event rather than routine loudness.
        return (text.get("evidence_strength") in {"moderate", "strong"}
                or (sound.get("category") in {"short_audio_burst", "sudden_energy_change"}
                    and float(sound.get("audio_score", 0)) >= 55))
    if pair == {"transcript", "visual"}:
        text, picture = events["transcript"], events["visual"]
        return (text.get("evidence_strength") in {"moderate", "strong"}
                and picture.get("category") in {"visual_activity_burst", "sustained_visual_activity"}
                and "brief_flash_candidate" not in picture.get("quality_warnings", []))
    sound, picture = events["audio"], events["visual"]
    sound_category = sound.get("category")
    picture_category = picture.get("category")
    return (sound_category in {"short_audio_burst", "sudden_energy_change", "sustained_high_energy"}
            and picture_category in {"visual_activity_burst", "sustained_visual_activity"}
            and float(sound.get("audio_score", 0)) >= 65
            and float(picture.get("visual_score", 0)) >= 65
            and sound.get("evidence_strength") in {"moderate", "strong"}
            and picture.get("evidence_strength") in {"moderate", "strong"})


def _strength_value(value: str) -> float:
    return {"weak": 0.50, "moderate": 0.78, "strong": 1.0}.get(value, 0.0)


def _transcript_context(events: dict[str, dict[str, Any]], start: float, end: float) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    segments: dict[str, dict[str, Any]] = {}
    for event in events.values():
        if event.get("_signal") != "transcript":
            continue
        for segment in event.get("transcript_context", []):
            if not isinstance(segment, dict) or not isinstance(segment.get("text"), str):
                continue
            sid = str(segment.get("segment_id", ""))
            try:
                ss, se = float(segment["start_seconds"]), float(segment["end_seconds"])
            except (KeyError, TypeError, ValueError):
                continue
            if not math.isfinite(ss) or not math.isfinite(se) or ss < 0 or se < ss:
                continue
            if se >= start and ss <= end:
                segments[sid or f"{ss:.3f}:{se:.3f}"] = {"segment_id": sid, "start_seconds": ss, "end_seconds": se, "text": segment["text"]}
    ordered = sorted(segments.values(), key=lambda s: (s["start_seconds"], s["end_seconds"], s["segment_id"]))[:100]
    text = " ".join(item["text"].strip() for item in ordered if item["text"].strip())[:MAX_TRANSCRIPT_CONTEXT_CHARS]
    start_time = min((item["start_seconds"] for item in ordered), default=start)
    end_time = max((item["end_seconds"] for item in ordered), default=end)
    return {"text": text, "start_seconds": start_time, "end_seconds": end_time,
            "segment_ids": [item["segment_id"] for item in ordered if item["segment_id"]]}, ordered


def _candidate_from_anchor(db: sqlite3.Connection, anchor_signal: str, anchor_id: int,
                           available: list[str], missing: list[str], identity: str, duration: float,
                           config: CombinedAnalysisConfig, weights: ScoreWeights, config_hash: str) -> dict[str, Any] | None:
    anchor_event = _event_payload(db, anchor_id)
    anchor_time = _anchor(anchor_signal, anchor_event)
    chosen: dict[str, dict[str, Any]] = {anchor_signal: anchor_event}
    for signal in available:
        if signal == anchor_signal:
            continue
        max_window = max(config.transcript_audio_window_seconds, config.transcript_visual_window_seconds, config.audio_visual_window_seconds)
        rows = db.execute("SELECT row_id,event_json FROM events WHERE signal=? AND (anchor BETWEEN ? AND ? OR (start<=? AND end>=?)) ORDER BY abs(anchor-?),event_id LIMIT 64",
                          (signal, max(0.0, anchor_time - max_window), min(duration, anchor_time + max_window),
                           anchor_time + max_window, max(0.0, anchor_time - max_window), anchor_time)).fetchall()
        best: tuple[float, int, dict[str, Any]] | None = None
        for row_id, raw in rows:
            event = json.loads(raw)
            if not _related(anchor_signal, anchor_event, signal, event, config):
                continue
            score_key = {"transcript": "transcript_score", "audio": "audio_score", "visual": "visual_score"}[signal]
            weighted_evidence = weights.__getattribute__(signal) * float(event[score_key]) * _strength_value(event["evidence_strength"])
            proximity = abs(_anchor(signal, event) - anchor_time)
            rank = (weighted_evidence - proximity * 1e-3, -proximity, event)
            if best is None or rank[:2] > best[:2]:
                best = (rank[0], int(row_id), event)
        if best:
            chosen[signal] = best[2]
    chosen_payloads = {signal: {**event, "_signal": signal} for signal, event in chosen.items()}
    support_ids = sorted(event["event_id"] for event in chosen.values())
    if len(support_ids) != len(set(support_ids)):
        return None
    # Build a source-bounded context window around the primary event, retaining its full support interval.
    primary_signal, primary_event = max(chosen.items(), key=lambda pair: (
        weights.__getattribute__(pair[0]) * float(pair[1]["transcript_score" if pair[0] == "transcript" else "audio_score" if pair[0] == "audio" else "visual_score"]) * _strength_value(pair[1]["evidence_strength"]),
        -_anchor(pair[0], pair[1]), pair[0]))
    primary_timestamp = min(duration, max(0.0, _anchor(primary_signal, primary_event)))
    event_start = min(float(e["start_seconds"]) for e in chosen.values())
    event_end = max(float(e["end_seconds"]) for e in chosen.values())
    start = max(0.0, min(primary_timestamp - config.lead_in_seconds, event_start))
    end = min(duration, max(primary_timestamp + config.follow_through_seconds, event_end))
    if end - start < config.min_clip_seconds:
        missing_duration = config.min_clip_seconds - (end - start)
        add_before = min(start, missing_duration / 2)
        start -= add_before
        missing_duration -= add_before
        end = min(duration, end + missing_duration)
        if end - start < config.min_clip_seconds:
            start = max(0.0, end - config.min_clip_seconds)
            end = min(duration, start + config.min_clip_seconds)
    warnings: set[str] = set()
    transcript_context, context_segments = _transcript_context(chosen_payloads, start, end)
    # Preserve a complete supporting ASR segment when it fits inside the clip duration budget.
    for segment in context_segments:
        proposed_start = min(start, max(0.0, segment["start_seconds"]))
        proposed_end = max(end, min(duration, segment["end_seconds"]))
        contains_anchor = segment["start_seconds"] <= primary_timestamp <= segment["end_seconds"]
        near_clip_edge = min(abs(start - segment["start_seconds"]), abs(end - segment["end_seconds"])) <= config.dialogue_alignment_seconds
        if (contains_anchor or near_clip_edge) and proposed_end - proposed_start <= config.max_clip_seconds:
            start, end = proposed_start, proposed_end
    if end - start > config.max_clip_seconds:
        start = max(0.0, primary_timestamp - config.max_clip_seconds / 2)
        end = min(duration, start + config.max_clip_seconds)
        start = max(0.0, end - config.max_clip_seconds)
        warnings.add("transcript_context_truncated")
    transcript_context, context_segments = _transcript_context(chosen_payloads, start, end)
    if start <= 1e-9 or end >= duration - 1e-9:
        warnings.add("source_boundary_context_limited")
    if "transcript" not in chosen:
        warnings.add("transcript_context_unavailable_for_event")
    if "audio" not in chosen:
        warnings.add("audio_event_not_correlated")
    if "visual" not in chosen:
        warnings.add("visual_event_not_correlated")
    if len(chosen) == 1:
        warnings.add("single_signal_only")
    if "transcript" in chosen and chosen["transcript"]["evidence_strength"] == "weak":
        warnings.add("weak_transcript_evidence")
    if "audio" in chosen:
        warnings.update(chosen["audio"]["quality_warnings"])
        warnings.add("audio_activity_is_not_semantic_evidence")
    if "visual" in chosen:
        warnings.update(chosen["visual"]["quality_warnings"])
        warnings.add("visual_activity_is_not_semantic_evidence")
    if duration < config.min_clip_seconds:
        warnings.add("source_shorter_than_minimum_clip")
        return None
    clip_duration = end - start
    if clip_duration < config.min_clip_seconds - 1e-6 or clip_duration > config.max_clip_seconds + 1e-6:
        warnings.add("duration_out_of_policy")
        return None
    # Context/completeness is computed from measurable context features only.
    completeness = None
    if context_segments:
        completeness = sum(1 for seg in context_segments if seg["start_seconds"] >= start - 1e-6 and seg["end_seconds"] <= end + 1e-6) / len(context_segments)
    setup_reaction = min(1.0, 0.48 + 0.26 * (len(chosen) - 1) + (0.12 if len(context_segments) >= 2 else 0))
    duration_fit = 1.0 if clip_duration <= 45 else 0.85
    boundary_safety = 0.55 if "source_boundary_context_limited" in warnings else 1.0
    context_parts = [(0.25, setup_reaction), (0.20, duration_fit), (0.20, boundary_safety)]
    if completeness is not None:
        context_parts.append((0.35, completeness))
    context_score = 100 * sum(weight * value for weight, value in context_parts) / sum(weight for weight, _ in context_parts)
    signal_scores: dict[str, float | None] = {}
    for signal in SIGNALS:
        if signal not in available:
            signal_scores[signal] = None
        elif signal in chosen:
            signal_scores[signal] = float(chosen[signal][{"transcript": "transcript_score", "audio": "audio_score", "visual": "visual_score"}[signal]])
        else:
            signal_scores[signal] = 0.0
    signal_scores["context"] = context_score
    weight_values = weights.as_dict()
    usable = [signal for signal in (*SIGNALS, "context") if signal == "context" or signal in available]
    denom = sum(weight_values[s] for s in usable)
    if denom <= 0:
        return None
    score = sum(weight_values[s] * float(signal_scores[s]) for s in usable if signal_scores[s] is not None) / denom
    evidence_count = len(chosen)
    effective_strengths = [event["evidence_strength"] for signal, event in chosen.items()
                           if not (signal == "visual" and "brief_flash_candidate" in event.get("quality_warnings", []))]
    if len(effective_strengths) >= 2 and sum(value == "strong" for value in effective_strengths) >= 2:
        strength = "strong"
    elif len(effective_strengths) >= 2 and any(value in {"moderate", "strong"} for value in effective_strengths):
        strength = "moderate"
    elif len(effective_strengths) == 1 and effective_strengths[0] == "strong":
        strength = "moderate"
    else:
        strength = "weak"
    if evidence_count == 1:
        cap = config.weak_single_signal_score_cap if strength == "weak" else config.single_signal_score_cap
        score = min(score, cap)
    category = chosen["transcript"]["category"] if "transcript" in chosen else "mixed"
    if "transcript" in chosen and len(chosen) > 1 and any(str(event.get("category")) != category for event in chosen.values() if event is not chosen["transcript"]):
        # Transcript category remains primary; labels from acoustic/visual detectors are not semantic categories.
        pass
    evidence = []
    for signal, event in sorted(chosen.items()):
        score_key = {"transcript": "transcript_score", "audio": "audio_score", "visual": "visual_score"}[signal]
        evidence.append({"signal": signal, "code": str(event.get("category", "activity")),
                         "start_seconds": float(event["start_seconds"]), "end_seconds": float(event["end_seconds"]),
                         "score": float(event[score_key]) / 100.0})
    reasons = []
    for signal, event in sorted(chosen.items()):
        reasons.append({"code": f"{signal}_evidence_support", "detail": f"Correlated {signal} event {event['event_id']} ({event['evidence_strength']} evidence, {event[{ 'transcript':'transcript_score','audio':'audio_score','visual':'visual_score'}[signal]]:.1f}/100)."})
    reasons.append({"code": "weighted_score_explained", "detail": "Combined score applies the configured available-signal weights and context score; it is a ranking value, not a probability."})
    if len(chosen) == 1:
        reasons.append({"code": "single_signal_score_capped", "detail": "Single-modality support is retained but capped to prevent missing-signal renormalization from overstating it."})
    support_key = ",".join(f"{s}:{chosen[s]['event_id']}" for s in sorted(chosen))
    candidate_id = "cand-" + hashlib.sha256(f"{identity}:{COMBINED_ANALYZER_VERSION}:{config_hash}:{category}:{support_key}:{start:.3f}:{end:.3f}".encode()).hexdigest()[:16]
    return {
        "candidate_id": candidate_id, "source_identity": identity,
        "start_seconds": round(start, 3), "end_seconds": round(end, 3), "duration_seconds": round(end - start, 3),
        "primary_event_timestamp_seconds": round(primary_timestamp, 3), "category": category,
        "supporting_event_ids": support_ids, "transcript_context": transcript_context,
        "signal_scores": {key: None if value is None else round(value, 1) for key, value in signal_scores.items()},
        "combined_score": round(score, 1), "evidence_strength": strength,
        "selection_reasons": reasons[:20], "available_signals": [*available, "context"],
        "missing_signals": list(missing), "quality_warnings": sorted(warnings)[:30],
        "evidence": evidence[:100],
    }


def _candidate_valid(candidate: Any, identity: str, duration: float, config: CombinedAnalysisConfig) -> bool:
    if not isinstance(candidate, dict) or candidate.get("source_identity") != identity:
        return False
    try:
        start, end, clip_duration, score = (float(candidate[k]) for k in ("start_seconds", "end_seconds", "duration_seconds", "combined_score"))
    except (KeyError, TypeError, ValueError):
        return False
    primary = candidate.get("primary_event_timestamp_seconds")
    signal_scores = candidate.get("signal_scores")
    available, missing = candidate.get("available_signals"), candidate.get("missing_signals")
    candidate_categories = {"excitement", "funny_dialogue_candidate", "surprise", "frustration", "panic", "celebration", "gaming_slang", "interesting_conversation", "unexpected_reaction", "mixed"}
    scores_valid = (isinstance(signal_scores, dict) and set(signal_scores) == {"transcript", "audio", "visual", "context"}
                    and all(value is None or (_finite_number(value) and 0 <= value <= 100) for value in signal_scores.values()))
    signals_valid = (isinstance(available, list) and isinstance(missing, list)
                     and all(isinstance(item, str) for item in available + missing)
                     and set(available).isdisjoint(missing)
                     and set(available + missing).issubset({"transcript", "audio", "visual", "context"}))
    ctx = candidate.get("transcript_context")
    reasons, warnings, evidence = candidate.get("selection_reasons"), candidate.get("quality_warnings"), candidate.get("evidence")
    context_valid = (isinstance(ctx, dict) and isinstance(ctx.get("text"), str) and len(ctx["text"]) <= MAX_TRANSCRIPT_CONTEXT_CHARS
                     and _finite_number(ctx.get("start_seconds")) and _finite_number(ctx.get("end_seconds"))
                     and 0 <= ctx["start_seconds"] <= ctx["end_seconds"] <= duration
                     and isinstance(ctx.get("segment_ids"), list) and len(ctx["segment_ids"]) <= 100
                     and all(isinstance(item, str) for item in ctx["segment_ids"]))
    reasons_valid = (isinstance(reasons, list) and 1 <= len(reasons) <= 20
                     and all(isinstance(item, dict) and isinstance(item.get("code"), str)
                             and re.fullmatch(r"[a-z][a-z0-9_]{1,63}", item["code"])
                             and isinstance(item.get("detail"), str) and 0 < len(item["detail"]) <= 300 for item in reasons))
    warnings_valid = (isinstance(warnings, list) and len(warnings) <= 30
                      and all(isinstance(item, str) and re.fullmatch(r"[a-z][a-z0-9_]{1,63}", item) for item in warnings)
                      and len(set(warnings)) == len(warnings))
    evidence_valid = (isinstance(evidence, list) and 1 <= len(evidence) <= 100
                      and all(isinstance(item, dict) and item.get("signal") in {"transcript", "audio", "visual", "context"}
                              and isinstance(item.get("code"), str) and re.fullmatch(r"[a-z][a-z0-9_]{1,63}", item["code"])
                              and _finite_number(item.get("start_seconds")) and _finite_number(item.get("end_seconds"))
                              and 0 <= item["start_seconds"] <= item["end_seconds"] <= duration
                              and _finite_number(item.get("score")) and 0 <= item["score"] <= 1 for item in evidence))
    ids = candidate.get("supporting_event_ids")
    return (isinstance(candidate.get("candidate_id"), str) and bool(re.fullmatch(r"cand-[0-9a-f]{16}", candidate["candidate_id"]))
            and all(math.isfinite(x) for x in (start, end, clip_duration, score)) and _finite_number(primary) and start <= primary <= end
            and candidate.get("category") in candidate_categories and scores_valid and signals_valid
            and 0 <= start < end <= duration + 1e-6
            and config.min_clip_seconds <= clip_duration <= config.max_clip_seconds and abs((end - start) - clip_duration) <= 0.002
            and 0 <= score <= 100 and isinstance(ids, list) and bool(ids) and len(ids) <= 100
            and all(isinstance(item, str) for item in ids) and len(set(ids)) == len(ids)
            and candidate.get("evidence_strength") in {"weak", "moderate", "strong"}
            and context_valid and reasons_valid and warnings_valid and evidence_valid
            and ("ranking_position" not in candidate or (isinstance(candidate["ranking_position"], int) and candidate["ranking_position"] > 0)))


def _checkpoint_read(path: Path, expected: dict[str, Any], identity: str, duration: float, config: CombinedAnalysisConfig) -> dict[str, Any] | None:
    try:
        if not path.is_file() or path.stat().st_size > config.max_candidate_checkpoint_bytes:
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        payload = {k: v for k, v in value.items() if k != "checkpoint_sha256"}
        if any(value.get(key) != val for key, val in expected.items()) or value.get("checkpoint_sha256") != _canonical_hash(payload):
            return None
        if value.get("status") != "complete" or not isinstance(value.get("proposals"), list) or not isinstance(value.get("rejected"), list):
            return None
        if any(not _candidate_valid(candidate, identity, duration, config) for candidate in value["proposals"]):
            return None
        return value
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _atomic_text_output(path: Path, writer) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            writer(stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


def _event_input_hash(signal_meta: dict[str, Any], fingerprints: dict[str, list[str]], available: list[str], missing: list[str]) -> str:
    return _canonical_hash({"signals": {s: {"header": signal_meta[s], "checkpoints": fingerprints[s]} for s in available}, "missing": missing})


def _overlap(a: dict[str, Any], b: dict[str, Any]) -> float:
    inter = max(0.0, min(a["end_seconds"], b["end_seconds"]) - max(a["start_seconds"], b["start_seconds"]))
    if inter <= 0:
        return 0.0
    union = max(a["end_seconds"], b["end_seconds"]) - min(a["start_seconds"], b["start_seconds"])
    return inter / union if union > 0 else 0.0


def _make_candidate_tables(db: sqlite3.Connection) -> None:
    db.executescript("""
    CREATE TABLE events(row_id INTEGER PRIMARY KEY, signal TEXT NOT NULL, event_id TEXT NOT NULL, anchor REAL NOT NULL,
      start REAL NOT NULL, end REAL NOT NULL, score REAL NOT NULL, event_json TEXT NOT NULL, UNIQUE(signal,event_id));
    CREATE INDEX event_signal_time ON events(signal,anchor);
    CREATE TABLE proposals(candidate_id TEXT PRIMARY KEY, score REAL NOT NULL, start REAL NOT NULL, end REAL NOT NULL, candidate_json TEXT NOT NULL);
    CREATE INDEX proposal_rank ON proposals(score DESC,start,candidate_id);
    CREATE TABLE selected(candidate_id TEXT PRIMARY KEY, score REAL NOT NULL, start REAL NOT NULL, end REAL NOT NULL, candidate_json TEXT NOT NULL, rank INTEGER NOT NULL);
    CREATE INDEX selected_bounds ON selected(start,end);
    """)


def combine_highlight_events(job_dir: str | Path, *, config: CombinedAnalysisConfig | None = None,
                             output_path: str | Path | None = None, rejected_path: str | Path | None = None) -> dict[str, Any]:
    """Validate component checkpoints, correlate events and select ranked clips."""
    config = config or CombinedAnalysisConfig()
    job_dir = Path(job_dir).expanduser().resolve()
    try:
        manifest = read_manifest(job_dir / "job.json")
        identity = manifest["source"]["fingerprint"]
        duration = float(manifest["source"]["duration_seconds"])
        job_id = manifest["job_id"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CombinedAnalysisError(f"Cannot validate source job: {exc}") from exc
    if not isinstance(identity, str) or not identity or not math.isfinite(duration) or duration <= 0:
        raise CombinedAnalysisError("Source identity or duration is invalid")
    out_dir = job_dir / "highlights" / "combined-analysis"
    output = Path(output_path).resolve() if output_path else out_dir / "highlight-candidates-v1.json"
    rejected_output = Path(rejected_path).resolve() if rejected_path else out_dir / "rejected-candidates-v1.json"
    for path in (output, rejected_output):
        try:
            path.relative_to(job_dir)
        except ValueError as exc:
            raise CombinedAnalysisError("Candidate outputs must remain inside the job directory") from exc
    config_hash = _canonical_hash({"algorithm_version": COMBINED_ANALYZER_VERSION, "schema_version": COMBINED_SCHEMA_VERSION, **config.as_dict()})
    metadata: dict[str, Any] = {}
    checkpoint_records: dict[str, list[tuple[Path, str]]] = {}
    fingerprints: dict[str, list[str]] = {}
    available: list[str] = []
    missing: list[str] = []
    warnings: list[str] = []
    for signal in SIGNALS:
        meta, records, fingerprint = _validate_input_signal(job_dir, manifest, signal, identity, duration, config.max_input_checkpoint_bytes)
        if meta is None:
            missing.append(signal)
            warnings.extend(fingerprint)
            checkpoint_records[signal] = []
            fingerprints[signal] = []
        else:
            available.append(signal)
            metadata[signal] = meta
            checkpoint_records[signal] = records
            fingerprints[signal] = fingerprint
    inputs_hash = _event_input_hash(metadata, fingerprints, available, missing)
    chunk_count = max(1, math.ceil(duration / config.processing_chunk_seconds))
    chunk_ranges = [(i, i * config.processing_chunk_seconds, min(duration, (i + 1) * config.processing_chunk_seconds)) for i in range(chunk_count)]
    checkpoint_dir = out_dir / "chunks" / config_hash[:16]
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    chunk_paths = [checkpoint_dir / f"chunk-{i:05d}.json" for i in range(chunk_count)]
    processed = reused = invalidated = 0
    all_rejected: list[dict[str, Any]] = []
    rejected_total = 0
    correlated_groups = 0
    proposal_total = 0
    candidate_truncated = False
    input_event_counts = {signal: 0 for signal in SIGNALS}
    with tempfile.TemporaryDirectory(prefix=".fusion-index-", dir=out_dir) as temp_dir:
        db = sqlite3.connect(str(Path(temp_dir) / "index.sqlite"))
        db.row_factory = sqlite3.Row
        _make_candidate_tables(db)
        for signal in available:
            count = 0
            for checkpoint_path, expected_digest in checkpoint_records[signal]:
                if _file_sha256(checkpoint_path) != expected_digest:
                    raise CombinedAnalysisError(f"{signal} checkpoint changed after validation: {checkpoint_path.name}")
                try:
                    record = json.loads(checkpoint_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise CombinedAnalysisError(f"{signal} checkpoint changed or became corrupt: {checkpoint_path.name}") from exc
                for event in record["events"]:
                    anchor = _anchor(signal, event)
                    score = float(event[{"transcript": "transcript_score", "audio": "audio_score", "visual": "visual_score"}[signal]])
                    raw = json.dumps(event, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                    db.execute("INSERT OR IGNORE INTO events(signal,event_id,anchor,start,end,score,event_json) VALUES(?,?,?,?,?,?,?)",
                               (signal, event["event_id"], anchor, float(event["start_seconds"]), float(event["end_seconds"]), score, raw))
                    count += 1
                    if count > MAX_EVENT_ROWS_PER_SIGNAL:
                        raise CombinedAnalysisError(f"{signal} event count exceeds hard safety limit")
            input_event_counts[signal] = count
        db.commit()
        for chunk_index, start, end in chunk_ranges:
            expected = {"schema_version": COMBINED_SCHEMA_VERSION, "algorithm_version": COMBINED_ANALYZER_VERSION,
                        "source_identity": identity, "source_duration_seconds": duration, "config_sha256": config_hash,
                        "inputs_sha256": inputs_hash, "chunk_id": f"chunk-{chunk_index:05d}",
                        "start_seconds": start, "end_seconds": end}
            path = chunk_paths[chunk_index]
            cached = _checkpoint_read(path, expected, identity, duration, config)
            if cached is not None:
                reused += 1
                proposals = cached["proposals"]
                for item in proposals:
                    db.execute("INSERT OR IGNORE INTO proposals VALUES(?,?,?,?,?)",
                               (item["candidate_id"], item["combined_score"], item["start_seconds"], item["end_seconds"],
                                json.dumps(item, ensure_ascii=False, separators=(",", ":"), allow_nan=False)))
                rejected_total += int(cached.get("rejected_total", len(cached["rejected"])))
                correlated_groups += int(cached.get("correlated_groups", len(cached["proposals"]) + cached.get("rejected_total", 0)))
                proposal_total += len(cached["proposals"])
                if len(all_rejected) < config.max_rejected_records:
                    all_rejected.extend(cached["rejected"][:config.max_rejected_records - len(all_rejected)])
                candidate_truncated |= bool(cached.get("rejected_truncated", False))
                continue
            if path.exists():
                invalidated += 1
            proposals: list[dict[str, Any]] = []
            rejected: list[dict[str, Any]] = []
            rejected_in_chunk = 0
            correlated_in_chunk = 0
            anchors = db.execute("SELECT row_id,signal FROM events WHERE anchor>=? AND anchor<? ORDER BY anchor,signal,event_id", (start, end))
            seen_groups: set[tuple[str, ...]] = set()
            for anchor_row in anchors:
                candidate = _candidate_from_anchor(db, anchor_row["signal"], anchor_row["row_id"], available, missing,
                                                   identity, duration, config, config.weights, config_hash)
                if candidate is None:
                    continue
                group = tuple(sorted(candidate["supporting_event_ids"]))
                if group in seen_groups:
                    continue
                seen_groups.add(group)
                correlated_in_chunk += 1
                if not _candidate_valid(candidate, identity, duration, config):
                    rejected_in_chunk += 1
                    continue
                score = candidate["combined_score"]
                reason = None
                if score < config.min_combined_score:
                    reason = "below_quality_threshold"
                elif candidate["evidence_strength"] == "weak":
                    reason = "weak_evidence_not_independently_selectable"
                if reason:
                    rejected_in_chunk += 1
                    if len(rejected) < min(config.max_rejected_records, 500):
                        rejected.append({"candidate_id": candidate["candidate_id"], "combined_score": score,
                                         "reason_code": reason, "supporting_event_ids": candidate["supporting_event_ids"],
                                         "detail": "Candidate retained for debugging but did not meet the configured quality gate."})
                    continue
                proposals.append(candidate)
                if len(proposals) > config.max_proposals_per_chunk:
                    warnings.append("candidate_proposal_limit_reached")
                    proposals.pop()
                    rejected_in_chunk += 1
            rejected_total += rejected_in_chunk
            correlated_groups += correlated_in_chunk
            proposal_total += len(proposals)
            payload = {**expected, "status": "complete", "proposals": proposals, "rejected": rejected,
                       "rejected_total": rejected_in_chunk, "correlated_groups": correlated_in_chunk,
                       "rejected_truncated": rejected_in_chunk > len(rejected)}
            payload["checkpoint_sha256"] = _canonical_hash(payload)
            _atomic_json(path, payload)
            processed += 1
            candidate_truncated |= rejected_in_chunk > len(rejected)
            if len(all_rejected) < config.max_rejected_records:
                all_rejected.extend(rejected[:config.max_rejected_records - len(all_rejected)])
            for item in proposals:
                db.execute("INSERT OR IGNORE INTO proposals VALUES(?,?,?,?,?)",
                           (item["candidate_id"], item["combined_score"], item["start_seconds"], item["end_seconds"],
                            json.dumps(item, ensure_ascii=False, separators=(",", ":"), allow_nan=False)))
            db.commit()
        # Deterministic score-first non-maximum suppression. Any true temporal overlap is excluded.
        selected_count = 0
        rank = 1
        ordered = db.execute("SELECT candidate_id,score,start,end,candidate_json FROM proposals ORDER BY score DESC,start,candidate_id")
        for row in ordered:
            overlaps = db.execute("SELECT candidate_id FROM selected WHERE start < ? AND end > ? LIMIT 1", (row["end"], row["start"])).fetchone()
            if overlaps:
                rejected_total += 1
                if len(all_rejected) < config.max_rejected_records:
                    all_rejected.append({"candidate_id": row["candidate_id"], "combined_score": row["score"],
                                         "reason_code": "overlap_suppressed", "overlaps_candidate_id": overlaps[0],
                                         "detail": "A higher-ranked candidate already covers overlapping source time."})
                else:
                    candidate_truncated = True
                continue
            item = json.loads(row["candidate_json"])
            item["ranking_position"] = rank
            if not _candidate_valid(item, identity, duration, config):
                continue
            raw = json.dumps(item, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            db.execute("INSERT INTO selected VALUES(?,?,?,?,?,?)", (item["candidate_id"], item["combined_score"], item["start_seconds"], item["end_seconds"], raw, rank))
            selected_count += 1
            rank += 1
        db.commit()
        output.parent.mkdir(parents=True, exist_ok=True)
        status = "complete" if selected_count else "no_meaningful_highlights"
        def write_candidates(stream) -> None:
            header = {"schema_version": COMBINED_SCHEMA_VERSION, "job_id": job_id,
                      "source": {"identity": identity, "duration_seconds": duration},
                      "detector": {"name": COMBINED_ANALYZER_NAME, "version": COMBINED_ANALYZER_VERSION, "config_sha256": config_hash},
                      "status": status}
            stream.write(json.dumps(header, ensure_ascii=False, separators=(",", ":"))[:-1] + ',"candidates":[')
            first = True
            for (raw,) in db.execute("SELECT candidate_json FROM selected ORDER BY rank"):
                if not first:
                    stream.write(",")
                stream.write(raw)
                first = False
            stream.write("]}")
        _atomic_text_output(output, write_candidates)
        _atomic_json(rejected_output, {"schema_version": "1.0", "job_id": job_id, "source_identity": identity,
                                      "config_sha256": config_hash, "rejected_total": rejected_total,
                                      "truncated": candidate_truncated or rejected_total > len(all_rejected), "rejected": all_rejected})
        db.close()
    return {"status": status, "job_id": job_id, "source_identity": identity, "source_duration_seconds": duration,
            "available_signals": [*available, "context"], "missing_signals": missing,
            "input_event_counts": input_event_counts, "correlated_event_groups": correlated_groups,
            "candidate_proposals": proposal_total, "selected_candidates": selected_count,
            "rejected_candidates": rejected_total, "rejected_records_truncated": candidate_truncated,
            "processed_chunks": processed, "reused_chunks": reused, "invalidated_chunks": invalidated,
            "output_path": str(output), "rejected_output_path": str(rejected_output),
            "analysis_warnings": sorted(set(warnings))}

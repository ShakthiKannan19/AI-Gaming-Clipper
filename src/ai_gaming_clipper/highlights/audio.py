"""Streaming adaptive audio activity events from verified PCM WAV chunks.

Events describe acoustic activity only. They do not identify speech, laughter,
combat, emotion, or semantic highlights.
"""
from __future__ import annotations

import array
import hashlib
import json
import math
import os
import re
import statistics
import tempfile
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

from ..audio.extract import _sha256
from ..jobs.manifest import read_manifest

AUDIO_EVENT_SCHEMA_VERSION = "1.0"
AUDIO_ANALYZER_NAME = "adaptive-audio-activity"
AUDIO_ANALYZER_VERSION = "0.1.2"
EXPECTED_SAMPLE_RATE = 16_000
EXPECTED_SAMPLE_WIDTH = 2
MAX_CHECKPOINT_BYTES = 32 * 1024 * 1024
MAX_EVENTS_PER_CHUNK = 20_000


class AudioAnalysisError(RuntimeError):
    """Invalid audio analysis configuration or source job."""


@dataclass(frozen=True)
class AudioAnalysisConfig:
    window_seconds: float = 0.1
    baseline_seconds: float = 10.0
    persistence_seconds: float = 1.5
    silence_threshold_dbfs: float = -55.0
    minimum_event_score: float = 30.0
    merge_gap_seconds: float = 0.2
    relative_z_threshold: float = 2.0
    sudden_change_threshold: float = 0.85
    peak_deviation_threshold: float = 0.8
    max_checkpoint_bytes: int = MAX_CHECKPOINT_BYTES
    max_events_per_chunk: int = MAX_EVENTS_PER_CHUNK

    def __post_init__(self) -> None:
        finite_positive = (self.window_seconds, self.baseline_seconds, self.persistence_seconds)
        if any(not math.isfinite(value) or value <= 0 for value in finite_positive):
            raise ValueError("window, baseline and persistence durations must be positive and finite")
        if self.baseline_seconds < self.window_seconds or self.persistence_seconds < self.window_seconds:
            raise ValueError("baseline and persistence must be at least one analysis window")
        if not math.isfinite(self.silence_threshold_dbfs) or not -120 <= self.silence_threshold_dbfs <= 0:
            raise ValueError("silence threshold must be within -120..0 dBFS")
        if not math.isfinite(self.minimum_event_score) or not 0 <= self.minimum_event_score <= 100:
            raise ValueError("minimum event score must be within 0..100")
        if not math.isfinite(self.merge_gap_seconds) or not 0 <= self.merge_gap_seconds <= 3:
            raise ValueError("merge gap must be within 0..3 seconds")
        for value in (self.relative_z_threshold, self.sudden_change_threshold, self.peak_deviation_threshold):
            if not math.isfinite(value) or value <= 0:
                raise ValueError("activity thresholds must be positive and finite")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (self.max_checkpoint_bytes, self.max_events_per_chunk)):
            raise ValueError("size limits must be integers")
        if self.max_checkpoint_bytes < 1024 or self.max_events_per_chunk < 1:
            raise ValueError("size limits must be positive")
        window_frames = self.window_seconds * EXPECTED_SAMPLE_RATE
        if abs(window_frames - round(window_frames)) > 1e-6:
            raise ValueError("window duration must map to an integer number of 16 kHz frames")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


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


def _initial_state() -> dict[str, Any]:
    return {
        "baseline": [],
        "previous_rms_dbfs": None,
        "activity_history": [],
        "open_event": None,
    }


def _read_stats(reader: wave.Wave_read, max_frames: int) -> dict[str, Any] | None:
    try:
        raw = reader.readframes(max_frames)
    except (OSError, EOFError, wave.Error) as exc:
        raise AudioAnalysisError(f"Could not read WAV samples: {exc}") from exc
    if not raw:
        return None
    samples = array.array("h")
    try:
        samples.frombytes(raw)
    except ValueError as exc:
        raise AudioAnalysisError("WAV returned a partial PCM16 sample") from exc
    if os.sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return None
    squares = sum(sample * sample for sample in samples)
    peak_signed = max(samples, key=abs)
    peak = abs(peak_signed)
    peak_index = samples.index(peak_signed)
    clipped = sum(abs(sample) >= 32_760 for sample in samples)
    rms = math.sqrt(squares / len(samples)) / 32_768.0
    rms_dbfs = max(-96.0, 20.0 * math.log10(rms)) if rms > 0 else -96.0
    peak_dbfs = max(-96.0, 20.0 * math.log10(peak / 32_768.0)) if peak else -96.0
    return {
        "rms_dbfs": round(rms_dbfs, 6),
        "peak_dbfs": round(peak_dbfs, 6),
        "peak_amplitude": round(peak / 32_768.0, 8),
        "peak_offset_seconds": peak_index / EXPECTED_SAMPLE_RATE,
        "clipped_samples": clipped,
        "sample_count": len(samples),
    }


def _calibration_baseline(reader: wave.Wave_read, config: AudioAnalysisConfig) -> list[list[float]]:
    """Read at most one baseline window; the rest of the file stays on disk."""
    frames_per_window = round(config.window_seconds * EXPECTED_SAMPLE_RATE)
    count = max(1, round(config.baseline_seconds / config.window_seconds))
    baseline: list[list[float]] = []
    for _ in range(count):
        stats = _read_stats(reader, frames_per_window)
        if stats is None:
            break
        baseline.append([stats["rms_dbfs"], stats["peak_dbfs"]])
    reader.rewind()
    return baseline


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _robust_deviation(value: float, samples: list[list[float]], column: int) -> tuple[float, float]:
    if not samples:
        return value, 0.0
    values = [float(item[column]) for item in samples]
    median = statistics.median(values)
    mad = statistics.median(abs(item - median) for item in values)
    return median, max(1.0, 1.4826 * mad)


def _new_open_event(start: float, chunk_id: str, stats: dict[str, Any], feature: dict[str, Any]) -> dict[str, Any]:
    return {
        "start_seconds": start,
        "end_seconds": feature["end_seconds"],
        "last_active_end_seconds": feature["end_seconds"],
        "peak_timestamp_seconds": start + stats["peak_offset_seconds"],
        "features": {
            "max_rms_dbfs": stats["rms_dbfs"],
            "max_peak_amplitude": stats["peak_amplitude"],
            "max_relative_deviation_z": feature["relative_deviation_z"],
            "max_relative_energy": feature["relative_energy"],
            "max_sudden_change": feature["sudden_change"],
            "max_peak_deviation": feature["peak_deviation"],
            "max_persistence": feature["persistence"],
            "mean_score_sum": feature["audio_score"],
            "window_count": 1,
            "active_windows": 1,
            "silent_windows": int(feature["is_silence"]),
            "sample_count": stats["sample_count"],
            "clipped_samples": stats["clipped_samples"],
        },
        "chunk_ids": [chunk_id],
    }


def _update_open_event(event: dict[str, Any], chunk_id: str, stats: dict[str, Any], feature: dict[str, Any], start: float) -> None:
    values = event["features"]
    values["window_count"] += 1
    values["active_windows"] += 1
    values["silent_windows"] += int(feature["is_silence"])
    values["sample_count"] += stats["sample_count"]
    values["clipped_samples"] += stats["clipped_samples"]
    values["max_rms_dbfs"] = max(values["max_rms_dbfs"], stats["rms_dbfs"])
    if stats["peak_amplitude"] > values["max_peak_amplitude"]:
        values["max_peak_amplitude"] = stats["peak_amplitude"]
        event["peak_timestamp_seconds"] = start + stats["peak_offset_seconds"]
    for name in ("relative_deviation_z", "relative_energy", "sudden_change", "peak_deviation", "persistence"):
        key = "max_" + name
        values[key] = max(values[key], feature[name])
    values["mean_score_sum"] += feature["audio_score"]
    event["end_seconds"] = feature["end_seconds"]
    event["last_active_end_seconds"] = feature["end_seconds"]
    if chunk_id not in event["chunk_ids"]:
        event["chunk_ids"].append(chunk_id)


def _finalize_event(event: dict[str, Any], source_identity: str, config_hash: str) -> dict[str, Any]:
    values = event["features"]
    count = max(1, values["active_windows"])
    duration = max(0.0, event["end_seconds"] - event["start_seconds"])
    score = round(_clamp(values["mean_score_sum"] / count) * 100.0, 1)
    if values["active_windows"] >= 6 and duration >= 0.6:
        category = "sustained_high_energy"
    elif values["active_windows"] == 1:
        category = "short_audio_burst" if values["max_peak_deviation"] >= 0.8 else "sudden_energy_change"
    elif values["max_sudden_change"] >= 0.85 and duration <= 0.5:
        category = "sudden_energy_change"
    elif values["active_windows"] < 6:
        category = "short_audio_burst"
    else:
        category = "relative_energy_rise"
    warnings: list[str] = []
    reasons: list[dict[str, str]] = []
    if values["active_windows"] <= 2:
        warnings.append("brief_audio_transient")
        reasons.append({"code": "short_transient", "detail": "A brief acoustic transient was detected; its source and meaning are unknown."})
    if values["clipped_samples"]:
        warnings.append("clipped_audio")
        reasons.append({"code": "near_full_scale_peak", "detail": "One or more samples reached the PCM clipping range."})
    if values["max_relative_energy"] >= 0.5:
        reasons.append({"code": "relative_energy_above_baseline", "detail": "RMS energy rose relative to the rolling robust baseline."})
    if values["max_sudden_change"] >= 0.5:
        reasons.append({"code": "sudden_energy_change", "detail": "A rapid RMS level change was observed."})
    if values["max_peak_deviation"] >= 0.5:
        reasons.append({"code": "peak_above_baseline", "detail": "Peak amplitude exceeded its adaptive rolling baseline."})
    if values["active_windows"] >= 6 and duration >= 0.6:
        reasons.append({"code": "sustained_activity", "detail": "Elevated relative acoustic activity persisted across multiple windows."})
    if not reasons:
        reasons.append({"code": "audio_activity_only", "detail": "Audio features indicate activity without identifying its semantic source."})
    strength = "weak" if warnings or score < 35 or values["active_windows"] <= 2 else (
        "strong" if score >= 65 and values["active_windows"] >= 6 and values["max_persistence"] >= 0.6 else "moderate"
    )
    material = {
        "source_identity": source_identity,
        "algorithm_version": AUDIO_ANALYZER_VERSION,
        "config_sha256": config_hash,
        "start_seconds": round(event["start_seconds"], 6),
        "end_seconds": round(event["end_seconds"], 6),
        "peak_timestamp_seconds": round(event["peak_timestamp_seconds"], 6),
        "category": category,
        "chunk_ids": event["chunk_ids"],
    }
    event_id = "ae-" + hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
    return {
        "event_id": event_id,
        "source_identity": source_identity,
        "chunk_ids": list(event["chunk_ids"]),
        "start_seconds": round(event["start_seconds"], 6),
        "end_seconds": round(event["end_seconds"], 6),
        "peak_timestamp_seconds": round(event["peak_timestamp_seconds"], 6),
        "category": category,
        "features": {
            "max_rms_dbfs": round(values["max_rms_dbfs"], 3),
            "max_peak_amplitude": round(values["max_peak_amplitude"], 6),
            "max_relative_deviation_z": round(values["max_relative_deviation_z"], 3),
            "max_relative_energy": round(values["max_relative_energy"], 4),
            "max_sudden_change": round(values["max_sudden_change"], 4),
            "max_peak_deviation": round(values["max_peak_deviation"], 4),
            "max_persistence": round(values["max_persistence"], 4),
            "silence_fraction": round(values["silent_windows"] / max(1, values["window_count"]), 4),
            "clipped_fraction": round(values["clipped_samples"] / max(1, values["sample_count"]), 6),
            "active_windows": values["active_windows"],
        },
        "audio_score": score,
        "evidence_strength": strength,
        "selection_reasons": sorted(reasons, key=lambda item: item["code"]),
        "quality_warnings": sorted(set(warnings)),
    }


def _valid_event(event: dict[str, Any], source_identity: str, source_duration: float) -> bool:
    try:
        expected_fields = {
            "event_id", "source_identity", "chunk_ids", "start_seconds", "end_seconds",
            "peak_timestamp_seconds", "category", "features", "audio_score",
            "evidence_strength", "selection_reasons", "quality_warnings",
        }
        feature_fields = {
            "max_rms_dbfs", "max_peak_amplitude", "max_relative_deviation_z",
            "max_relative_energy", "max_sudden_change", "max_peak_deviation",
            "max_persistence", "silence_fraction", "clipped_fraction", "active_windows",
        }
        if set(event) != expected_fields or set(event["features"]) != feature_fields:
            return False
        start, end, peak = (float(event[key]) for key in ("start_seconds", "end_seconds", "peak_timestamp_seconds"))
        score = float(event["audio_score"])
        features = event["features"]
        normalized = ("max_relative_energy", "max_sudden_change", "max_peak_deviation", "max_persistence", "silence_fraction", "clipped_fraction")
        reasons = event["selection_reasons"]
        return (
            event["source_identity"] == source_identity
            and isinstance(event["event_id"], str) and re.fullmatch(r"ae-[0-9a-f]{16}", event["event_id"]) is not None
            and event["category"] in {"short_audio_burst", "sudden_energy_change", "sustained_high_energy", "relative_energy_rise"}
            and event["evidence_strength"] in {"weak", "moderate", "strong"}
            and 0 <= start <= peak <= end <= source_duration + 1e-3
            and math.isfinite(score) and 0 <= score <= 100
            and -96 <= float(features["max_rms_dbfs"]) <= 0
            and 0 <= float(features["max_peak_amplitude"]) <= 1
            and float(features["max_relative_deviation_z"]) >= 0
            and all(math.isfinite(float(features[key])) and 0 <= float(features[key]) <= 1 for key in normalized)
            and isinstance(features["active_windows"], int) and features["active_windows"] >= 1
            and isinstance(reasons, list) and bool(reasons) and all(
                isinstance(reason, dict) and set(reason) == {"code", "detail"}
                and isinstance(reason["detail"], str) and re.fullmatch(r"[a-z][a-z0-9_]{1,63}", str(reason["code"]))
                for reason in reasons
            )
            and isinstance(event["quality_warnings"], list) and all(isinstance(item, str) for item in event["quality_warnings"])
            and isinstance(event["chunk_ids"], list) and bool(event["chunk_ids"])
            and len(set(event["chunk_ids"])) == len(event["chunk_ids"])
        )
    except (KeyError, TypeError, ValueError):
        return False


def _valid_state(state: Any, config: AudioAnalysisConfig) -> bool:
    if not isinstance(state, dict) or set(state) != {"baseline", "previous_rms_dbfs", "activity_history", "open_event"}:
        return False
    baseline = state["baseline"]
    history = state["activity_history"]
    baseline_limit = max(1, round(config.baseline_seconds / config.window_seconds))
    history_limit = max(1, round(config.persistence_seconds / config.window_seconds))
    if not isinstance(baseline, list) or len(baseline) > baseline_limit or not isinstance(history, list) or len(history) > history_limit:
        return False
    for pair in baseline:
        if not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(v, (int, float)) or not math.isfinite(v) or not -96 <= v <= 0 for v in pair):
            return False
    if any(not isinstance(value, bool) for value in history):
        return False
    previous = state["previous_rms_dbfs"]
    if previous is not None and (not isinstance(previous, (int, float)) or not math.isfinite(previous) or not -96 <= previous <= 0):
        return False
    opened = state["open_event"]
    if opened is None:
        return True
    required_open = {"start_seconds", "end_seconds", "last_active_end_seconds", "peak_timestamp_seconds", "features", "chunk_ids"}
    if not isinstance(opened, dict) or set(opened) != required_open or not isinstance(opened["features"], dict) or not isinstance(opened["chunk_ids"], list):
        return False
    try:
        times = [float(opened[key]) for key in ("start_seconds", "end_seconds", "last_active_end_seconds", "peak_timestamp_seconds")]
        values = opened["features"]
        numbers = [float(values[key]) for key in ("max_rms_dbfs", "max_peak_amplitude", "max_relative_deviation_z", "max_relative_energy", "max_sudden_change", "max_peak_deviation", "max_persistence", "mean_score_sum")]
        counts = [values[key] for key in ("window_count", "active_windows", "silent_windows", "sample_count", "clipped_samples")]
        return (
            all(math.isfinite(value) for value in times + numbers)
            and 0 <= times[0] <= times[1] <= times[2]
            and times[0] <= times[3] <= times[1]
            and all(isinstance(value, int) and value >= 0 for value in counts)
            and all(isinstance(chunk_id, str) for chunk_id in opened["chunk_ids"])
        )
    except (KeyError, TypeError, ValueError):
        return False


def _validate_wav(path: Path, expected_duration: float, config: AudioAnalysisConfig) -> tuple[wave.Wave_read, int]:
    try:
        reader = wave.open(str(path), "rb")
    except (OSError, EOFError, wave.Error) as exc:
        raise AudioAnalysisError(f"Invalid WAV file: {exc}") from exc
    try:
        if reader.getnchannels() != 1 or reader.getsampwidth() != EXPECTED_SAMPLE_WIDTH or reader.getframerate() != EXPECTED_SAMPLE_RATE or reader.getcomptype() != "NONE":
            raise AudioAnalysisError("Audio WAV must be uncompressed mono 16 kHz PCM16")
        frame_count = reader.getnframes()
        if frame_count <= 0:
            raise AudioAnalysisError("Audio WAV contains no frames")
        actual_duration = frame_count / reader.getframerate()
        tolerance = max(0.1, config.window_seconds * 2)
        if abs(actual_duration - expected_duration) > tolerance:
            raise AudioAnalysisError("Audio WAV duration does not match the source chunk metadata")
        return reader, frame_count
    except BaseException:
        reader.close()
        raise


def _process_chunk(
    path: Path, *, chunk_id: str, chunk_start: float, chunk_end: float,
    source_identity: str, source_duration: float, state: dict[str, Any],
    config: AudioAnalysisConfig, config_hash: str, is_last: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, int]]:
    reader, frame_count = _validate_wav(path, chunk_end - chunk_start, config)
    state = json.loads(json.dumps(state))
    baseline = state["baseline"]
    baseline_limit = max(1, round(config.baseline_seconds / config.window_seconds))
    history = state["activity_history"]
    persistence_limit = max(1, round(config.persistence_seconds / config.window_seconds))
    frames_per_window = round(config.window_seconds * EXPECTED_SAMPLE_RATE)
    if not baseline:
        baseline.extend(_calibration_baseline(reader, config))
    reader.rewind()
    events: list[dict[str, Any]] = []
    counts = {"windows_processed": 0, "silent_windows": 0, "clipped_samples": 0}
    cursor = 0
    try:
        while True:
            stats = _read_stats(reader, frames_per_window)
            if stats is None:
                break
            counts["windows_processed"] += 1
            counts["clipped_samples"] += stats["clipped_samples"]
            start = chunk_start + cursor / EXPECTED_SAMPLE_RATE
            cursor += stats["sample_count"]
            end = min(chunk_end, chunk_start + cursor / EXPECTED_SAMPLE_RATE)
            is_silence = stats["rms_dbfs"] <= config.silence_threshold_dbfs
            counts["silent_windows"] += int(is_silence)
            baseline_rms, scale_rms = _robust_deviation(stats["rms_dbfs"], baseline, 0)
            baseline_peak, scale_peak = _robust_deviation(stats["peak_dbfs"], baseline, 1)
            z_rms = max(0.0, (stats["rms_dbfs"] - baseline_rms) / scale_rms)
            z_peak = max(0.0, (stats["peak_dbfs"] - baseline_peak) / scale_peak)
            relative_energy = 0.0 if is_silence else _clamp((z_rms - config.relative_z_threshold / 2.0) / (2.0 * config.relative_z_threshold))
            previous_rms = state["previous_rms_dbfs"]
            db_change = stats["rms_dbfs"] - previous_rms if previous_rms is not None else 0.0
            sudden_change = _clamp((abs(db_change) - 3.0) / 15.0)
            peak_deviation = 0.0 if is_silence else _clamp((z_peak - config.relative_z_threshold / 2.0) / (2.0 * config.relative_z_threshold))
            prior_activity = bool(relative_energy >= 0.5 or (sudden_change >= config.sudden_change_threshold and peak_deviation >= config.peak_deviation_threshold))
            persistence = sum(history + [prior_activity]) / max(1, len(history) + 1)
            score = _clamp(.40 * relative_energy + .25 * sudden_change + .20 * persistence + .15 * peak_deviation)
            sudden_drop = is_silence and previous_rms is not None and previous_rms > config.silence_threshold_dbfs and db_change <= -10.0
            active = sudden_drop or (not is_silence and (
                relative_energy >= 0.65
                or (sudden_change >= config.sudden_change_threshold and peak_deviation >= config.peak_deviation_threshold)
                or (relative_energy >= 0.45 and persistence >= 0.4)
            ) and score * 100 >= config.minimum_event_score)
            feature = {
                "end_seconds": end,
                "relative_deviation_z": round(z_rms, 5),
                "relative_energy": relative_energy,
                "sudden_change": sudden_change,
                "peak_deviation": peak_deviation,
                "persistence": persistence,
                "audio_score": score,
                "is_silence": is_silence,
                "peak_offset_seconds": stats["peak_offset_seconds"],
            }
            opened = state.get("open_event")
            if active:
                if opened is not None and start - opened["last_active_end_seconds"] > config.merge_gap_seconds:
                    events.append(_finalize_event(opened, source_identity, config_hash))
                    opened = None
                if opened is None:
                    opened = _new_open_event(start, chunk_id, stats, feature)
                else:
                    _update_open_event(opened, chunk_id, stats, feature, start)
                state["open_event"] = opened
            elif opened is not None:
                if start - opened["last_active_end_seconds"] > config.merge_gap_seconds:
                    events.append(_finalize_event(opened, source_identity, config_hash))
                    state["open_event"] = None
                else:
                    opened["features"]["window_count"] += 1
                    opened["features"]["silent_windows"] += int(is_silence)
            state["previous_rms_dbfs"] = stats["rms_dbfs"]
            baseline.append([stats["rms_dbfs"], stats["peak_dbfs"]])
            if len(baseline) > baseline_limit:
                del baseline[:len(baseline) - baseline_limit]
            history.append(prior_activity)
            if len(history) > persistence_limit:
                del history[:len(history) - persistence_limit]
        if cursor != frame_count:
            raise AudioAnalysisError("WAV sample data ended before the declared frame count")
        if is_last and state.get("open_event") is not None:
            events.append(_finalize_event(state["open_event"], source_identity, config_hash))
            state["open_event"] = None
    finally:
        reader.close()
    if len(events) > config.max_events_per_chunk:
        raise AudioAnalysisError("Audio event count exceeds the per-chunk safety limit")
    for event in events:
        if not _valid_event(event, source_identity, source_duration):
            raise AudioAnalysisError("Generated audio event failed validation")
    return events, state, counts


def _valid_checkpoint(path: Path, expected: dict[str, Any], config: AudioAnalysisConfig, source_duration: float) -> dict[str, Any] | None:
    try:
        if not path.is_file() or path.stat().st_size <= 0 or path.stat().st_size > config.max_checkpoint_bytes:
            return None
        record = json.loads(path.read_text(encoding="utf-8"))
        if any(record.get(key) != value for key, value in expected.items()) or record.get("status") != "complete":
            return None
        state = record.get("next_state")
        if not _valid_state(state, config) or record.get("next_state_sha256") != _canonical_hash(state):
            return None
        events = record.get("events")
        if not isinstance(events, list) or any(not isinstance(event, dict) or not _valid_event(event, expected["source_identity"], source_duration) for event in events):
            return None
        return record
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return None


def _write_package(path: Path, *, job_id: str, source_identity: str, duration: float, config: AudioAnalysisConfig,
                   config_hash: str, checkpoint_paths: list[Path], chunk_statuses: list[dict[str, Any]],
                   warnings: list[dict[str, str]], max_bytes: int) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    event_count = 0
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write("{")
            header = {
                "schema_version": AUDIO_EVENT_SCHEMA_VERSION,
                "analysis_stage": "audio_analysis",
                "job_id": job_id,
                "source": {"identity": source_identity, "duration_seconds": duration},
                "analyzer": {"name": AUDIO_ANALYZER_NAME, "version": AUDIO_ANALYZER_VERSION, "config_sha256": config_hash, "configuration": config.as_dict()},
                "available_signals": ["audio"],
                "unavailable_signals": ["transcript", "visual"],
                "chunk_statuses": chunk_statuses,
            }
            for key, value in header.items():
                stream.write(json.dumps(key) + ":" + json.dumps(value, ensure_ascii=False, separators=(",", ":")) + ",")
            stream.write('"events":[')
            first = True
            for checkpoint in checkpoint_paths:
                try:
                    if not checkpoint.is_file() or checkpoint.stat().st_size > max_bytes:
                        continue
                    record = json.loads(checkpoint.read_text(encoding="utf-8"))
                    if not isinstance(record.get("events"), list):
                        continue
                    for event in record["events"]:
                        if not first:
                            stream.write(",")
                        stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
                        first = False
                        event_count += 1
                except (OSError, json.JSONDecodeError):
                    continue
            status = "partial" if warnings else ("no_meaningful_audio_events" if event_count == 0 else "complete")
            stream.write('],"status":' + json.dumps(status) + ',"analysis_warnings":')
            stream.write(json.dumps(warnings, ensure_ascii=False, separators=(",", ":")))
            stream.write("}")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise
    return event_count, status


def analyze_audio_job(job_dir: str | Path, *, config: AudioAnalysisConfig | None = None,
                      output_path: str | Path | None = None) -> dict[str, Any]:
    """Analyze validated mono PCM chunks sequentially with atomic resume."""
    config = config or AudioAnalysisConfig()
    job_dir = Path(job_dir).expanduser().resolve()
    try:
        manifest = read_manifest(job_dir / "job.json")
        source = manifest["source"]
        source_identity = source["fingerprint"]
        source_duration = float(source["duration_seconds"])
        job_id = manifest["job_id"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AudioAnalysisError(f"Cannot validate source job manifest: {exc}") from exc
    if not isinstance(source_identity, str) or not source_identity or not math.isfinite(source_duration) or source_duration <= 0:
        raise AudioAnalysisError("Source identity or duration is invalid")
    chunks = sorted((item for item in manifest.get("chunks", []) if item.get("status") == "complete"), key=lambda item: int(item["index"]))
    if not chunks:
        raise AudioAnalysisError("No completed audio chunks are listed in the source manifest")
    out_dir = job_dir / "highlights" / "audio-analysis"
    checkpoint_dir = out_dir / "chunks"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    output = Path(output_path).resolve() if output_path else out_dir / "audio-events-v1.json"
    try:
        output.relative_to(job_dir)
    except ValueError as exc:
        raise AudioAnalysisError("Audio event output must remain inside the job directory") from exc
    config_hash = _canonical_hash({"algorithm_version": AUDIO_ANALYZER_VERSION, "schema_version": AUDIO_EVENT_SCHEMA_VERSION, **config.as_dict()})
    state = _initial_state()
    warnings: list[dict[str, str]] = []
    chunk_statuses: list[dict[str, Any]] = []
    checkpoint_paths: list[Path] = []
    processed = reused = invalid = 0
    previous_end = 0.0
    seen_indices: set[int] = set()
    previous_index: int | None = None
    for position, chunk in enumerate(chunks):
        try:
            index = int(chunk["index"])
            start, end = float(chunk["start_seconds"]), float(chunk["end_seconds"])
        except (KeyError, TypeError, ValueError) as exc:
            raise AudioAnalysisError("Audio chunk offsets or index are invalid") from exc
        if index in seen_indices or start < 0 or end <= start or end > source_duration + 1e-3 or not math.isfinite(start + end):
            raise AudioAnalysisError("Audio chunk manifest contains invalid source ranges")
        seen_indices.add(index)
        chunk_id = f"chunk-{index:05d}"
        if (previous_index is None and index != 0) or (previous_index is not None and index != previous_index + 1):
            warnings.append({"chunk_id": chunk_id, "code": "audio_chunk_index_gap"})
            if state.get("open_event") is not None:
                warnings.append({"chunk_id": chunk_id, "code": "open_event_interrupted_by_audio_gap"})
            state = _initial_state()
        previous_index = index
        if position == 0 and start > 1e-3 or (position and start > previous_end + 1e-3):
            warnings.append({"chunk_id": chunk_id, "code": "audio_chunk_coverage_gap"})
            if state.get("open_event") is not None:
                warnings.append({"chunk_id": chunk_id, "code": "open_event_interrupted_by_audio_gap"})
            state = _initial_state()
        elif position and start < previous_end - 1e-3:
            raise AudioAnalysisError("Audio chunk manifest overlaps or is not chronological")
        previous_end = end
        candidate = Path(str(chunk.get("path", "")))
        path = candidate if candidate.is_absolute() else job_dir / candidate
        try:
            path = path.resolve(strict=True)
            path.relative_to(job_dir)
            digest = _sha256(path)
            if digest != chunk.get("sha256"):
                raise ValueError("audio_chunk_checksum_mismatch")
            if chunk.get("sample_rate") != EXPECTED_SAMPLE_RATE or chunk.get("channels") != 1 or chunk.get("codec") != "pcm_s16le":
                raise ValueError("audio_chunk_manifest_format_invalid")
            issue = None
        except (OSError, ValueError) as exc:
            digest = None
            issue = str(exc) if str(exc) in {"audio_chunk_checksum_mismatch", "audio_chunk_manifest_format_invalid"} else "audio_chunk_missing_or_path_invalid"
        checkpoint = checkpoint_dir / f"{chunk_id}.json"
        checkpoint_paths.append(checkpoint)
        input_state_hash = _canonical_hash(state)
        expected = {
            "schema_version": AUDIO_EVENT_SCHEMA_VERSION,
            "algorithm_version": AUDIO_ANALYZER_VERSION,
            "source_identity": source_identity,
            "source_duration_seconds": source_duration,
            "chunk_id": chunk_id,
            "chunk_start_seconds": start,
            "chunk_end_seconds": end,
            "audio_sha256": digest if digest is not None else chunk.get("sha256"),
            "config_sha256": config_hash,
            "input_state_sha256": input_state_hash,
        }
        if issue is not None:
            invalid += 1
            warnings.append({"chunk_id": chunk_id, "code": issue})
            if state.get("open_event") is not None:
                warnings.append({"chunk_id": chunk_id, "code": "open_event_interrupted_by_invalid_chunk"})
            state = _initial_state()
            _atomic_json(checkpoint, {**expected, "status": "invalid_input", "issue": issue, "events": [], "next_state": state, "next_state_sha256": _canonical_hash(state)})
            chunk_statuses.append({"chunk_id": chunk_id, "status": "invalid_input", "windows_processed": 0, "silent_windows": 0, "clipped_samples": 0, "events": 0})
            continue
        cached = _valid_checkpoint(checkpoint, expected, config, source_duration)
        if cached is not None:
            state = cached["next_state"]
            reused += 1
            chunk_statuses.append({"chunk_id": chunk_id, "status": "reused", **cached.get("metrics", {}), "events": len(cached["events"])})
            continue
        try:
            events, next_state, metrics = _process_chunk(
                path, chunk_id=chunk_id, chunk_start=start, chunk_end=end,
                source_identity=source_identity, source_duration=source_duration,
                state=state, config=config, config_hash=config_hash,
                is_last=position == len(chunks) - 1,
            )
        except AudioAnalysisError as exc:
            invalid += 1
            code = "audio_wav_invalid"
            warnings.append({"chunk_id": chunk_id, "code": code})
            if state.get("open_event") is not None:
                warnings.append({"chunk_id": chunk_id, "code": "open_event_interrupted_by_invalid_chunk"})
            state = _initial_state()
            _atomic_json(checkpoint, {**expected, "status": "invalid_input", "issue": code, "detail": str(exc)[:300], "events": [], "next_state": state, "next_state_sha256": _canonical_hash(state)})
            chunk_statuses.append({"chunk_id": chunk_id, "status": "invalid_input", "windows_processed": 0, "silent_windows": 0, "clipped_samples": 0, "events": 0})
            continue
        state = next_state
        processed += 1
        _atomic_json(checkpoint, {**expected, "status": "complete", "events": events, "next_state": state, "next_state_sha256": _canonical_hash(state), "metrics": metrics})
        chunk_statuses.append({"chunk_id": chunk_id, "status": "processed", **metrics, "events": len(events)})
    if previous_end < source_duration - 1e-3:
        warnings.append({"chunk_id": "", "code": "audio_chunk_coverage_gap"})
    event_count, status = _write_package(
        output, job_id=job_id, source_identity=source_identity, duration=source_duration,
        config=config, config_hash=config_hash, checkpoint_paths=checkpoint_paths,
        chunk_statuses=chunk_statuses, warnings=warnings, max_bytes=config.max_checkpoint_bytes,
    )
    return {
        "status": status,
        "job_id": job_id,
        "source_identity": source_identity,
        "source_duration_seconds": source_duration,
        "processed_chunks": processed,
        "reused_chunks": reused,
        "invalid_chunks": invalid,
        "event_count": event_count,
        "output_path": str(output),
        "analysis_warnings": warnings,
    }

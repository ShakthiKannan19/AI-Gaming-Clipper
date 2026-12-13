"""Sparse, sequential visual activity events from local video sources.

This stage measures image change only. It does not identify gameplay meaning,
objects, people, or emotions. Frames are decoded through the project's existing
PyAV/FFmpeg stack and only selected grayscale thumbnails are retained.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import statistics
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterator

from ..audio.extract import _sha256
from ..jobs.manifest import read_manifest

VISUAL_EVENT_SCHEMA_VERSION = "1.0"
VISUAL_ANALYZER_NAME = "sparse-visual-activity"
VISUAL_ANALYZER_VERSION = "0.1.2"
MAX_CHECKPOINT_BYTES = 32 * 1024 * 1024
MAX_EVENTS_PER_CHUNK = 20_000


class VisualAnalysisError(RuntimeError):
    """Invalid visual analysis input or decoder failure."""


@dataclass(frozen=True)
class VisualAnalysisConfig:
    sample_fps: float = 2.0
    width: int = 160
    height: int = 90
    chunk_seconds: int = 300
    baseline_samples: int = 40
    minimum_motion: float = 0.018
    scene_change_threshold: float = 0.32
    brightness_change_threshold: float = 0.20
    merge_gap_seconds: float = 0.75
    minimum_event_score: float = 28.0
    open_timeout_seconds: float = 20.0
    read_timeout_seconds: float = 60.0
    chunk_timeout_seconds: float = 1800.0
    max_checkpoint_bytes: int = MAX_CHECKPOINT_BYTES
    max_events_per_chunk: int = MAX_EVENTS_PER_CHUNK

    def __post_init__(self) -> None:
        if not math.isfinite(self.sample_fps) or not 0.1 <= self.sample_fps <= 10:
            raise ValueError("sample_fps must be finite and within 0.1..10")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (self.width, self.height, self.chunk_seconds, self.baseline_samples, self.max_checkpoint_bytes, self.max_events_per_chunk)):
            raise ValueError("visual dimensions and limits must be integers")
        if not (16 <= self.width <= 640 and 16 <= self.height <= 360 and self.chunk_seconds > 0 and self.baseline_samples >= 3):
            raise ValueError("invalid visual dimensions, chunk size, or baseline length")
        for name in ("minimum_motion", "scene_change_threshold", "brightness_change_threshold", "merge_gap_seconds", "minimum_event_score", "open_timeout_seconds", "read_timeout_seconds", "chunk_timeout_seconds"):
            value = getattr(self, name)
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")
        if not 0 <= self.minimum_event_score <= 100 or self.scene_change_threshold > 1 or self.brightness_change_threshold > 1:
            raise ValueError("visual thresholds are out of range")
        if min(self.open_timeout_seconds, self.read_timeout_seconds, self.chunk_timeout_seconds) <= 0:
            raise ValueError("decoder timeouts must be positive")
        if self.max_checkpoint_bytes < 1024 or self.max_events_per_chunk < 1:
            raise ValueError("checkpoint and event limits must be positive")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _canonical_hash(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


def _empty_state() -> dict[str, Any]:
    return {"baseline": [], "previous_frame_hex": None, "previous_timestamp": None,
            "previous_brightness": None, "open_event": None, "recent_activity": [], "sample_count": 0,
            "static_sample_count": 0, "black_sample_count": 0}


def _gray_bytes(frame: Any, width: int, height: int) -> bytes:
    scaled = frame.reformat(width=width, height=height, format="gray")
    plane = scaled.planes[0]
    data = bytes(plane)
    stride = int(plane.line_size)
    if stride < width or len(data) < stride * height:
        raise VisualAnalysisError("FFmpeg returned an invalid grayscale frame plane")
    return b"".join(data[row * stride:row * stride + width] for row in range(height))


def _decode_samples(source: Path, start: float, end: float, config: VisualAnalysisConfig) -> Iterator[tuple[float, bytes]]:
    """Yield selected frames with original presentation timestamps, one at a time."""
    try:
        import av
        container = av.open(str(source), mode="r", timeout=(config.open_timeout_seconds, config.read_timeout_seconds))
    except Exception as exc:
        raise VisualAnalysisError(f"Could not open video with FFmpeg/PyAV: {exc}") from exc
    try:
        stream = next((item for item in container.streams if item.type == "video"), None)
        if stream is None or stream.time_base is None:
            raise VisualAnalysisError("Video has no timestamped video stream")
        stream.thread_type = "NONE"
        stream.codec_context.thread_count = 1
        stream_origin = (float(stream.start_time * stream.time_base) if stream.start_time is not None else
                         float(getattr(container, "start_time", 0) or 0) / 1_000_000.0)
        if start > 0:
            try:
                container.seek(max(0, int((stream_origin + start) / float(stream.time_base))), stream=stream, backward=True, any_frame=False)
            except Exception as exc:
                raise VisualAnalysisError(f"FFmpeg seek failed at {start:.3f}s: {exc}") from exc
        interval = 1.0 / config.sample_fps
        next_target = math.ceil((start - 1e-9) / interval) * interval
        started = time.monotonic()
        for frame in container.decode(stream):
            if time.monotonic() - started > config.chunk_timeout_seconds:
                raise VisualAnalysisError(f"Video decode chunk timed out ({config.chunk_timeout_seconds}s)")
            if frame.pts is None or frame.time_base is None:
                continue
            timestamp = float(frame.pts * frame.time_base) - stream_origin
            # Decode begins at a preceding keyframe after seek; discard overlap.
            if timestamp + 1e-7 < start:
                continue
            if timestamp >= end - 1e-7:
                break
            if timestamp + 1e-7 < next_target:
                continue
            yield timestamp, _gray_bytes(frame, config.width, config.height)
            # A long VFR gap yields one frame only; do not duplicate it across slots.
            next_target = (math.floor((timestamp + 1e-7) / interval) + 1) * interval
    except VisualAnalysisError:
        raise
    except Exception as exc:
        raise VisualAnalysisError(f"FFmpeg video decode failed: {exc}") from exc
    finally:
        container.close()


def _frame_features(previous: bytes | None, current: bytes, width: int, height: int) -> tuple[float, float, float, int]:
    count = width * height
    brightness = sum(current) / (255.0 * count)
    black = int(brightness <= 0.012)
    if previous is None:
        return 0.0, brightness, 0.0, black
    total = changed = 0
    for left, right in zip(previous, current):
        delta = abs(left - right)
        total += delta
        changed += delta >= 48
    motion = total / (255.0 * count)
    changed_fraction = changed / count
    return motion, brightness, changed_fraction, black


def _feature_event(state: dict[str, Any], timestamp: float, frame: bytes, *, chunk_id: str,
                   source_identity: str, duration: float, config: VisualAnalysisConfig) -> None:
    previous = bytes.fromhex(state["previous_frame_hex"]) if state.get("previous_frame_hex") else None
    motion, brightness, changed_fraction, black = _frame_features(previous, frame, config.width, config.height)
    previous_brightness = state.get("previous_brightness")
    brightness_delta = abs(brightness - previous_brightness) if previous_brightness is not None else 0.0
    baseline = state["baseline"]
    median = statistics.median(baseline) if baseline else 0.0
    mad = statistics.median(abs(value - median) for value in baseline) if baseline else 0.0
    adaptive_threshold = max(config.minimum_motion, median + max(0.008, 3.0 * 1.4826 * mad))
    novelty = min(1.0, max(0.0, (motion - median) / max(0.08, 4.0 * 1.4826 * mad + 0.04)))
    scene = changed_fraction >= config.scene_change_threshold
    bright_change = brightness_delta >= config.brightness_change_threshold
    moving = motion >= adaptive_threshold
    state["sample_count"] += 1
    state["black_sample_count"] += black
    if motion <= 0.0015 and brightness_delta <= 0.015:
        state["static_sample_count"] += 1
    active = moving or scene or bright_change
    history = state["recent_activity"]
    history.append(1 if active else 0)
    if len(history) > 6:
        del history[0]
    persistence = sum(history) / len(history)
    score = min(100.0, 100.0 * (0.42 * min(1.0, motion / 0.24) + 0.28 * novelty +
                                0.18 * min(1.0, brightness_delta / 0.6) + 0.12 * persistence))
    if active and score >= config.minimum_event_score:
        reasons = []
        if moving:
            reasons.append({"code": "motion_above_adaptive_baseline", "value": round(motion, 6)})
        if scene:
            reasons.append({"code": "large_frame_change_candidate", "value": round(changed_fraction, 6)})
        if bright_change:
            reasons.append({"code": "brightness_transition_candidate", "value": round(brightness_delta, 6)})
        if persistence >= 0.5:
            reasons.append({"code": "activity_persisted_across_samples", "value": round(persistence, 4)})
        start = state["previous_timestamp"] if state["previous_timestamp"] is not None else timestamp
        opened = state.get("open_event")
        if opened and timestamp - opened["end_seconds"] <= config.merge_gap_seconds + 1.0 / config.sample_fps:
            opened["end_seconds"] = min(duration, timestamp)
            opened["peak_timestamp_seconds"] = timestamp if score > opened["features"]["peak_score"] else opened["peak_timestamp_seconds"]
            opened["features"]["peak_score"] = max(score, opened["features"]["peak_score"])
            opened["features"]["max_motion_intensity"] = max(motion, opened["features"]["max_motion_intensity"])
            opened["features"]["max_changed_fraction"] = max(changed_fraction, opened["features"]["max_changed_fraction"])
            opened["features"]["max_brightness_delta"] = max(brightness_delta, opened["features"]["max_brightness_delta"])
            opened["features"]["max_adaptive_novelty"] = max(novelty, opened["features"]["max_adaptive_novelty"])
            opened["features"]["active_samples"] += 1
            opened["selection_reasons"] = list({r["code"]: r for r in opened["selection_reasons"] + reasons}.values())
            if chunk_id not in opened["chunk_ids"]:
                opened["chunk_ids"].append(chunk_id)
        else:
            _finalize_open(state, source_identity, config)
            category = "scene_change_candidate" if scene else "brightness_transition" if bright_change else "visual_activity_burst"
            state["open_event"] = {
                "start_seconds": max(0.0, start), "end_seconds": min(duration, timestamp),
                "peak_timestamp_seconds": timestamp,
                "category": category,
                "features": {"peak_score": score, "max_motion_intensity": motion,
                             "max_changed_fraction": changed_fraction, "max_brightness_delta": brightness_delta,
                             "max_adaptive_novelty": novelty, "persistence": persistence, "active_samples": 1},
                "selection_reasons": reasons,
                "quality_warnings": (["isolated_frame_change_is_not_semantic_evidence"] if scene else []) +
                                    (["black_frame_or_fade_transition"] if black else []) +
                                    (["brief_flash_candidate"] if bright_change else []),
                "chunk_ids": [chunk_id],
            }
    else:
        opened = state.get("open_event")
        if opened and state["previous_timestamp"] is not None and timestamp - opened["end_seconds"] > config.merge_gap_seconds + 1.0 / config.sample_fps:
            _finalize_open(state, source_identity, config)
    baseline.append(motion)
    if len(baseline) > config.baseline_samples:
        del baseline[0]
    state["previous_frame_hex"] = frame.hex()
    state["previous_timestamp"] = timestamp
    state["previous_brightness"] = brightness


def _finalize_open(state: dict[str, Any], source_identity: str, config: VisualAnalysisConfig) -> None:
    event = state.get("open_event")
    if event is None:
        return
    features = event["features"]
    duration = max(0.0, event["end_seconds"] - event["start_seconds"])
    if features["active_samples"] >= 3 and duration >= 1.0:
        event["category"] = "sustained_visual_activity"
    score = round(min(100.0, features["peak_score"] * (0.85 + 0.15 * min(1.0, features["active_samples"] / 4))), 1)
    brief_flash_only = "brief_flash_candidate" in event["quality_warnings"] and features["active_samples"] <= 2
    strength = "weak" if brief_flash_only else "strong" if features["active_samples"] >= 5 and score >= 65 else "moderate" if features["active_samples"] >= 2 and score >= 42 else "weak"
    if score < config.minimum_event_score:
        state["open_event"] = None
        return
    identity_payload = f"{source_identity}:{event['start_seconds']:.3f}:{event['end_seconds']:.3f}:{event['category']}"
    event.update({"event_id": hashlib.sha256(identity_payload.encode()).hexdigest()[:20],
                  "source_identity": source_identity,
                  "start_seconds": round(max(0.0, event["start_seconds"]), 3),
                  "end_seconds": round(max(0.0, event["end_seconds"]), 3),
                  "peak_timestamp_seconds": round(event["peak_timestamp_seconds"], 3),
                  "visual_score": score, "evidence_strength": strength,
                  "available_signals": ["visual"], "unavailable_signals": ["transcript", "audio"]})
    event["features"].pop("peak_score", None)
    state.setdefault("completed_events", []).append(event)
    state["open_event"] = None


def _checkpoint_valid(path: Path, expected: dict[str, Any], config: VisualAnalysisConfig) -> dict[str, Any] | None:
    try:
        if not path.is_file() or path.stat().st_size > config.max_checkpoint_bytes:
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        state = value.get("next_state")
        if any(value.get(key) != item for key, item in expected.items()):
            return None
        if value.get("status") != "complete" or not isinstance(state, dict) or value.get("next_state_sha256") != _canonical_hash(state):
            return None
        if not isinstance(value.get("events"), list) or not _valid_state(state, config):
            return None
        return value
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return None


def _valid_state(state: dict[str, Any], config: VisualAnalysisConfig) -> bool:
    if not isinstance(state.get("baseline"), list) or len(state["baseline"]) > config.baseline_samples:
        return False
    frame = state.get("previous_frame_hex")
    if frame is not None:
        if not isinstance(frame, str) or len(frame) != config.width * config.height * 2:
            return False
        try:
            bytes.fromhex(frame)
        except ValueError:
            return False
    return (isinstance(state.get("recent_activity"), list) and len(state["recent_activity"]) <= 6
            and (state.get("previous_brightness") is None or isinstance(state.get("previous_brightness"), (int, float)))
            and isinstance(state.get("sample_count"), int))


def _write_package(path: Path, *, job_id: str, source_identity: str, source_sha256: str,
                   duration: float, config: VisualAnalysisConfig, config_hash: str,
                   checkpoint_paths: list[Path], chunk_statuses: list[dict[str, Any]], warnings: list[dict[str, str]],
                   max_bytes: int) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    count = 0
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            header = {"schema_version": VISUAL_EVENT_SCHEMA_VERSION, "analysis_stage": "visual_analysis",
                      "job_id": job_id, "source": {"identity": source_identity, "sha256": source_sha256, "duration_seconds": duration},
                      "analyzer": {"name": VISUAL_ANALYZER_NAME, "version": VISUAL_ANALYZER_VERSION,
                                   "config_sha256": config_hash, "configuration": config.as_dict()},
                      "available_signals": ["visual"], "unavailable_signals": ["transcript", "audio"],
                      "chunk_statuses": chunk_statuses}
            stream.write(json.dumps(header, ensure_ascii=False, separators=(",", ":"))[:-1] + ',"events":[')
            first = True
            for checkpoint in checkpoint_paths:
                try:
                    if not checkpoint.is_file() or checkpoint.stat().st_size > max_bytes:
                        continue
                    record = json.loads(checkpoint.read_text(encoding="utf-8"))
                    events = record.get("events", [])
                    if not isinstance(events, list):
                        continue
                    for event in events:
                        if not first:
                            stream.write(",")
                        stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
                        first = False
                        count += 1
                except (OSError, json.JSONDecodeError):
                    continue
            status = "partial" if warnings else "no_meaningful_visual_events" if count == 0 else "complete"
            stream.write('],"status":' + json.dumps(status) + ',"analysis_warnings":' +
                         json.dumps(warnings, ensure_ascii=False, separators=(",", ":")) + "}")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise
    return count, status


def analyze_visual_job(job_dir: str | Path, *, config: VisualAnalysisConfig | None = None,
                       output_path: str | Path | None = None) -> dict[str, Any]:
    """Analyze local source video in bounded sequential time chunks with resume."""
    config = config or VisualAnalysisConfig()
    job_dir = Path(job_dir).expanduser().resolve()
    try:
        manifest = read_manifest(job_dir / "job.json")
        source_info = manifest["source"]
        source_identity = source_info["fingerprint"]
        source_duration = float(source_info["duration_seconds"])
        source = Path(source_info["path"]).resolve()
        job_id = manifest["job_id"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise VisualAnalysisError(f"Cannot validate source job manifest: {exc}") from exc
    if not isinstance(source_identity, str) or not source_identity or not math.isfinite(source_duration) or source_duration <= 0:
        raise VisualAnalysisError("Source identity or duration is invalid")
    if not source.is_file():
        raise VisualAnalysisError(f"Source video is missing: {source}")
    try:
        source_sha256 = _sha256(source)
    except OSError as exc:
        raise VisualAnalysisError(f"Cannot checksum source video: {exc}") from exc
    out_dir = job_dir / "highlights" / "visual-analysis"
    checkpoint_dir = out_dir / "chunks"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    output = Path(output_path).resolve() if output_path else out_dir / "visual-events-v1.json"
    try:
        output.relative_to(job_dir)
    except ValueError as exc:
        raise VisualAnalysisError("Visual event output must remain inside the job directory") from exc
    config_hash = _canonical_hash({"algorithm_version": VISUAL_ANALYZER_VERSION,
                                   "schema_version": VISUAL_EVENT_SCHEMA_VERSION, **config.as_dict()})
    ranges = [(float(start), min(source_duration, float(start + config.chunk_seconds)))
              for start in range(0, math.ceil(source_duration), config.chunk_seconds)]
    state = _empty_state()
    statuses: list[dict[str, Any]] = []
    paths: list[Path] = []
    warnings: list[dict[str, str]] = []
    processed = reused = sampled = 0
    for index, (start, end) in enumerate(ranges):
        checkpoint = checkpoint_dir / f"chunk-{index:05d}.json"
        paths.append(checkpoint)
        chunk_id = f"chunk-{index:05d}"
        expected = {"schema_version": VISUAL_EVENT_SCHEMA_VERSION, "source_identity": source_identity,
                    "source_sha256": source_sha256, "config_sha256": config_hash,
                    "algorithm_version": VISUAL_ANALYZER_VERSION, "chunk_id": chunk_id,
                    "start_seconds": start, "end_seconds": end,
                    "input_state_sha256": _canonical_hash(state)}
        cached = _checkpoint_valid(checkpoint, expected, config)
        if cached is not None:
            state = cached["next_state"]
            reused += 1
            sampled += int(cached.get("metrics", {}).get("frames_sampled", 0))
            statuses.append({"chunk_id": chunk_id, "status": "reused", **cached.get("metrics", {}), "events": len(cached["events"])})
            continue
        state["completed_events"] = []
        before = int(state["sample_count"])
        try:
            for timestamp, frame in _decode_samples(source, start, end, config):
                _feature_event(state, timestamp, frame, chunk_id=chunk_id, source_identity=source_identity,
                               duration=source_duration, config=config)
            if index == len(ranges) - 1:
                _finalize_open(state, source_identity, config)
            events = state.pop("completed_events", [])
            if len(events) > config.max_events_per_chunk:
                raise VisualAnalysisError("Visual event count exceeds configured per-chunk safety limit")
            frames = int(state["sample_count"]) - before
            metrics = {"frames_sampled": frames, "actual_sampling_fps": round(frames / max(1e-9, end - start), 5),
                       "static_samples": state["static_sample_count"], "black_samples": state["black_sample_count"]}
            state["completed_events"] = []
            _atomic_json(checkpoint, {**expected, "status": "complete", "events": events,
                                      "next_state": state, "next_state_sha256": _canonical_hash(state), "metrics": metrics})
            processed += 1
            sampled += frames
            statuses.append({"chunk_id": chunk_id, "status": "processed", **metrics, "events": len(events)})
        except KeyboardInterrupt:
            raise
        except VisualAnalysisError as exc:
            state = _empty_state()
            issue = "visual_decoder_failure"
            warnings.append({"chunk_id": chunk_id, "code": issue})
            _atomic_json(checkpoint, {**expected, "status": "invalid_input", "issue": issue,
                                      "detail": str(exc)[:300], "events": [], "next_state": state,
                                      "next_state_sha256": _canonical_hash(state), "metrics": {"frames_sampled": 0}})
            statuses.append({"chunk_id": chunk_id, "status": "invalid_input", "frames_sampled": 0, "events": 0})
    try:
        if _sha256(source) != source_sha256:
            raise VisualAnalysisError("Source video changed during visual analysis; generated event package was not updated")
    except OSError as exc:
        raise VisualAnalysisError(f"Cannot revalidate source video after analysis: {exc}") from exc
    count, status = _write_package(output, job_id=job_id, source_identity=source_identity,
                                   source_sha256=source_sha256, duration=source_duration,
                                   config=config, config_hash=config_hash, checkpoint_paths=paths,
                                   chunk_statuses=statuses, warnings=warnings, max_bytes=config.max_checkpoint_bytes)
    return {"status": status, "job_id": job_id, "source_identity": source_identity,
            "source_sha256": source_sha256, "source_duration_seconds": source_duration,
            "processed_chunks": processed, "reused_chunks": reused, "invalid_chunks": len(warnings),
            "frames_sampled": sampled, "actual_sampling_fps": round(sampled / source_duration, 5),
            "event_count": count, "output_path": str(output), "analysis_warnings": warnings}

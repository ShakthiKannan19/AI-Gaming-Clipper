"""Bounded, resumable Faster Whisper transcription of verified audio chunks."""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
import wave
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping

from ..jobs.manifest import read_manifest, write_manifest
from ..audio.extract import _sha256

TRANSCRIPT_SCHEMA_VERSION = "1.0"
DEFAULT_MODEL = "Systran/faster-whisper-small"
DEFAULT_MODEL_REVISION = "536b0662742c02347bc0e980a01041f333bce120"
DEFAULT_MODEL_CACHE = Path.home() / ".cache" / "ai-gaming-clipper" / "models"


class TranscriptionError(RuntimeError):
    """Invalid audio, configuration, model setup, or ASR output."""


@dataclass(frozen=True)
class TranscriptionConfig:
    model_name: str = DEFAULT_MODEL
    model_revision: str = DEFAULT_MODEL_REVISION
    language: str = "en"
    task: str = "transcribe"
    device: str = "cpu"
    compute_type: str = "int8"
    cpu_threads: int = 4
    num_workers: int = 1
    word_timestamps: bool = True
    vad_filter: bool = True
    vad_parameters: Mapping[str, Any] = field(
        default_factory=lambda: {"min_silence_duration_ms": 500}
    )

    def __post_init__(self) -> None:
        if not self.model_name.strip() or not self.model_revision.strip():
            raise ValueError("Model name and revision must be nonempty")
        if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]+)?", self.language):
            raise ValueError("Language must be a Whisper language code such as 'en'")
        if self.task != "transcribe":
            raise ValueError("Only task='transcribe' is supported; translation is disabled")
        if self.device != "cpu" or self.compute_type != "int8":
            raise ValueError("This phase supports CPU device with INT8 compute only")
        if self.cpu_threads < 1 or self.num_workers != 1:
            raise ValueError("cpu_threads must be positive and num_workers must equal 1")
        if not isinstance(self.word_timestamps, bool) or not isinstance(self.vad_filter, bool):
            raise ValueError("word_timestamps and vad_filter must be booleans")
        try:
            json.dumps(dict(self.vad_parameters), sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("VAD parameters must be finite JSON-compatible values") from exc

    def as_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["vad_parameters"] = dict(self.vad_parameters)
        return result


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    write_manifest(path, value)


def _validate_audio_chunk(path: Path, expected_seconds: float) -> None:
    if not path.is_file() or path.stat().st_size < 44:
        raise TranscriptionError(f"Audio chunk is missing or empty: {path}")
    try:
        with wave.open(str(path), "rb") as audio:
            if (audio.getnchannels(), audio.getframerate(), audio.getsampwidth()) != (1, 16000, 2):
                raise TranscriptionError(f"Invalid audio chunk format (expected mono 16 kHz PCM16): {path}")
            actual_seconds = audio.getnframes() / audio.getframerate()
    except (wave.Error, EOFError, OSError) as exc:
        raise TranscriptionError(f"Invalid WAV audio chunk {path}: {exc}") from exc
    if actual_seconds <= 0 or abs(actual_seconds - expected_seconds) > 1.0:
        raise TranscriptionError(
            f"Invalid audio chunk duration for {path}: expected about {expected_seconds:.3f}s, got {actual_seconds:.3f}s"
        )


def _field(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(key, default)
    return getattr(item, key, default)


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TranscriptionError(f"ASR returned a nonnumeric {label}")
    number = float(value)
    if not math.isfinite(number):
        raise TranscriptionError(f"ASR returned a non-finite {label}")
    return number


def _metric(segment: Any, name: str) -> float | None:
    value = _field(segment, name)
    return None if value is None else _number(value, name)


def _convert_segments(
    raw_segments: Iterable[Any], *, chunk_id: str, chunk_index: int,
    chunk_start: float, chunk_end: float, source_duration: float,
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    previous_start = -1.0
    for local_index, raw in enumerate(raw_segments):
        text = _field(raw, "text")
        if not isinstance(text, str):
            raise TranscriptionError("ASR returned a segment without text")
        relative_start = _number(_field(raw, "start"), "segment start")
        relative_end = _number(_field(raw, "end"), "segment end")
        local_duration = chunk_end - chunk_start
        if relative_start < 0 or relative_end < relative_start or relative_end > local_duration + 1e-3:
            raise TranscriptionError(
                f"ASR segment has invalid chunk-relative range {relative_start:.3f}..{relative_end:.3f}"
            )
        start = chunk_start + relative_start
        end = chunk_start + relative_end
        if start < 0 or end > source_duration + 1e-3 or start < previous_start:
            raise TranscriptionError("ASR timestamps are out of source bounds or not chronological")
        previous_start = start
        raw_words = _field(raw, "words")
        words: list[dict[str, Any]] | None = None
        if raw_words:
            words = []
            word_previous = start
            for word in raw_words:
                word_text = _field(word, "word")
                if not isinstance(word_text, str):
                    raise TranscriptionError("ASR returned a word without text")
                word_start = chunk_start + _number(_field(word, "start"), "word start")
                word_end = chunk_start + _number(_field(word, "end"), "word end")
                if word_start < start - 1e-3 or word_end < word_start or word_end > end + 1e-3:
                    raise TranscriptionError("ASR word timestamps fall outside their segment")
                if word_start < word_previous:
                    raise TranscriptionError("ASR word timestamps are not chronological")
                word_previous = word_start
                probability = _field(word, "probability")
                words.append({
                    "start_seconds": word_start,
                    "end_seconds": word_end,
                    "text": word_text,
                    "probability": None if probability is None else _number(probability, "word probability"),
                })
        output.append({
            "segment_id": f"{chunk_id}-s{local_index:06d}",
            "start_seconds": start,
            "end_seconds": end,
            "text": text,
            "words": words,
            "metrics": {
                "avg_logprob": _metric(raw, "avg_logprob"),
                "no_speech_prob": _metric(raw, "no_speech_prob"),
                "compression_ratio": _metric(raw, "compression_ratio"),
            },
        })
    return output


def _validate_transcript_document(document: dict[str, Any]) -> None:
    """Validate the stable v1 transcript contract before committing a checkpoint."""
    required = {
        "schema_version", "job_id", "source", "model", "configuration",
        "chunk", "processing", "segments",
    }
    if set(document) != required or document.get("schema_version") != TRANSCRIPT_SCHEMA_VERSION:
        raise TranscriptionError("Transcript document does not match schema version 1.0")
    if not isinstance(document["job_id"], str) or not document["job_id"] or not isinstance(document["segments"], list):
        raise TranscriptionError("Transcript job_id or segments has an invalid type")
    source = document["source"]
    model = document["model"]
    configuration = document["configuration"]
    chunk = document["chunk"]
    processing = document["processing"]
    if not isinstance(source, dict) or set(source) != {"identity", "duration_seconds"} or not isinstance(source["identity"], str) or not source["identity"]:
        raise TranscriptionError("Transcript source metadata is invalid")
    source_duration = _number(source["duration_seconds"], "source duration")
    if source_duration <= 0:
        raise TranscriptionError("Transcript source duration must be positive")
    if not isinstance(model, dict) or set(model) != {"name", "revision", "package", "package_version"} or any(not isinstance(model[k], str) or not model[k] for k in model):
        raise TranscriptionError("Transcript model metadata is invalid")
    if not isinstance(configuration, dict) or set(configuration) != set(TranscriptionConfig().as_dict()):
        raise TranscriptionError("Transcript transcription configuration is invalid")
    if not isinstance(chunk, dict) or set(chunk) != {"chunk_id", "start_seconds", "end_seconds", "audio_sha256"} or not isinstance(chunk.get("chunk_id"), str):
        raise TranscriptionError("Transcript chunk metadata is invalid")
    chunk_start = _number(chunk["start_seconds"], "chunk start")
    chunk_end = _number(chunk["end_seconds"], "chunk end")
    if not re.fullmatch(r"chunk-[0-9]{5}", chunk["chunk_id"]) or chunk_start < 0 or chunk_end <= chunk_start or chunk_end > source_duration + 1e-3 or not re.fullmatch(r"[0-9a-f]{64}", str(chunk["audio_sha256"])):
        raise TranscriptionError("Transcript chunk range or checksum is invalid")
    if not isinstance(processing, dict) or set(processing) != {"status", "completed_at", "language", "language_probability", "duration_after_vad_seconds"} or processing.get("status") != "complete":
        raise TranscriptionError("Transcript processing metadata is invalid")
    try:
        datetime.fromisoformat(processing["completed_at"])
    except (TypeError, ValueError, KeyError) as exc:
        raise TranscriptionError("Transcript completion time is invalid") from exc
    if processing["language"] is not None and not isinstance(processing["language"], str):
        raise TranscriptionError("Transcript language metadata is invalid")
    for key, lower, upper in (("language_probability", 0.0, 1.0), ("duration_after_vad_seconds", 0.0, source_duration)):
        value = processing[key]
        if value is not None and not lower <= _number(value, key) <= upper:
            raise TranscriptionError(f"Transcript {key} is out of range")
    last_start = -1.0
    ids: set[str] = set()
    for segment in document["segments"]:
        if not isinstance(segment, dict) or set(segment) != {"segment_id", "start_seconds", "end_seconds", "text", "words", "metrics"}:
            raise TranscriptionError("Transcript segment must be an object")
        segment_id = segment.get("segment_id")
        start, end = segment.get("start_seconds"), segment.get("end_seconds")
        if not isinstance(segment_id, str) or not segment_id or segment_id in ids:
            raise TranscriptionError("Transcript segment IDs must be unique strings")
        start = _number(start, "segment start")
        end = _number(end, "segment end")
        if start < chunk_start - 1e-3 or end < start or end > chunk_end + 1e-3 or end > source_duration + 1e-3 or start < last_start:
            raise TranscriptionError("Transcript segment timestamps are invalid")
        if not isinstance(segment.get("text"), str) or not isinstance(segment.get("metrics"), dict):
            raise TranscriptionError("Transcript text or metrics is invalid")
        metrics = segment["metrics"]
        if set(metrics) != {"avg_logprob", "no_speech_prob", "compression_ratio"}:
            raise TranscriptionError("Transcript confidence metrics are invalid")
        for metric, lower, upper in (("avg_logprob", None, None), ("no_speech_prob", 0.0, 1.0), ("compression_ratio", 0.0, None)):
            value = metrics[metric]
            if value is not None:
                numeric = _number(value, metric)
                if (lower is not None and numeric < lower) or (upper is not None and numeric > upper):
                    raise TranscriptionError(f"Transcript metric {metric} is out of range")
        words = segment["words"]
        if words is not None:
            if not isinstance(words, list):
                raise TranscriptionError("Transcript words must be an array or null")
            previous_word = float(start)
            for word in words:
                if not isinstance(word, dict) or set(word) != {"start_seconds", "end_seconds", "text", "probability"} or not isinstance(word["text"], str):
                    raise TranscriptionError("Transcript word data is invalid")
                word_start = _number(word["start_seconds"], "word start")
                word_end = _number(word["end_seconds"], "word end")
                if word_start < start - 1e-3 or word_end < word_start or word_end > end + 1e-3 or word_start < previous_word:
                    raise TranscriptionError("Transcript word timestamps are invalid")
                previous_word = word_start
                if word["probability"] is not None and not 0 <= _number(word["probability"], "word probability") <= 1:
                    raise TranscriptionError("Transcript word probability is invalid")
        ids.add(segment_id)
        last_start = float(start)


def _load_model(config: TranscriptionConfig, cache_dir: Path) -> Any:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise TranscriptionError("Faster Whisper is unavailable; install the project-pinned dependencies with uv") from exc
    try:
        return WhisperModel(
            config.model_name,
            device=config.device,
            compute_type=config.compute_type,
            cpu_threads=config.cpu_threads,
            num_workers=config.num_workers,
            download_root=str(cache_dir),
            revision=config.model_revision,
        )
    except Exception as exc:
        raise TranscriptionError(f"Could not initialize Faster Whisper model {config.model_name}: {exc}") from exc


def _valid_checkpoint(
    checkpoint: dict[str, Any] | None, *, path: Path, expected: dict[str, Any], digest: str,
) -> bool:
    if not checkpoint or checkpoint.get("status") != "complete" or not path.is_file():
        return False
    if checkpoint.get("document_sha256") != _sha256(path):
        return False
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        _validate_transcript_document(document)
    except (OSError, json.JSONDecodeError, TranscriptionError):
        return False
    return all(document.get(key) == value for key, value in expected.items()) and checkpoint.get("audio_sha256") == digest


def transcribe_job(
    job_dir: str | Path,
    *,
    config: TranscriptionConfig | None = None,
    model_loader: Callable[[TranscriptionConfig, Path], Any] | None = None,
    model_cache: str | Path = DEFAULT_MODEL_CACHE,
) -> dict[str, Any]:
    """Transcribe verified chunks in order, committing one atomic JSON per chunk."""
    config = config or TranscriptionConfig()
    job_dir = Path(job_dir).resolve()
    manifest_path = job_dir / "job.json"
    manifest = read_manifest(manifest_path)
    source = manifest.get("source", {})
    source_identity = source.get("fingerprint")
    try:
        source_duration = float(source["duration_seconds"])
    except (KeyError, TypeError, ValueError) as exc:
        raise TranscriptionError("Job manifest has no valid source duration") from exc
    if not source_identity or source_duration <= 0:
        raise TranscriptionError("Job manifest has no valid source identity or duration")
    chunks = sorted(
        (item for item in manifest.get("chunks", []) if item.get("status") == "complete"),
        key=lambda item: int(item["index"]),
    )
    if not chunks:
        raise TranscriptionError("No completed audio chunks are available")
    chunk_ids: set[str] = set()
    prepared: list[tuple[dict[str, Any], Path, str, dict[str, Any]]] = []
    config_dict = config.as_dict()
    config_hash = _canonical_hash(config_dict)
    try:
        package_version = version("faster-whisper")
    except PackageNotFoundError:
        package_version = "unavailable"
    model_record = {
        "name": config.model_name,
        "revision": config.model_revision,
        "package": "faster-whisper",
        "package_version": package_version,
    }
    for item in chunks:
        index = int(item["index"])
        chunk_id = f"chunk-{index:05d}"
        if chunk_id in chunk_ids:
            raise TranscriptionError(f"Duplicate audio chunk index: {index}")
        chunk_ids.add(chunk_id)
        try:
            start, end = float(item["start_seconds"]), float(item["end_seconds"])
            audio_path = Path(item["path"]).resolve()
        except (KeyError, TypeError, ValueError) as exc:
            raise TranscriptionError(f"Audio chunk metadata is invalid: {item!r}") from exc
        if start < 0 or end <= start or end > source_duration + 1e-3:
            raise TranscriptionError(f"Audio chunk {chunk_id} has invalid source offsets")
        _validate_audio_chunk(audio_path, end - start)
        digest = _sha256(audio_path)
        if digest != item.get("sha256"):
            raise TranscriptionError(f"Audio chunk checksum mismatch: {chunk_id}")
        transcript_path = job_dir / "transcripts" / f"{chunk_id}.json"
        expected = {
            "job_id": manifest["job_id"],
            "source": {"identity": source_identity, "duration_seconds": source_duration},
            "model": model_record,
            "configuration": config_dict,
            "chunk": {
                "chunk_id": chunk_id,
                "start_seconds": start,
                "end_seconds": end,
                "audio_sha256": digest,
            },
        }
        prepared.append((item, transcript_path, digest, expected))

    current = manifest.get("transcription", {})
    same_run = current.get("configuration_sha256") == config_hash and current.get("model") == model_record and current.get("source_identity") == source_identity
    checkpoint_map = current.get("chunks", {}) if same_run else {}
    pending = [
        row for row in prepared
        if not _valid_checkpoint(
            checkpoint_map.get(row[3]["chunk"]["chunk_id"]), path=row[1], expected=row[3], digest=row[2]
        )
    ]
    if not pending:
        return _summary(job_dir, prepared, skipped=len(prepared), elapsed_seconds=0.0)

    cache_dir = Path(model_cache).expanduser().resolve()
    cache_dir.mkdir(parents=True, exist_ok=True)
    loader = model_loader or _load_model
    try:
        model = loader(config, cache_dir)
    except TranscriptionError:
        raise
    except Exception as exc:
        raise TranscriptionError(f"Could not initialize Faster Whisper model: {exc}") from exc
    started = datetime.now(timezone.utc).isoformat()
    started_clock = time.perf_counter()
    run = {
        "status": "running",
        "configuration": config_dict,
        "configuration_sha256": config_hash,
        "source_identity": source_identity,
        "model": model_record,
        "started_at": started,
        "chunks": dict(checkpoint_map),
    }
    manifest["transcription"] = run
    write_manifest(manifest_path, manifest)
    processed = 0
    skipped = len(prepared) - len(pending)
    try:
        for item, transcript_path, digest, expected in prepared:
            chunk = expected["chunk"]
            old = checkpoint_map.get(chunk["chunk_id"])
            if _valid_checkpoint(old, path=transcript_path, expected=expected, digest=digest):
                continue
            audio_path = Path(item["path"])
            try:
                segments_iter, info = model.transcribe(
                    str(audio_path),
                    language=config.language,
                    task=config.task,
                    word_timestamps=config.word_timestamps,
                    vad_filter=config.vad_filter,
                    vad_parameters=dict(config.vad_parameters),
                )
                segments = _convert_segments(
                    segments_iter,
                    chunk_id=chunk["chunk_id"],
                    chunk_index=int(item["index"]),
                    chunk_start=chunk["start_seconds"],
                    chunk_end=chunk["end_seconds"],
                    source_duration=source_duration,
                )
            except KeyboardInterrupt:
                raise
            except TranscriptionError:
                raise
            except Exception as exc:
                raise TranscriptionError(f"Transcription failed for {chunk['chunk_id']}: {exc}") from exc
            info_language = _field(info, "language", config.language)
            info_probability = _field(info, "language_probability")
            document = {
                "schema_version": TRANSCRIPT_SCHEMA_VERSION,
                **expected,
                "processing": {
                    "status": "complete",
                    "completed_at": datetime.now(timezone.utc).isoformat(),
                    "language": info_language,
                    "language_probability": None if info_probability is None else _number(info_probability, "language probability"),
                    "duration_after_vad_seconds": _field(info, "duration_after_vad"),
                },
                "segments": segments,
            }
            _validate_transcript_document(document)
            _atomic_json(transcript_path, document)
            run["chunks"][chunk["chunk_id"]] = {
                "status": "complete",
                "chunk_id": chunk["chunk_id"],
                "audio_sha256": digest,
                "document_sha256": _sha256(transcript_path),
                "path": str(transcript_path),
            }
            run["status"] = "running"
            manifest["transcription"] = run
            write_manifest(manifest_path, manifest)
            processed += 1
        run["status"] = "complete"
        run["completed_at"] = datetime.now(timezone.utc).isoformat()
        manifest["transcription"] = run
        manifest["state"] = "transcribed"
        manifest["stage"] = "transcription"
        write_manifest(manifest_path, manifest)
    except BaseException as exc:
        interrupted = isinstance(exc, (KeyboardInterrupt, SystemExit))
        run["status"] = "interrupted" if interrupted else "failed"
        run["interrupted_at" if interrupted else "failed_at"] = datetime.now(timezone.utc).isoformat()
        if not interrupted:
            run["error"] = f"{type(exc).__name__}: {str(exc)[:1000]}"
        manifest["transcription"] = run
        write_manifest(manifest_path, manifest)
        raise
    return _summary(job_dir, prepared, skipped=skipped, processed=processed, elapsed_seconds=time.perf_counter() - started_clock)


def _summary(job_dir: Path, prepared: list[tuple], *, skipped: int, processed: int = 0, elapsed_seconds: float | None = None) -> dict[str, Any]:
    count = 0
    total_audio = 0.0
    for item, path, _, _ in prepared:
        total_audio += float(item["end_seconds"]) - float(item["start_seconds"])
        document = json.loads(path.read_text(encoding="utf-8"))
        count += len(document["segments"])
    return {
        "job_dir": str(job_dir),
        "status": "complete",
        "chunk_count": len(prepared),
        "segments": count,
        "audio_duration_seconds": total_audio,
        "processed_chunks": processed,
        "skipped_chunks": skipped,
        "elapsed_seconds": elapsed_seconds,
    }


def iter_transcript_segments(job_dir: str | Path, *, include_duplicates: bool = False) -> Iterator[dict[str, Any]]:
    """Stream completed chunk results in order and annotate repeated seam output.

    Raw per-chunk ASR files are never changed. Adjacent chunks can repeat a short
    phrase near a seam; repeated same-text segments within 1.0 s are marked with
    ``duplicate_of``. Consumers can omit those records without deleting the raw ASR.
    """
    job_dir = Path(job_dir).resolve()
    manifest = read_manifest(job_dir / "job.json")
    transcript = manifest.get("transcription", {})
    records = transcript.get("chunks", {})
    completed = sorted((v for v in records.values() if v.get("status") == "complete"), key=lambda v: v["path"])
    previous: list[dict[str, Any]] = []
    for checkpoint in completed:
        path = Path(checkpoint["path"])
        if not path.is_file() or checkpoint.get("document_sha256") != _sha256(path):
            raise TranscriptionError(f"Transcript checkpoint is missing or corrupted: {path}")
        document = json.loads(path.read_text(encoding="utf-8"))
        _validate_transcript_document(document)
        chunk_start = float(document["chunk"]["start_seconds"])
        current: list[dict[str, Any]] = []
        for segment in document["segments"]:
            result = dict(segment)
            normalized = " ".join(result["text"].casefold().split())
            duplicate = next((old for old in previous if " ".join(old["text"].casefold().split()) == normalized and abs(old["end_seconds"] - result["start_seconds"]) <= 1.0 and old["end_seconds"] >= chunk_start - 1.0), None)
            if duplicate:
                result["duplicate_of"] = duplicate["segment_id"]
            current.append(result)
            if include_duplicates or not duplicate:
                yield result
        previous = current[-32:]


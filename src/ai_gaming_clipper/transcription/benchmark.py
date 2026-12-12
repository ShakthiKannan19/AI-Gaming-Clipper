"""Run a measured local ASR benchmark on a permitted video sample."""
from __future__ import annotations

import argparse
import json
import os
import resource
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..audio.extract import extract_audio_chunks
from ..ingestion.jobs import create_local_job
from ..ingestion.local import probe_video
from ..ingestion.youtube import download_video, get_metadata, validate_youtube_url
from ..jobs.manifest import read_manifest, write_manifest
from .faster_whisper import TranscriptionConfig, iter_transcript_segments, transcribe_job


def _memory_snapshot() -> dict[str, int | None]:
    result: dict[str, int | None] = {"available_ram_bytes": None, "swap_used_bytes": None}
    try:
        values: dict[str, int] = {}
        with Path("/proc/meminfo").open(encoding="ascii") as stream:
            for line in stream:
                key, raw = line.split(":", 1)
                if key in {"MemAvailable", "SwapTotal", "SwapFree"}:
                    values[key] = int(raw.strip().split()[0]) * 1024
        result["available_ram_bytes"] = values.get("MemAvailable")
        result["swap_used_bytes"] = max(0, values.get("SwapTotal", 0) - values.get("SwapFree", 0))
    except (OSError, ValueError):
        pass
    return result


def _cpu_snapshot() -> tuple[int, int] | None:
    try:
        fields = Path("/proc/stat").read_text(encoding="ascii").splitlines()[0].split()[1:]
        values = [int(value) for value in fields]
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        return sum(values), idle
    except (OSError, ValueError, IndexError):
        return None


def _cpu_percent(before: tuple[int, int] | None, after: tuple[int, int] | None) -> float | None:
    if before is None or after is None:
        return None
    total_delta, idle_delta = after[0] - before[0], after[1] - before[1]
    return None if total_delta <= 0 else round(100 * (total_delta - idle_delta) / total_delta, 2)


def run_benchmark(
    video_path: str | Path,
    *,
    jobs_dir: str | Path = "work/jobs",
    chunk_seconds: int = 1800,
    config: TranscriptionConfig | None = None,
) -> dict[str, Any]:
    """Extract and transcribe one local file, then verify a checkpoint-only resume."""
    video_path = Path(video_path).expanduser().resolve()
    jobs_dir = Path(jobs_dir).expanduser().resolve()
    disk_before = os.statvfs(jobs_dir if jobs_dir.exists() else jobs_dir.parent)
    free_before = disk_before.f_bavail * disk_before.f_frsize
    job = create_local_job(video_path, jobs_dir)
    job_dir = jobs_dir / job["job_id"]
    duration = float(job["source"]["duration_seconds"])
    chunks = extract_audio_chunks(video_path, job_dir, duration=duration, chunk_seconds=chunk_seconds)
    mem_before = _memory_snapshot()
    cpu_before = _cpu_snapshot()
    cpu_start = os.times()
    wall_start = time.perf_counter()
    first = transcribe_job(job_dir, config=config)
    transcription_seconds = time.perf_counter() - wall_start
    cpu_end = os.times()
    cpu_after = _cpu_snapshot()
    mem_after = _memory_snapshot()
    peak_rss_bytes = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    resume_start = time.perf_counter()
    resumed = transcribe_job(job_dir, config=config)
    resume_seconds = time.perf_counter() - resume_start
    disk_after = os.statvfs(job_dir)
    free_after = disk_after.f_bavail * disk_after.f_frsize
    audio_seconds = sum(float(item["end_seconds"]) - float(item["start_seconds"]) for item in chunks)
    process_cpu_seconds = (cpu_end.user - cpu_start.user) + (cpu_end.system - cpu_start.system)
    report = {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "job_id": job["job_id"],
        "source_identity": job["source"]["fingerprint"],
        "source_path": str(video_path),
        "audio_duration_seconds": audio_seconds,
        "transcription_seconds": transcription_seconds,
        "real_time_factor": transcription_seconds / audio_seconds if audio_seconds else None,
        "peak_process_rss_bytes": peak_rss_bytes,
        "memory_before": mem_before,
        "memory_after": mem_after,
        "process_cpu_seconds": process_cpu_seconds,
        "process_cpu_percent_one_core": 100 * process_cpu_seconds / transcription_seconds if transcription_seconds else None,
        "system_cpu_utilization_percent": _cpu_percent(cpu_before, cpu_after),
        "swap_used_before_bytes": mem_before["swap_used_bytes"],
        "swap_used_after_bytes": mem_after["swap_used_bytes"],
        "disk_free_before_bytes": free_before,
        "disk_free_after_bytes": free_after,
        "disk_bytes_consumed": max(0, free_before - free_after),
        "chunk_count": len(chunks),
        "recognized_segment_count": first["segments"],
        "checkpoint_resume": {
            "elapsed_seconds": resume_seconds,
            "processed_chunks": resumed["processed_chunks"],
            "skipped_chunks": resumed["skipped_chunks"],
            "all_chunks_reused": resumed["processed_chunks"] == 0 and resumed["skipped_chunks"] == len(chunks),
        },
        "transcription_config": (config or TranscriptionConfig()).as_dict(),
        "transcription_result": first,
    }
    write_manifest(job_dir / "benchmark.json", report)
    return report


def _transcript_metrics(job_dir: Path, duration: float) -> dict[str, Any]:
    last_start = -1.0
    count = word_count = word_timestamps = 0
    consistent = True
    excerpts = []
    for segment in iter_transcript_segments(job_dir):
        start, end = float(segment["start_seconds"]), float(segment["end_seconds"])
        count += 1
        words = segment.get("words")
        word_count += len(words) if words else len(segment["text"].split())
        word_timestamps += len(words or [])
        if start < last_start or start < 0 or end < start or end > duration + 1e-3:
            consistent = False
        last_start = start
        if len(excerpts) < 12:
            excerpts.append({
                "start_seconds": start,
                "end_seconds": end,
                "text": segment["text"],
                "words": words,
                "metrics": segment["metrics"],
            })
    return {
        "recognized_unique_segments": count,
        "recognized_words": word_count,
        "word_timestamps": word_timestamps,
        "timestamps_consistent": consistent,
        "first_segments_preview": excerpts,
    }


def run_youtube_benchmark(
    url: str,
    *,
    jobs_dir: str | Path = "work/jobs",
    chunk_seconds: int = 1800,
    config: TranscriptionConfig | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Download and transcribe only the first ten minutes of a permitted URL.

    `download_sections` is mandatory here: failure raises and never retries as a
    full-video download. The ingestion adapter validates the resulting duration.
    """
    started = time.perf_counter()
    validate_youtube_url(url)
    metadata_seconds = time.perf_counter()
    source_meta = metadata or get_metadata(url)
    metadata_elapsed = time.perf_counter() - metadata_seconds
    source_duration = float(source_meta.get("duration") or 0)
    if not source_meta.get("id") or source_duration <= 0:
        raise ValueError("yt-dlp metadata is missing a video ID or positive duration")
    requested_duration = min(600.0, source_duration)
    if requested_duration <= 0:
        raise ValueError("The source has no downloadable duration")

    jobs_dir = Path(jobs_dir).expanduser().resolve()
    benchmark_root = jobs_dir.parent / "benchmarks"
    run_id = f"{source_meta['id']}-first600-720p-{uuid.uuid4().hex[:8]}"
    download_dir = benchmark_root / run_id / "downloads"
    disk_before = os.statvfs(jobs_dir if jobs_dir.exists() else jobs_dir.parent)
    free_before = disk_before.f_bavail * disk_before.f_frsize
    download_started = time.perf_counter()
    video_path = download_video(
        url,
        download_dir,
        max_height=720,
        permitted=True,
        metadata=source_meta,
        download_sections=(0.0, requested_duration),
    )
    download_seconds = time.perf_counter() - download_started
    file_size = video_path.stat().st_size
    local_source = probe_video(video_path)
    benchmark_duration = min(requested_duration, float(local_source["duration_seconds"]))
    if benchmark_duration <= 0:
        raise ValueError("Downloaded partial video contains no usable duration")

    job = create_local_job(video_path, jobs_dir)
    job_dir = jobs_dir / job["job_id"]
    manifest_path = job_dir / "job.json"
    manifest = read_manifest(manifest_path)
    manifest["source"]["origin"] = {
        "type": "youtube",
        "url": url,
        "video_id": source_meta["id"],
        "title": source_meta.get("title"),
        "original_duration_seconds": source_duration,
        "requested_range_seconds": [0.0, requested_duration],
        "max_height": 720,
        "downloaded_path": str(video_path),
        "downloaded_size_bytes": file_size,
    }
    write_manifest(manifest_path, manifest)

    extraction_started = time.perf_counter()
    chunks = extract_audio_chunks(
        video_path,
        job_dir,
        duration=benchmark_duration,
        chunk_seconds=chunk_seconds,
    )
    extraction_seconds = time.perf_counter() - extraction_started
    audio_duration = sum(float(chunk["end_seconds"]) - float(chunk["start_seconds"]) for chunk in chunks)
    memory_before = _memory_snapshot()
    cpu_before = _cpu_snapshot()
    process_cpu_start = os.times()
    transcription_started = time.perf_counter()
    first = transcribe_job(job_dir, config=config)
    transcription_seconds = time.perf_counter() - transcription_started
    process_cpu_end = os.times()
    cpu_after = _cpu_snapshot()
    memory_after = _memory_snapshot()
    self_peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    child_peak_rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * 1024
    peak_rss = max(self_peak_rss, child_peak_rss)

    resume_started = time.perf_counter()
    resumed = transcribe_job(job_dir, config=config)
    resume_seconds = time.perf_counter() - resume_started
    transcript_metrics = _transcript_metrics(job_dir, benchmark_duration)
    disk_after = os.statvfs(job_dir)
    free_after = disk_after.f_bavail * disk_after.f_frsize
    process_cpu_seconds = (process_cpu_end.user - process_cpu_start.user) + (process_cpu_end.system - process_cpu_start.system)
    report = {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "job_id": job["job_id"],
        "source_identity": job["source"]["fingerprint"],
        "source": source_meta,
        "source_path": str(video_path),
        "requested_range_seconds": [0.0, requested_duration],
        "max_download_height": 720,
        "download_seconds": download_seconds,
        "download_file_size_bytes": file_size,
        "downloaded_duration_seconds": benchmark_duration,
        "audio_duration_seconds": audio_duration,
        "audio_extraction_seconds": extraction_seconds,
        "transcription_seconds": transcription_seconds,
        "total_processing_seconds": time.perf_counter() - started,
        "real_time_factor": transcription_seconds / audio_duration if audio_duration else None,
        "peak_process_rss_bytes": peak_rss,
        "peak_process_rss_source": "max of benchmark process and completed child-process ru_maxrss",
        "memory_before_transcription": memory_before,
        "memory_after_transcription": memory_after,
        "process_cpu_seconds_transcription": process_cpu_seconds,
        "process_cpu_percent_one_core": 100 * process_cpu_seconds / transcription_seconds if transcription_seconds else None,
        "system_cpu_utilization_percent_transcription": _cpu_percent(cpu_before, cpu_after),
        "swap_used_before_bytes": memory_before["swap_used_bytes"],
        "swap_used_after_bytes": memory_after["swap_used_bytes"],
        "disk_free_before_bytes": free_before,
        "disk_free_after_bytes": free_after,
        "disk_bytes_consumed": max(0, free_before - free_after),
        "chunk_count": len(chunks),
        "recognized_segments_raw": first["segments"],
        "transcript_metrics": transcript_metrics,
        "checkpoint_resume": {
            "elapsed_seconds": resume_seconds,
            "processed_chunks": resumed["processed_chunks"],
            "skipped_chunks": resumed["skipped_chunks"],
            "all_chunks_reused": resumed["processed_chunks"] == 0 and resumed["skipped_chunks"] == len(chunks),
        },
        "transcription_config": (config or TranscriptionConfig()).as_dict(),
        "transcription_result": first,
        "metadata_lookup_seconds": metadata_elapsed,
    }
    write_manifest(job_dir / "benchmark.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=str, help="local sample path, or a permitted URL when --youtube is set")
    parser.add_argument("--youtube", action="store_true", help="download only the first 10 minutes, capped at 720p; use only with permission")
    parser.add_argument("--jobs-dir", type=Path, default=Path("work/jobs"))
    parser.add_argument("--chunk-seconds", type=int, default=1800)
    args = parser.parse_args()
    if args.youtube:
        result = run_youtube_benchmark(args.video, jobs_dir=args.jobs_dir, chunk_seconds=args.chunk_seconds)
    else:
        result = run_benchmark(Path(args.video), jobs_dir=args.jobs_dir, chunk_seconds=args.chunk_seconds)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

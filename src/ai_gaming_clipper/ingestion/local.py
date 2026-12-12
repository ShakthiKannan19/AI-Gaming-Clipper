"""Local video validation and FFprobe metadata."""
from __future__ import annotations
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

SUPPORTED_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".mpeg", ".mpg", ".ts"}

class IngestionError(ValueError):
    pass


def probe_video(path: str | Path, ffprobe: str = "ffprobe", timeout: int = 60) -> dict[str, Any]:
    source = Path(path).expanduser()
    if not source.exists():
        raise IngestionError(f"Video file does not exist: {source}")
    if not source.is_file():
        raise IngestionError(f"Video path is not a file: {source}")
    if source.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise IngestionError(f"Unsupported video format '{source.suffix}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
    if not shutil.which(ffprobe) and not Path(ffprobe).is_file():
        raise IngestionError(f"FFprobe executable not found: {ffprobe}")
    command = [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(source)]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise IngestionError(f"FFprobe timed out while reading {source}") from exc
    except OSError as exc:
        raise IngestionError(f"Could not run FFprobe: {exc}") from exc
    if proc.returncode:
        detail = (proc.stderr or "").strip()[-1200:]
        raise IngestionError(f"Invalid or corrupted video '{source}': {detail or 'FFprobe failed'}")
    try:
        info = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise IngestionError(f"FFprobe returned invalid metadata for '{source}'") from exc
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise IngestionError(f"No video stream found in '{source}'")
    fmt = info.get("format", {})
    try:
        duration = float(fmt.get("duration") or video.get("duration"))
        width, height = int(video["width"]), int(video["height"])
    except (TypeError, ValueError, KeyError) as exc:
        raise IngestionError(f"Video metadata is incomplete for '{source}'") from exc
    if duration <= 0 or width <= 0 or height <= 0:
        raise IngestionError(f"Video has invalid duration or resolution: '{source}'")
    rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    try:
        numerator, denominator = map(int, rate.split("/"))
        fps = numerator / denominator if denominator else 0.0
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "path": str(source.resolve()), "duration_seconds": duration,
        "width": width, "height": height, "frame_rate": fps,
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "size_bytes": source.stat().st_size,
    }

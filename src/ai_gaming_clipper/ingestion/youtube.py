"""yt-dlp wrapper for permitted public YouTube content."""
from __future__ import annotations
import json
import os
import signal
import shutil
import subprocess
import time
import queue
import threading
import math
from collections import deque
from pathlib import Path
from urllib.parse import urlparse

class YouTubeIngestionError(ValueError):
    pass

ALLOWED_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtube-nocookie.com"}


def validate_youtube_url(url: str) -> str:
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
    except ValueError as exc:
        raise YouTubeIngestionError("Malformed video URL") from exc
    if parsed.scheme != "https" or host not in ALLOWED_HOSTS or parsed.username or parsed.password:
        raise YouTubeIngestionError("Expected a public HTTPS YouTube URL without embedded credentials")
    if host == "youtu.be" and not parsed.path.strip("/"):
        raise YouTubeIngestionError("YouTube URL does not contain a video identifier")
    if host.endswith("youtube.com") and not (parsed.path == "/watch" and parsed.query or parsed.path.startswith(("/shorts/", "/live/", "/embed/"))):
        raise YouTubeIngestionError("YouTube URL does not identify a video")
    return url


def get_metadata(url: str, *, executable: str = "yt-dlp", timeout: int = 90) -> dict:
    validate_youtube_url(url)
    if not shutil.which(executable) and not Path(executable).is_file():
        raise YouTubeIngestionError(f"yt-dlp executable not found: {executable}")
    try:
        proc = subprocess.run([executable, "--no-warnings", "--skip-download", "--dump-single-json", url], capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise YouTubeIngestionError(f"Could not retrieve video metadata: {exc}") from exc
    if proc.returncode:
        raise YouTubeIngestionError(f"Video unavailable or restricted: {(proc.stderr or '').strip()[-1200:]}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise YouTubeIngestionError("yt-dlp returned invalid metadata") from exc
    return {k: data.get(k) for k in ("id", "title", "duration", "width", "height", "filesize", "filesize_approx", "webpage_url")}


def _format_section_time(seconds: float) -> str:
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    remainder = seconds - hours * 3600 - minutes * 60
    return f"{hours:02d}:{minutes:02d}:{remainder:06.3f}"


def download_video(url: str, output_dir: Path, *, max_height: int = 1080, permitted: bool = False, executable: str = "yt-dlp", progress=None, timeout: int | None = None, inactivity_timeout: float | None = 120, total_timeout: float | None = 6 * 60 * 60, terminate_grace: float = 3.0, download_sections: tuple[float, float] | None = None, metadata: dict | None = None) -> Path:
    validate_youtube_url(url)
    if not permitted:
        raise YouTubeIngestionError("Confirm that you own or have permission to reuse this video before downloading")
    if max_height < 144 or max_height > 4320:
        raise YouTubeIngestionError("Maximum resolution must be between 144 and 4320 pixels")
    if not shutil.which(executable) and not Path(executable).is_file():
        raise YouTubeIngestionError(f"yt-dlp executable not found: {executable}")
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if download_sections is not None:
        if (len(download_sections) != 2 or any(not math.isfinite(float(x)) for x in download_sections)
                or float(download_sections[0]) < 0 or float(download_sections[1]) <= float(download_sections[0])):
            raise YouTubeIngestionError("A partial download requires finite start/end seconds with end after start")
    meta = metadata or get_metadata(url, executable=executable)
    estimated = meta.get("filesize") or meta.get("filesize_approx") or 0
    if estimated:
        free = shutil.disk_usage(output_dir).free
        if free < int(estimated) * 1.2:
            raise YouTubeIngestionError(f"Insufficient disk space for estimated download ({estimated} bytes; {free} bytes free)")
    video_id = str(meta.get("id") or "").strip()
    if not video_id or any(ch in video_id for ch in "/\\\0"):
        raise YouTubeIngestionError("yt-dlp metadata did not provide a safe video identifier")
    template = str(output_dir / "%(id)s.%(ext)s")
    existing_final = [p for p in output_dir.glob(f"{video_id}.*") if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm"} and not p.name.endswith(".part")]
    if download_sections is not None and existing_final:
        raise YouTubeIngestionError("Partial download directory already contains a completed video; use a dedicated output directory")
    command = [executable, "--no-warnings", "--newline", "--continue", "--no-playlist", "-f", f"bestvideo[height<={max_height}]+bestaudio/best[height<={max_height}]", "--merge-output-format", "mp4"]
    if download_sections is not None:
        start, end = map(float, download_sections)
        if meta.get("duration") is not None and end > float(meta["duration"]) + 1e-3:
            raise YouTubeIngestionError(f"Partial download end {end}s exceeds source duration {meta['duration']}s")
        command.extend(["--download-sections", f"*{_format_section_time(start)}-{_format_section_time(end)}"])
    command.extend(["-o", template, url])
    proc = None
    reader_thread = None
    try:
        # Merge stderr into stdout so one reader drains both pipes; queue is
        # bounded, so a stalled consumer cannot grow memory without limit.
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, start_new_session=True)
        assert proc.stdout is not None
        lines: queue.Queue[str | None] = queue.Queue(maxsize=64)
        read_error: list[BaseException] = []
        def reader() -> None:
            try:
                for output_line in proc.stdout:
                    lines.put(output_line.rstrip())
            except BaseException as exc:  # surfaced after process termination
                read_error.append(exc)
            finally:
                lines.put(None)
        reader_thread = threading.Thread(target=reader, name="yt-dlp-output-reader", daemon=True)
        reader_thread.start()
        tail: deque[str] = deque(maxlen=40)
        start = last_output = time.monotonic()
        failure: str | None = None
        ended = False
        while not ended:
            now = time.monotonic()
            if total_timeout is not None and now - start >= total_timeout:
                failure = f"total execution timeout ({total_timeout}s)"
                break
            if timeout is not None and now - start >= timeout:
                failure = f"legacy total execution timeout ({timeout}s)"
                break
            if inactivity_timeout is not None and now - last_output >= inactivity_timeout:
                failure = f"inactivity timeout (no downloader output for {inactivity_timeout}s)"
                break
            waits = [1.0]
            if total_timeout is not None: waits.append(max(0.01, total_timeout - (now-start)))
            if timeout is not None: waits.append(max(0.01, timeout - (now-start)))
            if inactivity_timeout is not None: waits.append(max(0.01, inactivity_timeout - (now-last_output)))
            try:
                line = lines.get(timeout=min(waits))
            except queue.Empty:
                if proc.poll() is not None and not reader_thread.is_alive():
                    ended = True
                continue
            if line is None:
                ended = True
                continue
            last_output = time.monotonic()
            tail.append(line)
            if progress:
                progress(line)
        if failure:
            _stop_process(proc, reader_thread, lines, terminate_grace)
            raise YouTubeIngestionError(f"yt-dlp {failure}; partial download preserved for resume. Output: {' | '.join(tail)}")
        code = proc.wait()
        reader_thread.join(timeout=terminate_grace)
        if reader_thread.is_alive():
            proc.stdout.close()
            reader_thread.join(timeout=terminate_grace)
        elif proc.stdout is not None:
            proc.stdout.close()
        if read_error:
            raise YouTubeIngestionError(f"Could not read yt-dlp output: {read_error[0]}")
    except YouTubeIngestionError:
        raise
    except BaseException as exc:
        if proc is not None:
            _stop_process(proc, reader_thread, lines if "lines" in locals() else None, terminate_grace)
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        if callable(progress) and not isinstance(exc, OSError):
            raise YouTubeIngestionError(f"yt-dlp progress callback failed: {exc}; partial download preserved") from exc
        raise YouTubeIngestionError(f"Could not complete yt-dlp download: {exc}") from exc
    if code:
        raise YouTubeIngestionError(f"Download failed or video is unavailable/restricted: {' | '.join(list(tail)[-8:])}")
    candidates = [p for p in output_dir.glob(f"{video_id}.*") if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm"} and not p.name.endswith(".part")]
    if not candidates:
        raise YouTubeIngestionError("yt-dlp completed but produced no video file")
    result = candidates[0]
    if download_sections is not None:
        from .local import probe_video
        expected_duration = min(float(download_sections[1]) - float(download_sections[0]), float(meta.get("duration") or math.inf) - float(download_sections[0]))
        try:
            actual_duration = float(probe_video(result)["duration_seconds"])
        except Exception as exc:
            result.unlink(missing_ok=True)
            raise YouTubeIngestionError(f"Could not validate the partial download: {exc}") from exc
        if actual_duration > expected_duration + 1.0:
            result.unlink(missing_ok=True)
            raise YouTubeIngestionError(f"Partial download exceeded the requested range ({actual_duration:.3f}s > {expected_duration:.3f}s); oversized artifact removed")
        if actual_duration < expected_duration - 5.0:
            raise YouTubeIngestionError(f"Partial download is shorter than requested ({actual_duration:.3f}s; expected about {expected_duration:.3f}s); no full-video fallback was attempted")
    return result


def _stop_process(proc, reader_thread, lines, grace: float) -> None:
    """Terminate and reap the child, draining bounded output to release reader."""
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (AttributeError, ProcessLookupError):
            proc.terminate()
        try:
            proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (AttributeError, ProcessLookupError):
                proc.kill()
            proc.wait()
    if reader_thread is not None:
        deadline = time.monotonic() + grace
        while reader_thread.is_alive() and time.monotonic() < deadline:
            if lines is not None:
                try: lines.get(timeout=0.05)
                except queue.Empty: pass
            reader_thread.join(timeout=0.05)
        if reader_thread.is_alive() and proc.stdout is not None:
            proc.stdout.close()
            reader_thread.join(timeout=grace)
        elif proc.stdout is not None:
            proc.stdout.close()

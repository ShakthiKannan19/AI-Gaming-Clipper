"""Sequential chunked FFmpeg audio extraction with resumable checkpoints."""
from __future__ import annotations
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from ..jobs.manifest import read_manifest, write_manifest
from ..ingestion.jobs import check_disk_space

class AudioExtractionError(RuntimeError):
    pass


def chunk_ranges(duration: float, chunk_seconds: int = 1800):
    if duration <= 0 or chunk_seconds <= 0:
        raise ValueError("Duration and chunk duration must be positive")
    start = 0.0
    while start < duration:
        end = min(float(duration), start + chunk_seconds)
        yield (start, end)
        start = end


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def extract_audio_chunks(source: Path, job_dir: Path, *, duration: float, chunk_seconds: int = 1800, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe", minimum_free_bytes: int = 0, resume: bool = True) -> list[dict]:
    source, job_dir = Path(source).resolve(), Path(job_dir).resolve()
    if not shutil.which(ffmpeg) and not Path(ffmpeg).is_file():
        raise AudioExtractionError(f"FFmpeg executable not found: {ffmpeg}")
    manifest_path = job_dir / "job.json"
    manifest = read_manifest(manifest_path)
    audio_dir = job_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    completed = {int(item["index"]): item for item in manifest.get("chunks", []) if item.get("status") == "complete"}
    results = []
    for index, (start, end) in enumerate(chunk_ranges(duration, chunk_seconds)):
        target = audio_dir / f"chunk-{index:05d}.wav"
        previous = completed.get(index)
        if resume and previous and target.exists() and previous.get("sha256") == _sha256(target) and abs(previous.get("start_seconds", -1) - start) < 1e-6 and abs(previous.get("end_seconds", -1) - end) < 1e-6:
            results.append(previous)
            continue
        check_disk_space(job_dir, 0, minimum_free_bytes)
        temp = audio_dir / f".chunk-{index:05d}.partial.wav"
        command = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.3f}", "-i", str(source), "-t", f"{end-start:.3f}", "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(temp)]
        try:
            with tempfile.TemporaryFile(mode="w+t") as errors:
                proc = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=errors, text=True, check=False)
                errors.seek(max(0, errors.tell() - 8192))
                error_tail = errors.read()
        except KeyboardInterrupt:
            raise
        except OSError as exc:
            raise AudioExtractionError(f"Could not run FFmpeg: {exc}") from exc
        if proc.returncode:
            temp.unlink(missing_ok=True)
            raise AudioExtractionError(f"FFmpeg failed extracting audio chunk {index}: {error_tail[-3000:]}")
        if not temp.exists() or temp.stat().st_size == 0:
            temp.unlink(missing_ok=True)
            raise AudioExtractionError(f"FFmpeg produced an empty audio chunk {index}")
        probe = subprocess.run([ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate,channels,codec_name,duration", "-of", "json", str(temp)], capture_output=True, text=True, check=False)
        try:
            audio_meta = json.loads(probe.stdout)["streams"][0]
        except (json.JSONDecodeError, KeyError, IndexError) as exc:
            temp.unlink(missing_ok=True)
            raise AudioExtractionError(f"Unable to verify audio chunk {index}: {probe.stderr[-1000:]}") from exc
        if probe.returncode or audio_meta.get("sample_rate") != "16000" or int(audio_meta.get("channels", 0)) != 1 or audio_meta.get("codec_name") != "pcm_s16le":
            temp.unlink(missing_ok=True)
            raise AudioExtractionError(f"Audio chunk {index} failed format verification")
        temp.replace(target)
        item = {"index": index, "start_seconds": start, "end_seconds": end, "path": str(target), "sha256": _sha256(target), "status": "complete", "sample_rate": 16000, "channels": 1, "codec": "pcm_s16le"}
        manifest["chunks"] = [c for c in manifest.get("chunks", []) if int(c.get("index", -1)) != index] + [item]
        manifest["chunks"].sort(key=lambda c: int(c["index"]))
        manifest["stage"] = "audio_extraction"
        write_manifest(manifest_path, manifest)
        results.append(item)
    manifest["state"] = "audio_ready"
    write_manifest(manifest_path, manifest)
    return results

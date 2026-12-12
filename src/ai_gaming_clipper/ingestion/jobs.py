"""Job creation, disk checks and persistent local ingestion manifests."""
from __future__ import annotations
import hashlib
import fcntl
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from ..jobs.manifest import write_manifest, read_manifest
from .local import probe_video


def check_disk_space(path: Path, required_bytes: int, reserve_bytes: int = 0) -> int:
    free = shutil.disk_usage(path).free
    if free - max(0, reserve_bytes) < required_bytes:
        raise OSError(f"Insufficient disk space: need {required_bytes + reserve_bytes} bytes including reserve, have {free} bytes free")
    return free


def fingerprint(path: Path) -> str:
    st = path.stat()
    sample = hashlib.sha256()
    sample.update(f"{st.st_size}:{st.st_mtime_ns}".encode())
    with path.open("rb") as stream:
        sample.update(stream.read(1024 * 1024))
        if st.st_size > 1024 * 1024:
            stream.seek(max(0, st.st_size - 1024 * 1024))
            sample.update(stream.read(1024 * 1024))
    return sample.hexdigest()


def create_local_job(source: Path, jobs_dir: Path, *, reserve_bytes: int = 0, ffprobe: str = "ffprobe") -> dict:
    source = Path(source).expanduser().resolve()
    metadata = probe_video(source, ffprobe=ffprobe)
    root = Path(jobs_dir).resolve()
    check_disk_space(root if root.exists() else root.parent, 0, reserve_bytes)
    digest = fingerprint(source)
    root.mkdir(parents=True, exist_ok=True)
    # Serialize duplicate scan + creation across local processes.
    with (root / ".ingestion.lock").open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        for manifest_file in root.glob("*/job.json"):
            try:
                current = read_manifest(manifest_file)
            except ValueError:
                continue
            if current.get("source", {}).get("fingerprint") == digest:
                return current
        job_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:10]}"
        job_dir = root / job_id
        job_dir.mkdir()
        manifest = {
            "schema_version": 1, "job_id": job_id, "created_at": datetime.now(timezone.utc).isoformat(),
            "state": "ingested", "stage": "ingestion", "source": {**metadata, "fingerprint": digest},
            "chunks": [], "errors": [],
        }
        write_manifest(job_dir / "job.json", manifest)
        return manifest

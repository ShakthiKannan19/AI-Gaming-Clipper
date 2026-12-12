from __future__ import annotations
import json
import os
import sys
import threading
import time
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_gaming_clipper.ingestion.local import IngestionError, probe_video
from ai_gaming_clipper.ingestion.jobs import create_local_job, check_disk_space
from ai_gaming_clipper.ingestion.youtube import validate_youtube_url, YouTubeIngestionError, get_metadata, download_video
from ai_gaming_clipper.audio.extract import chunk_ranges, extract_audio_chunks, AudioExtractionError
from ai_gaming_clipper.jobs.manifest import read_manifest, write_manifest

ROOT = Path(__file__).resolve().parents[1]

class IngestionAudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="clipper test ")
        self.dir = Path(self.tmp.name)
        self.video = self.dir / "game play sample.mp4"
        self.ffmpeg = shutil.which("ffmpeg")
        self.ffprobe = shutil.which("ffprobe")
        if self.ffmpeg and self.ffprobe:
            subprocess.run([self.ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100", "-t", "2", "-c:v", "mpeg4", "-c:a", "aac", "-y", str(self.video)], check=True)

    def tearDown(self): self.tmp.cleanup()

    def test_valid_video_path_with_spaces_probe_and_job(self):
        if not self.video.exists(): self.skipTest("FFmpeg unavailable")
        data = probe_video(self.video)
        self.assertEqual((data["width"], data["height"]), (160, 90))
        self.assertTrue(data["has_audio"])
        job = create_local_job(self.video, self.dir / "jobs")
        self.assertEqual(read_manifest(self.dir / "jobs" / job["job_id"] / "job.json")["job_id"], job["job_id"])
        self.assertEqual(create_local_job(self.video, self.dir / "jobs")["job_id"], job["job_id"])
        self.assertTrue(self.video.exists())

    def test_missing_and_invalid_extension(self):
        with self.assertRaisesRegex(IngestionError, "does not exist"):
            probe_video(self.dir / "missing.mp4")
        bad = self.dir / "note.txt"; bad.write_text("x")
        with self.assertRaisesRegex(IngestionError, "Unsupported"):
            probe_video(bad)

    def test_corrupted_video(self):
        bad = self.dir / "broken.mp4"; bad.write_bytes(b"not media")
        with self.assertRaises(IngestionError): probe_video(bad)

    def test_video_without_audio(self):
        if not self.ffmpeg: self.skipTest("FFmpeg unavailable")
        silent = self.dir / "silent.mp4"
        subprocess.run([self.ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=128x96:r=10", "-t", "1", "-an", "-c:v", "mpeg4", "-y", str(silent)], check=True)
        self.assertFalse(probe_video(silent)["has_audio"])
        job = create_local_job(silent, self.dir / "jobs")
        with self.assertRaises(AudioExtractionError):
            extract_audio_chunks(silent, self.dir / "jobs" / job["job_id"], duration=1)

    def test_url_validation(self):
        self.assertEqual(validate_youtube_url("https://www.youtube.com/watch?v=abc"), "https://www.youtube.com/watch?v=abc")
        for url in ("http://youtube.com/watch?v=x", "https://youtube.com.evil.test/watch?v=x", "file:///tmp/a.mp4", "https://user:pw@youtube.com/watch?v=x", "https://youtube.com/"):
            with self.subTest(url=url), self.assertRaises(YouTubeIngestionError): validate_youtube_url(url)

    @patch("ai_gaming_clipper.ingestion.youtube.subprocess.run")
    def test_mocked_metadata_and_download_failure(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, json.dumps({"id":"abc", "title":"test", "duration":12}), "")
        self.assertEqual(get_metadata("https://youtu.be/abc")["id"], "abc")
        run.return_value = subprocess.CompletedProcess([], 1, "", "private video")
        with self.assertRaisesRegex(YouTubeIngestionError, "unavailable or restricted"):
            get_metadata("https://youtu.be/abc")

    @patch("ai_gaming_clipper.ingestion.youtube.subprocess.Popen")
    @patch("ai_gaming_clipper.ingestion.youtube.subprocess.run")
    def test_mocked_download_failure_no_network(self, run, popen):
        class Pipe:
            def __iter__(self): return iter(["ERROR unavailable\n"])
            def close(self): pass
        proc = type("P", (), {"stdout":Pipe(), "wait":lambda self, timeout=None: 1, "poll":lambda self: 1})()
        popen.return_value = proc
        run.return_value = subprocess.CompletedProcess([], 0, json.dumps({"id":"abc", "filesize":10}), "")
        with self.assertRaisesRegex(YouTubeIngestionError, "Download failed"):
            download_video("https://youtu.be/abc", self.dir / "download", permitted=True)

    def test_disk_space_failure(self):
        with patch("ai_gaming_clipper.ingestion.jobs.shutil.disk_usage") as usage:
            usage.return_value = type("Usage", (), {"free":100})()
            with self.assertRaisesRegex(OSError, "Insufficient disk"):
                check_disk_space(self.dir, 80, 30)

    def test_chunk_boundaries_and_global_timestamps(self):
        self.assertEqual(list(chunk_ranges(3601, 1800)), [(0.0,1800.0),(1800.0,3600.0),(3600.0,3601.0)])
        if not self.video.exists(): self.skipTest("FFmpeg unavailable")
        job = create_local_job(self.video, self.dir / "jobs")
        job_dir = self.dir / "jobs" / job["job_id"]
        chunks = extract_audio_chunks(self.video, job_dir, duration=2, chunk_seconds=1)
        self.assertEqual([c["start_seconds"] for c in chunks], [0.0,1.0])
        self.assertEqual([c["end_seconds"] for c in chunks], [1.0,2.0])
        again = extract_audio_chunks(self.video, job_dir, duration=2, chunk_seconds=1)
        self.assertEqual([c["sha256"] for c in chunks], [c["sha256"] for c in again])
        self.assertEqual(read_manifest(job_dir / "job.json")["state"], "audio_ready")

    def test_ffmpeg_failure(self):
        if not self.video.exists(): self.skipTest("FFmpeg unavailable")
        job = create_local_job(self.video, self.dir / "jobs")
        with self.assertRaises(AudioExtractionError):
            extract_audio_chunks(self.video, self.dir / "jobs" / job["job_id"], duration=1, ffmpeg="/no/such/ffmpeg")

    def test_interruption_keeps_resume_checkpoint(self):
        if not self.video.exists(): self.skipTest("FFmpeg unavailable")
        job = create_local_job(self.video, self.dir / "jobs")
        job_dir = self.dir / "jobs" / job["job_id"]
        with patch("ai_gaming_clipper.audio.extract.subprocess.run", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): extract_audio_chunks(self.video, job_dir, duration=2, chunk_seconds=1)
        manifest = read_manifest(job_dir / "job.json")
        self.assertEqual(manifest["chunks"], [])
        chunks = extract_audio_chunks(self.video, job_dir, duration=2, chunk_seconds=1)
        self.assertEqual(len(chunks), 2)


    def _downloader_script(self, body):
        script = self.dir / "fake yt-dlp"
        script.write_text("#!/usr/bin/env python3\n" + body)
        script.chmod(0o755)
        return str(script)

    def _mock_download_metadata(self, video_id="testid"):
        return patch("ai_gaming_clipper.ingestion.youtube.get_metadata", return_value={"id":video_id, "filesize":None})

    def test_silent_subprocess_inactivity_timeout_and_reaped(self):
        pidfile = self.dir / "pid"
        exe = self._downloader_script(f"import os,time\nopen({str(pidfile)!r},'w').write(str(os.getpid()))\ntime.sleep(10)\n")
        with self._mock_download_metadata(), self.assertRaisesRegex(YouTubeIngestionError, "inactivity timeout"):
            download_video("https://youtu.be/testid", self.dir / "down", permitted=True, executable=exe, inactivity_timeout=.2, terminate_grace=.2)
        pid = int(pidfile.read_text())
        time.sleep(.1)
        with self.assertRaises(ProcessLookupError): os.kill(pid, 0)

    def test_continuous_progress_allows_longer_than_inactivity_timeout(self):
        exe = self._downloader_script("import sys,time\nfor i in range(8):\n print(f'progress {i}',flush=True); time.sleep(.04)\n")
        lines=[]
        with self._mock_download_metadata():
            with self.assertRaisesRegex(YouTubeIngestionError, "produced no video"):
                download_video("https://youtu.be/testid", self.dir / "down", permitted=True, executable=exe, progress=lines.append, inactivity_timeout=.12, total_timeout=2)
        self.assertEqual(len(lines), 8)

    def test_excessive_output_is_bounded_and_nonzero_reported(self):
        exe = self._downloader_script("import sys\nfor i in range(20000): print('x'*400, file=sys.stderr)\nsys.exit(7)\n")
        with self._mock_download_metadata(), self.assertRaisesRegex(YouTubeIngestionError, "Download failed") as cm:
            download_video("https://youtu.be/testid", self.dir / "down", permitted=True, executable=exe, inactivity_timeout=10, total_timeout=10)
        self.assertLess(len(str(cm.exception)), 12000)

    def test_callback_failure_terminates_process(self):
        pidfile=self.dir / "pid-callback"
        exe=self._downloader_script(f"import os,time\nopen({str(pidfile)!r},'w').write(str(os.getpid()))\nprint('started',flush=True)\ntime.sleep(10)\n")
        def callback(_): raise RuntimeError("review callback failed")
        with self._mock_download_metadata(), self.assertRaisesRegex(YouTubeIngestionError, "callback failed"):
            download_video("https://youtu.be/testid", self.dir / "down", permitted=True, executable=exe, progress=callback, inactivity_timeout=2)
        pid=int(pidfile.read_text()); time.sleep(.1)
        with self.assertRaises(ProcessLookupError): os.kill(pid,0)

    def test_interrupted_download_preserves_partial(self):
        partial=self.dir / "down" / "testid.mp4.part"
        exe=self._downloader_script(f"import time\nopen({str(partial)!r},'w').write('partial')\nprint('started',flush=True)\ntime.sleep(10)\n")
        with self._mock_download_metadata(), self.assertRaisesRegex(YouTubeIngestionError, "inactivity timeout"):
            download_video("https://youtu.be/testid", self.dir / "down", permitted=True, executable=exe, inactivity_timeout=.2)
        self.assertEqual(partial.read_text(), "partial")

    def test_progress_callback_keyboard_interrupt_preserves_partial(self):
        partial=self.dir / "down" / "testid.mp4.part"
        exe=self._downloader_script(f"import time\nopen({str(partial)!r},'w').write('partial')\nprint('started',flush=True)\ntime.sleep(10)\n")
        def interrupt(_): raise KeyboardInterrupt()
        with self._mock_download_metadata(), self.assertRaises(KeyboardInterrupt):
            download_video("https://youtu.be/testid", self.dir / "down", permitted=True, executable=exe, progress=interrupt)
        self.assertTrue(partial.exists())

    def test_manifest_corruption_rejected_then_recovered_by_new_job(self):
        if not self.video.exists(): self.skipTest("FFmpeg unavailable")
        jobs=self.dir / "jobs"; job=create_local_job(self.video,jobs)
        manifest=jobs/job["job_id"]/"job.json"; manifest.write_text("{")
        with self.assertRaisesRegex(ValueError,"Cannot read job manifest"): read_manifest(manifest)
        recovered=create_local_job(self.video,jobs)
        self.assertNotEqual(recovered["job_id"],job["job_id"])

    def test_missing_and_corrupted_chunk_recomputed(self):
        if not self.video.exists(): self.skipTest("FFmpeg unavailable")
        job=create_local_job(self.video,self.dir/"jobs"); job_dir=self.dir/"jobs"/job["job_id"]
        first=extract_audio_chunks(self.video,job_dir,duration=2,chunk_seconds=1)
        Path(first[0]["path"]).write_bytes(b"bad")
        Path(first[1]["path"]).unlink()
        rebuilt=extract_audio_chunks(self.video,job_dir,duration=2,chunk_seconds=1)
        self.assertTrue(all(Path(item["path"]).stat().st_size>100 for item in rebuilt))
        self.assertEqual(rebuilt[0]["sha256"], __import__("hashlib").sha256(Path(rebuilt[0]["path"]).read_bytes()).hexdigest())

    def test_concurrent_duplicate_job_creation(self):
        if not self.video.exists(): self.skipTest("FFmpeg unavailable")
        root=self.dir/"concurrent-jobs"; results=[]; errors=[]
        def create():
            try: results.append(create_local_job(self.video,root)["job_id"])
            except BaseException as exc: errors.append(exc)
        threads=[threading.Thread(target=create) for _ in range(4)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(errors,[])
        self.assertEqual(len(set(results)),1)

    def _successful_partial_downloader(self, command_log, output_duration=600, exit_code=0):
        class Pipe:
            def __iter__(self): return iter(["partial section requested\n"])
            def close(self): pass
        def popen(command, **_kwargs):
            command_log.append(command)
            template = command[command.index("-o") + 1]
            output = Path(template.replace("%(id)s", "testid").replace("%(ext)s", "mp4"))
            output.write_bytes(b"synthetic partial video")
            return type("P", (), {"stdout":Pipe(), "wait":lambda self, timeout=None: exit_code, "poll":lambda self: exit_code})()
        return popen

    def test_partial_download_requests_only_range_and_720p(self):
        commands=[]
        metadata={"id":"testid","duration":800,"filesize_approx":1000}
        with patch("ai_gaming_clipper.ingestion.youtube.subprocess.Popen", side_effect=self._successful_partial_downloader(commands)), \
             patch("ai_gaming_clipper.ingestion.local.probe_video", return_value={"duration_seconds":600.0}), \
             patch("ai_gaming_clipper.ingestion.youtube.shutil.disk_usage", return_value=type("Usage",(),{"free":100000})()):
            output=download_video("https://youtu.be/testid",self.dir/"partial",permitted=True,max_height=720,download_sections=(0,600),metadata=metadata)
        command=commands[0]
        self.assertEqual(output.name,"testid.mp4")
        self.assertEqual(command[command.index("--download-sections")+1],"*00:00:00.000-00:10:00.000")
        self.assertIn("bestvideo[height<=720]+bestaudio/best[height<=720]",command)
        self.assertEqual(command.count("--download-sections"),1)

    def test_partial_download_rejects_and_removes_oversized_output(self):
        commands=[]
        metadata={"id":"testid","duration":800,"filesize_approx":None}
        with patch("ai_gaming_clipper.ingestion.youtube.subprocess.Popen", side_effect=self._successful_partial_downloader(commands)), \
             patch("ai_gaming_clipper.ingestion.local.probe_video", return_value={"duration_seconds":800.0}), \
             self.assertRaisesRegex(YouTubeIngestionError,"exceeded the requested range"):
            download_video("https://youtu.be/testid",self.dir/"oversized",permitted=True,max_height=720,download_sections=(0,600),metadata=metadata)
        self.assertFalse((self.dir/"oversized"/"testid.mp4").exists())

    def test_partial_download_failure_does_not_retry_full_video(self):
        commands=[]
        metadata={"id":"testid","duration":800,"filesize_approx":None}
        with patch("ai_gaming_clipper.ingestion.youtube.subprocess.Popen", side_effect=self._successful_partial_downloader(commands,exit_code=1)), \
             self.assertRaisesRegex(YouTubeIngestionError,"Download failed"):
            download_video("https://youtu.be/testid",self.dir/"failed-partial",permitted=True,max_height=720,download_sections=(0,600),metadata=metadata)
        self.assertEqual(len(commands),1)
        self.assertIn("--download-sections",commands[0])

if __name__ == "__main__": unittest.main()

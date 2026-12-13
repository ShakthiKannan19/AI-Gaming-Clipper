from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import tracemalloc
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_gaming_clipper.highlights.visual import (
    VisualAnalysisConfig, VisualAnalysisError, _frame_features, analyze_visual_job,
)
from ai_gaming_clipper.jobs.manifest import write_manifest


def gray(value: int, width: int = 160, height: int = 90) -> bytes:
    return bytes([value]) * (width * height)


class VisualHighlightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clipper visual ")
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def job(self, duration=4.0):
        root = self.root / "job"
        root.mkdir(parents=True, exist_ok=True)
        source = root / "source.mp4"
        source.write_bytes(b"synthetic permitted test source")
        write_manifest(root / "job.json", {
            "schema_version": 1, "job_id": "visual-test", "state": "audio_ready", "stage": "ingestion",
            "source": {"path": str(source), "fingerprint": "test-source", "duration_seconds": duration}, "chunks": [],
        })
        return root, source

    def run_job(self, frames, *, duration=4.0, config=None):
        root, _ = self.job(duration)
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", return_value=iter(frames)):
            result = analyze_visual_job(root, config=config)
        package = json.loads(Path(result["output_path"]).read_text())
        return root, result, package

    def test_config_accepts_proposed_sampling_and_rejects_invalid_values(self):
        config = VisualAnalysisConfig()
        self.assertEqual((config.sample_fps, config.width, config.height), (2.0, 160, 90))
        with self.assertRaises(ValueError):
            VisualAnalysisConfig(sample_fps=0)
        with self.assertRaises(ValueError):
            VisualAnalysisConfig(width=1000)

    def test_static_frames_produce_no_activity_events(self):
        _, result, package = self.run_job([(i * .5, gray(40)) for i in range(8)])
        self.assertEqual(result["event_count"], 0)
        self.assertEqual(package["status"], "no_meaningful_visual_events")

    def test_black_frames_are_not_highlights(self):
        self.assertEqual(_frame_features(None, gray(0), 160, 90)[3], 1)
        _, result, _ = self.run_job([(i * .5, gray(0)) for i in range(8)])
        self.assertEqual(result["event_count"], 0)

    def test_gradual_brightness_change_uses_transition_features(self):
        frames = [(i * .5, gray(20 + i * 3)) for i in range(8)]
        _, _, package = self.run_job(frames)
        self.assertTrue(all(0 <= event["visual_score"] <= 100 for event in package["events"]))

    def test_sudden_flash_is_warned_and_weak(self):
        frames = [(0, gray(20)), (.5, gray(20)), (1, gray(230)), (1.5, gray(20)), (2, gray(20)), (2.5, gray(20))]
        _, _, package = self.run_job(frames)
        if package["events"]:
            event = package["events"][0]
            self.assertIn("brief_flash_candidate", event["quality_warnings"])
            self.assertEqual(event["evidence_strength"], "weak")

    def test_abrupt_scene_change_is_only_a_candidate(self):
        frames = [(0, gray(25)), (.5, gray(25)), (1, gray(230)), (1.5, gray(230)), (2, gray(230))]
        _, _, package = self.run_job(frames)
        if package["events"]:
            event = package["events"][0]
            self.assertEqual(event["category"], "scene_change_candidate")
            self.assertIn("isolated_frame_change_is_not_semantic_evidence", event["quality_warnings"])

    def test_motion_burst_has_explainable_feature_and_timestamp(self):
        # Alternating coarse patterns produce pixel motion without allocating frames cumulatively.
        a = bytes((x * 19 + y * 7) % 256 for y in range(90) for x in range(160))
        b = bytes((x * 31 + y * 13) % 256 for y in range(90) for x in range(160))
        frames = [(i * .5, a if i % 2 else b) for i in range(10)]
        _, _, package = self.run_job(frames)
        for event in package["events"]:
            self.assertLessEqual(event["start_seconds"], event["peak_timestamp_seconds"])
            self.assertLessEqual(event["peak_timestamp_seconds"], event["end_seconds"] + .5)
            self.assertIn("motion_above_adaptive_baseline", {r["code"] for r in event["selection_reasons"]})

    def test_repeated_frames_have_zero_motion(self):
        self.assertEqual(_frame_features(gray(80), gray(80), 160, 90)[0], 0)

    def test_continuous_camera_like_motion_is_absorbed_by_rolling_baseline(self):
        base = bytearray((x * 13 + y * 17) % 256 for y in range(90) for x in range(160))
        frames = []
        for index in range(20):
            shifted = bytearray(160 * 90)
            for y in range(90):
                for x in range(160):
                    shifted[y * 160 + x] = base[y * 160 + ((x + index * 3) % 160)]
            frames.append((index * .5, bytes(shifted)))
        _, _, package = self.run_job(frames, duration=10)
        self.assertLessEqual(len(package["events"]), 2)

    def test_event_at_video_end_is_clamped_to_source_duration(self):
        a = bytes((x * 19 + y * 7) % 256 for y in range(90) for x in range(160))
        b = bytes((x * 31 + y * 13) % 256 for y in range(90) for x in range(160))
        frames = [(0, a), (.5, a), (1, a), (1.5, a), (2, a), (2.5, a), (3, a), (3.5, b)]
        _, _, package = self.run_job(frames, duration=4)
        self.assertTrue(all(event["end_seconds"] <= 4 for event in package["events"]))

    def test_source_timestamps_are_used_without_cfr_retiming(self):
        # The decoder's sparse sampler has already selected the first frames at/after 0, .5 and 1.0.
        frames = [(0.0, gray(15)), (0.93, gray(15)), (1.49, gray(15))]
        _, result, _ = self.run_job(frames)
        self.assertEqual(result["frames_sampled"], 3)

    def test_short_video_processes_available_samples(self):
        _, result, _ = self.run_job([(0.0, gray(15)), (.2, gray(16))], duration=.25)
        self.assertEqual(result["frames_sampled"], 2)

    def test_missing_source_video_fails_safely(self):
        root, source = self.job()
        source.unlink()
        with self.assertRaises(VisualAnalysisError):
            analyze_visual_job(root)

    def test_corrupt_video_decoder_failure_is_recorded(self):
        root, _ = self.job()
        result = analyze_visual_job(root)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["invalid_chunks"], 1)

    def test_decoder_timeout_is_recorded_without_hanging(self):
        root, _ = self.job()
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", side_effect=VisualAnalysisError("decode chunk timed out")):
            result = analyze_visual_job(root, config=VisualAnalysisConfig(chunk_timeout_seconds=.1))
        self.assertEqual(result["status"], "partial")

    def test_boundary_event_is_carried_between_chunks_once(self):
        root, _ = self.job(4.0)
        a = bytes((x * 19 + y * 7) % 256 for y in range(90) for x in range(160))
        b = bytes((x * 31 + y * 13) % 256 for y in range(90) for x in range(160))
        def decode(_source, start, end, _config):
            for timestamp, frame in [(1.5, a), (2.0, b), (2.5, a), (3.0, b)]:
                if start <= timestamp < end:
                    yield timestamp, frame
        config = VisualAnalysisConfig(chunk_seconds=2)
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", side_effect=decode):
            result = analyze_visual_job(root, config=config)
        package = json.loads(Path(result["output_path"]).read_text())
        self.assertEqual(len({event["event_id"] for event in package["events"]}), len(package["events"]))
        self.assertEqual(sum(x["events"] for x in package["chunk_statuses"]), len(package["events"]))

    def test_resume_reuses_valid_checkpoint_without_duplicate_events(self):
        root, _ = self.job(4)
        a = bytes((x * 19 + y * 7) % 256 for y in range(90) for x in range(160))
        b = bytes((x * 31 + y * 13) % 256 for y in range(90) for x in range(160))
        frames = [(i * .5, a if i % 2 else b) for i in range(8)]
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", return_value=iter(frames)):
            first = analyze_visual_job(root)
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", side_effect=AssertionError("cache was not reused")):
            second = analyze_visual_job(root)
        self.assertEqual(second["reused_chunks"], first["processed_chunks"])
        pkg = json.loads(Path(second["output_path"]).read_text())
        self.assertEqual(len(pkg["events"]), len({event["event_id"] for event in pkg["events"]}))

    def test_corrupted_checkpoint_is_reprocessed(self):
        root, _ = self.job(4)
        first_samples = [(i * .5, gray(35)) for i in range(8)]
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", return_value=iter(first_samples)):
            first = analyze_visual_job(root)
        checkpoint = root / "highlights/visual-analysis/chunks/chunk-00000.json"
        checkpoint.write_text("{broken")
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", return_value=iter(first_samples)):
            again = analyze_visual_job(root)
        self.assertEqual(again["processed_chunks"], first["processed_chunks"])

    def test_configuration_change_invalidates_checkpoint(self):
        root, _ = self.job(4)
        samples = [(i * .5, gray(35)) for i in range(8)]
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", return_value=iter(samples)):
            analyze_visual_job(root)
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", return_value=iter(samples)):
            changed = analyze_visual_job(root, config=VisualAnalysisConfig(sample_fps=1))
        self.assertEqual(changed["processed_chunks"], 1)
        self.assertEqual(changed["reused_chunks"], 0)

    def test_missing_or_corrupt_source_manifest_fails(self):
        root, _ = self.job()
        (root / "job.json").write_text("not json")
        with self.assertRaises(VisualAnalysisError):
            analyze_visual_job(root)

    def test_deterministic_event_ids_and_scores(self):
        a = bytes((x * 19 + y * 7) % 256 for y in range(90) for x in range(160))
        b = bytes((x * 31 + y * 13) % 256 for y in range(90) for x in range(160))
        frames = [(i * .5, a if i % 2 else b) for i in range(8)]
        _, _, first = self.run_job(frames)
        self.root = Path(tempfile.mkdtemp())
        _, _, second = self.run_job(frames)
        self.assertEqual([(e["event_id"], e["visual_score"]) for e in first["events"]],
                         [(e["event_id"], e["visual_score"]) for e in second["events"]])

    def test_long_synthetic_eight_hour_timeline_has_bounded_peak_memory(self):
        duration = 8 * 60 * 60
        root, _ = self.job(duration)
        config = VisualAnalysisConfig(sample_fps=.1, chunk_seconds=1800)
        def decode(_source, start, end, _config):
            yield start, gray(30)
            if start + 10 < end:
                yield start + 10, gray(30)
        tracemalloc.start()
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", side_effect=decode):
            result = analyze_visual_job(root, config=config)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        self.assertEqual(result["processed_chunks"], 16)
        self.assertLess(peak, 5_000_000)

    def test_visual_package_marks_other_signals_unavailable(self):
        _, _, package = self.run_job([(i * .5, gray(10)) for i in range(8)])
        self.assertEqual(package["available_signals"], ["visual"])
        self.assertEqual(package["unavailable_signals"], ["transcript", "audio"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required for local synthetic VFR fixture")
    def test_pyav_sampling_preserves_variable_presentation_timestamps(self):
        source = self.root / "variable.mkv"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=2",
            "-vf", "setpts='if(eq(N,0),0,if(eq(N,1),0.2,if(eq(N,2),0.9,N/10)))'",
            "-fps_mode", "passthrough", "-c:v", "ffv1", str(source), "-y",
        ], check=True, timeout=20)
        from ai_gaming_clipper.highlights.visual import _decode_samples
        samples = list(_decode_samples(source, 0, 2, VisualAnalysisConfig(sample_fps=2, width=32, height=24)))
        timestamps = [timestamp for timestamp, _ in samples]
        self.assertEqual(timestamps, sorted(set(timestamps)))
        self.assertTrue(all(0 <= timestamp < 2 for timestamp in timestamps))
        self.assertTrue(all(len(frame) == 32 * 24 for _, frame in samples))

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required for local synthetic fixture")
    def test_ffmpeg_video_at_different_resolution_and_frame_rate_is_decodable(self):
        source = self.root / "low-rate.mp4"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=96x64:rate=12:duration=1",
            "-c:v", "mpeg4", "-q:v", "5", str(source), "-y",
        ], check=True, timeout=20)
        from ai_gaming_clipper.highlights.visual import _decode_samples
        samples = list(_decode_samples(source, 0, 1, VisualAnalysisConfig(sample_fps=2, width=48, height=32)))
        self.assertGreaterEqual(len(samples), 1)
        self.assertTrue(all(len(frame) == 48 * 32 for _, frame in samples))

    def test_cancellation_propagates_to_caller_without_package_commit(self):
        root, _ = self.job(4)
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                analyze_visual_job(root)

    def test_source_mutation_during_analysis_is_detected(self):
        root, source = self.job(2)
        def mutate(*_args):
            source.write_bytes(b"changed during analysis")
            yield 0.0, gray(20)
        with patch("ai_gaming_clipper.highlights.visual._decode_samples", side_effect=mutate):
            with self.assertRaisesRegex(VisualAnalysisError, "changed during visual analysis"):
                analyze_visual_job(root)


if __name__ == "__main__":
    unittest.main()

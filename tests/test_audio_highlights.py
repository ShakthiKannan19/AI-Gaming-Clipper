from __future__ import annotations

import array
import hashlib
import json
import math
import tempfile
import tracemalloc
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import ai_gaming_clipper.highlights.audio as audio_analysis
from ai_gaming_clipper.highlights.audio import AudioAnalysisConfig, AudioAnalysisError, analyze_audio_job
from ai_gaming_clipper.jobs.manifest import write_manifest

RATE = 16_000


def tone(seconds: float, amplitude: float, *, frequency: float = 440.0, clipped: bool = False) -> array.array:
    count = round(seconds * RATE)
    values = array.array("h")
    for index in range(count):
        sample = amplitude * math.sin(2 * math.pi * frequency * index / RATE)
        if clipped:
            sample = max(-1.0, min(1.0, sample))
        values.append(round(max(-1.0, min(1.0, sample)) * 32767))
    return values


def silence(seconds: float) -> array.array:
    return array.array("h", [0]) * round(seconds * RATE)


class AudioHighlightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="clipper audio events ")
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _wav(self, path: Path, samples: array.array, *, channels: int = 1, rate: int = RATE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as output:
            output.setnchannels(channels)
            output.setsampwidth(2)
            output.setframerate(rate)
            output.writeframes(samples.tobytes())

    def _job(self, chunk_specs, *, duration: float | None = None, channels: int = 1, rate: int = RATE) -> Path:
        job = self.root / "job"
        job.mkdir(parents=True, exist_ok=True)
        chunks = []
        for index, (start, end, samples) in enumerate(chunk_specs):
            path = job / "audio" / f"chunk-{index:05d}.wav"
            self._wav(path, samples, channels=channels, rate=rate)
            chunks.append({
                "index": index, "start_seconds": float(start), "end_seconds": float(end),
                "path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "status": "complete", "sample_rate": RATE, "channels": 1, "codec": "pcm_s16le",
            })
        source_duration = float(duration if duration is not None else chunk_specs[-1][1])
        write_manifest(job / "job.json", {
            "schema_version": 1, "job_id": "audio-job", "state": "audio_ready", "stage": "audio_extraction",
            "source": {"fingerprint": "audio-source-a", "duration_seconds": source_duration},
            "chunks": chunks,
        })
        return job

    def _analyze(self, specs, *, config=None, duration=None, channels=1, rate=RATE):
        job = self._job(specs, duration=duration, channels=channels, rate=rate)
        result = analyze_audio_job(job, config=config)
        package = json.loads(Path(result["output_path"]).read_text(encoding="utf-8"))
        return job, result, package

    def test_completely_silent_audio_has_no_events_and_counts_silence(self):
        _, result, package = self._analyze([(0, 3, silence(3))])
        self.assertEqual(result["event_count"], 0)
        self.assertEqual(package["status"], "no_meaningful_audio_events")
        self.assertGreater(package["chunk_statuses"][0]["silent_windows"], 0)

    def test_constant_low_volume_audio_has_no_events(self):
        _, result, _ = self._analyze([(0, 3, tone(3, .004))])
        self.assertEqual(result["event_count"], 0)

    def test_constant_high_volume_audio_is_absorbed_by_adaptive_baseline(self):
        _, result, _ = self._analyze([(0, 4, tone(4, .72))])
        self.assertEqual(result["event_count"], 0)

    def test_sudden_isolated_spike_is_weak_and_warned(self):
        samples = silence(10) + tone(.1, .9) + silence(2)
        _, _, package = self._analyze([(0, 12.1, samples)])
        event = package["events"][0]
        self.assertEqual(event["evidence_strength"], "weak")
        self.assertIn("brief_audio_transient", event["quality_warnings"])
        self.assertIn(event["category"], {"short_audio_burst", "sudden_energy_change"})

    def test_sustained_high_energy_gets_persistence_evidence(self):
        samples = silence(10) + tone(2, .6) + silence(2)
        _, _, package = self._analyze([(0, 14, samples)])
        event = next(event for event in package["events"] if event["category"] == "sustained_high_energy")
        self.assertEqual(event["evidence_strength"], "strong")
        self.assertIn("sustained_activity", {reason["code"] for reason in event["selection_reasons"]})

    def test_sudden_energy_drop_is_detected_as_activity_not_semantics(self):
        samples = tone(10, .5) + silence(2)
        _, _, package = self._analyze([(0, 12, samples)])
        event = next(event for event in package["events"] if event["category"] == "sudden_energy_change")
        self.assertIn("sudden_energy_change", {reason["code"] for reason in event["selection_reasons"]})
        self.assertEqual(event["evidence_strength"], "weak")

    def test_gradually_changing_recording_volume_is_deterministic(self):
        samples = array.array("h")
        seconds = 15
        for index in range(seconds * RATE):
            amplitude = .01 + .35 * index / (seconds * RATE)
            samples.append(round(amplitude * math.sin(2 * math.pi * 330 * index / RATE) * 32767))
        _, _, first = self._analyze([(0, seconds, samples)])
        _, _, second = self._analyze([(0, seconds, samples)])
        self.assertEqual(first["events"], second["events"])
        self.assertTrue(all(0 <= event["audio_score"] <= 100 for event in first["events"]))

    def test_repeated_bursts_remain_distinct_events(self):
        samples = silence(10)
        for _ in range(3):
            samples += tone(.2, .75)
            samples += silence(.8)
        samples += silence(1)
        _, _, package = self._analyze([(0, len(samples) / RATE, samples)])
        self.assertGreaterEqual(len(package["events"]), 2)

    def test_music_like_continuous_tone_mix_is_not_event_by_itself(self):
        samples = array.array("h")
        for index in range(14 * RATE):
            value = .14 * math.sin(2 * math.pi * 220 * index / RATE) + .08 * math.sin(2 * math.pi * 330 * index / RATE)
            samples.append(round(value * 32767))
        _, result, _ = self._analyze([(0, 14, samples)])
        self.assertEqual(result["event_count"], 0)

    def test_clipped_activity_has_quality_warning(self):
        samples = silence(10) + tone(1, 1.2, clipped=True) + silence(1)
        _, _, package = self._analyze([(0, 12, samples)])
        event = package["events"][0]
        self.assertIn("clipped_audio", event["quality_warnings"])
        self.assertLessEqual(event["features"]["clipped_fraction"], 1)

    def test_very_short_audio_is_supported(self):
        _, result, package = self._analyze([(0, .03, tone(.03, .1))])
        self.assertEqual(result["status"], "no_meaningful_audio_events")
        self.assertEqual(package["chunk_statuses"][0]["windows_processed"], 1)

    def test_missing_audio_chunk_is_partial_and_preserved(self):
        job = self._job([(0, 1, silence(1))])
        (job / "audio" / "chunk-00000.wav").unlink()
        result = analyze_audio_job(job)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["invalid_chunks"], 1)
        self.assertIn("audio_chunk_missing_or_path_invalid", {item["code"] for item in result["analysis_warnings"]})

    def test_corrupted_audio_checksum_is_rejected(self):
        job = self._job([(0, 1, tone(1, .1))])
        (job / "audio" / "chunk-00000.wav").write_bytes(b"corrupt")
        result = analyze_audio_job(job)
        self.assertEqual(result["status"], "partial")
        self.assertIn("audio_chunk_checksum_mismatch", {item["code"] for item in result["analysis_warnings"]})

    def test_invalid_wav_metadata_is_reported_without_rewriting_audio(self):
        job = self._job([(0, 1, silence(1))], channels=2)
        path = job / "audio" / "chunk-00000.wav"
        original = path.read_bytes()
        result = analyze_audio_job(job)
        self.assertEqual(result["invalid_chunks"], 1)
        self.assertEqual(path.read_bytes(), original)
        self.assertIn("audio_wav_invalid", {item["code"] for item in result["analysis_warnings"]})

    def test_event_crossing_audio_chunk_boundary_is_emitted_once(self):
        first = silence(.8) + tone(.2, .7)
        second = tone(.3, .7) + silence(.7)
        job = self._job([(100, 101, first), (101, 102, second)])
        result = analyze_audio_job(job)
        package = json.loads(Path(result["output_path"]).read_text())
        self.assertEqual(len(package["events"]), 1)
        event = package["events"][0]
        self.assertEqual(event["chunk_ids"], ["chunk-00000", "chunk-00001"])
        self.assertAlmostEqual(event["start_seconds"], 100.8, delta=.1)
        self.assertLessEqual(event["start_seconds"], event["peak_timestamp_seconds"])
        self.assertLessEqual(event["peak_timestamp_seconds"], event["end_seconds"])

    def test_absolute_timestamps_include_chunk_offset(self):
        samples = silence(1) + tone(.2, .8) + silence(.8)
        _, _, package = self._analyze([(42, 44, samples)])
        event = package["events"][0]
        self.assertGreaterEqual(event["start_seconds"], 42)
        self.assertGreaterEqual(event["peak_timestamp_seconds"], 43)
        self.assertLess(event["peak_timestamp_seconds"], 43.1)

    def test_resume_reuses_checkpoint_without_duplicate_events(self):
        samples = silence(10) + tone(.2, .8) + silence(1)
        job = self._job([(0, 11.2, samples)])
        first = analyze_audio_job(job)
        second = analyze_audio_job(job)
        self.assertEqual(first["event_count"], second["event_count"])
        self.assertEqual(second["processed_chunks"], 0)
        self.assertEqual(second["reused_chunks"], 1)

    def test_corrupted_event_checkpoint_is_recovered(self):
        samples = silence(10) + tone(.2, .8) + silence(1)
        job = self._job([(0, 11.2, samples)])
        first = analyze_audio_job(job)
        checkpoint = job / "highlights" / "audio-analysis" / "chunks" / "chunk-00000.json"
        checkpoint.write_text("broken", encoding="utf-8")
        recovered = analyze_audio_job(job)
        self.assertEqual(recovered["processed_chunks"], 1)
        self.assertEqual(recovered["event_count"], first["event_count"])

    def test_configuration_change_invalidates_checkpoint(self):
        job = self._job([(0, 1, silence(1))])
        analyze_audio_job(job)
        changed = analyze_audio_job(job, config=AudioAnalysisConfig(minimum_event_score=31))
        self.assertEqual(changed["processed_chunks"], 1)
        self.assertEqual(changed["reused_chunks"], 0)

    def test_chunk_offset_change_invalidates_checkpoint(self):
        job = self._job([(0, 1, silence(1))])
        analyze_audio_job(job)
        manifest_path = job / "job.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["source"]["duration_seconds"] = 1.1
        manifest["chunks"][0]["start_seconds"] = .1
        manifest["chunks"][0]["end_seconds"] = 1.1
        write_manifest(manifest_path, manifest)
        changed = analyze_audio_job(job)
        self.assertEqual(changed["processed_chunks"], 1)
        self.assertEqual(changed["reused_chunks"], 0)

    def test_algorithm_version_change_invalidates_checkpoint(self):
        job = self._job([(0, 1, silence(1))])
        analyze_audio_job(job)
        with patch.object(audio_analysis, "AUDIO_ANALYZER_VERSION", "0.1.3"):
            changed = analyze_audio_job(job)
        self.assertEqual(changed["processed_chunks"], 1)
        self.assertEqual(changed["reused_chunks"], 0)

    def test_schema_version_change_invalidates_checkpoint(self):
        job = self._job([(0, 1, silence(1))])
        analyze_audio_job(job)
        with patch.object(audio_analysis, "AUDIO_EVENT_SCHEMA_VERSION", "1.1"):
            changed = analyze_audio_job(job)
        self.assertEqual(changed["processed_chunks"], 1)
        self.assertEqual(changed["reused_chunks"], 0)

    def test_source_identity_change_invalidates_checkpoint(self):
        job = self._job([(0, 1, silence(1))])
        analyze_audio_job(job)
        manifest_path = job / "job.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["source"]["fingerprint"] = "audio-source-b"
        write_manifest(manifest_path, manifest)
        changed = analyze_audio_job(job)
        self.assertEqual(changed["processed_chunks"], 1)
        self.assertEqual(changed["reused_chunks"], 0)

    def test_audio_checksum_change_invalidates_checkpoint(self):
        job = self._job([(0, 1, silence(1))])
        analyze_audio_job(job)
        path = job / "audio" / "chunk-00000.wav"
        self._wav(path, tone(1, .2))
        manifest_path = job / "job.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["chunks"][0]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        write_manifest(manifest_path, manifest)
        changed = analyze_audio_job(job)
        self.assertEqual(changed["processed_chunks"], 1)
        self.assertEqual(changed["reused_chunks"], 0)

    def test_output_is_deterministic_and_audio_only_signals_are_explicit(self):
        samples = silence(10) + tone(.2, .8) + silence(1)
        job = self._job([(0, 11.2, samples)])
        first = analyze_audio_job(job)
        package1 = json.loads(Path(first["output_path"]).read_text())
        event1 = package1["events"]
        checkpoint = job / "highlights" / "audio-analysis" / "chunks" / "chunk-00000.json"
        checkpoint.unlink()
        second = analyze_audio_job(job)
        package2 = json.loads(Path(second["output_path"]).read_text())
        self.assertEqual(event1, package2["events"])
        self.assertEqual(package2["available_signals"], ["audio"])
        self.assertEqual(package2["unavailable_signals"], ["transcript", "visual"])
        self.assertNotIn("transcript_score", package2["events"][0])
        self.assertNotIn("visual_score", package2["events"][0])
        schema = json.loads((Path(__file__).resolve().parents[1] / "schemas" / "audio-events-v1.schema.json").read_text())
        self.assertEqual(package2["schema_version"], schema["properties"]["schema_version"]["const"])
        self.assertEqual(set(package2["events"][0]), set(schema["$defs"]["event"]["required"]))

    def test_eight_hour_sparse_synthetic_timeline_keeps_memory_bounded(self):
        specs = []
        for index in range(16):
            start = index * 1800.0
            specs.append((start, start + 1.0, silence(1)))
        job = self._job(specs, duration=27_001)
        tracemalloc.start()
        result = analyze_audio_job(job)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        self.assertEqual(result["processed_chunks"], 16)
        self.assertEqual(result["event_count"], 0)
        self.assertLess(peak, 10 * 1024 * 1024)
        self.assertEqual(result["status"], "partial")  # deliberate gaps in this sparse timeline fixture

    def test_no_meaningful_audio_activity_is_a_valid_result(self):
        _, result, package = self._analyze([(0, 2, tone(2, .08))])
        self.assertEqual(result["event_count"], 0)
        self.assertEqual(package["status"], "no_meaningful_audio_events")

    def test_invalid_configuration_is_rejected(self):
        with self.assertRaises(ValueError):
            AudioAnalysisConfig(window_seconds=.10003)


if __name__ == "__main__":
    unittest.main()

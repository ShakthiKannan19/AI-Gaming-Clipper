from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

from ai_gaming_clipper.jobs.manifest import write_manifest, read_manifest
from ai_gaming_clipper.transcription.faster_whisper import (
    TranscriptionConfig,
    TranscriptionError,
    _convert_segments,
    _validate_transcript_document,
    iter_transcript_segments,
    transcribe_job,
)


class FakeModel:
    def __init__(self, per_path=None):
        self.calls = []
        self.per_path = per_path or {}

    def transcribe(self, path, **kwargs):
        self.calls.append((path, kwargs))
        result = self.per_path.get(Path(path).name, [])
        if isinstance(result, BaseException):
            raise result
        return iter(result), SimpleNamespace(
            language="ta", language_probability=0.92, duration_after_vad=1.0
        )


class TranscriptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="clipper transcription ")
        self.root = Path(self.tmp.name)
        self.job_dir = self.root / "jobs" / "job-a"
        self.audio_dir = self.job_dir / "audio"
        self.audio_dir.mkdir(parents=True)
        self.config = TranscriptionConfig(
            model_name="test-model", model_revision="test-revision"
        )
        self.write_manifest(chunks=[])

    def tearDown(self):
        self.tmp.cleanup()

    def write_manifest(self, chunks):
        write_manifest(self.job_dir / "job.json", {
            "schema_version": 1,
            "job_id": "job-a",
            "state": "audio_ready",
            "stage": "audio_extraction",
            "source": {"fingerprint": "source-fingerprint", "duration_seconds": 2.0},
            "chunks": chunks,
            "errors": [],
        })

    def write_wav(self, name, start, end):
        path = self.audio_dir / name
        frames = round((end - start) * 16000)
        with wave.open(str(path), "wb") as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(16000)
            stream.writeframes(b"\0\0" * frames)
        return path

    def set_chunks(self, spans):
        chunks = []
        for index, (start, end) in enumerate(spans):
            path = self.write_wav(f"chunk-{index:05d}.wav", start, end)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            chunks.append({
                "index": index, "start_seconds": start, "end_seconds": end,
                "path": str(path), "sha256": digest, "status": "complete",
            })
        self.write_manifest(chunks)
        return chunks

    def loader(self, model):
        return lambda _config, _cache: model

    def run_job(self, model, *, config=None, **kwargs):
        return transcribe_job(
            self.job_dir, config=config or self.config, model_loader=self.loader(model),
            model_cache=self.root / "model-cache", **kwargs,
        )

    def segment(self, start, end, text="தமிழ் English", words=None):
        return SimpleNamespace(
            start=start, end=end, text=text, words=words,
            avg_logprob=-0.2, no_speech_prob=0.01, compression_ratio=1.1,
        )

    def test_configuration_defaults_and_validation(self):
        default = TranscriptionConfig()
        self.assertEqual((default.language, default.task, default.device, default.compute_type), ("en", "transcribe", "cpu", "int8"))
        self.assertEqual((default.cpu_threads, default.num_workers, default.word_timestamps), (4, 1, True))
        self.assertEqual(TranscriptionConfig(language="ta").language, "ta")
        for kwargs in (
            {"task": "translate"}, {"device": "cuda"}, {"compute_type": "float16"},
            {"cpu_threads": 0}, {"num_workers": 2}, {"language": "Tamil"},
            {"vad_parameters": {"bad": object()}},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                TranscriptionConfig(**kwargs)

    def test_missing_audio_chunk(self):
        self.write_manifest(chunks=[{"index": 0, "start_seconds": 0, "end_seconds": 1, "path": str(self.audio_dir / "missing.wav"), "sha256": "x", "status": "complete"}])
        with self.assertRaisesRegex(TranscriptionError, "missing or empty"):
            self.run_job(FakeModel())

    def test_invalid_audio_chunk_and_checksum(self):
        path = self.audio_dir / "bad.wav"
        path.write_bytes(b"invalid wav" + b"\0" * 40)
        self.write_manifest(chunks=[{"index": 0, "start_seconds": 0, "end_seconds": 1, "path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "status": "complete"}])
        with self.assertRaisesRegex(TranscriptionError, "Invalid WAV"):
            self.run_job(FakeModel())
        valid = self.write_wav("valid.wav", 0, 1)
        self.write_manifest(chunks=[{"index": 0, "start_seconds": 0, "end_seconds": 1, "path": str(valid), "sha256": "0" * 64, "status": "complete"}])
        with self.assertRaisesRegex(TranscriptionError, "checksum mismatch"):
            self.run_job(FakeModel())

    def test_model_initialization_failure(self):
        self.set_chunks([(0, 1)])
        def fail(_config, _cache):
            raise RuntimeError("model files unavailable")
        with self.assertRaisesRegex(TranscriptionError, "initialize.*model files unavailable"):
            transcribe_job(self.job_dir, config=self.config, model_loader=fail, model_cache=self.root / "cache")

    def test_empty_and_silent_audio_produce_empty_transcript(self):
        self.set_chunks([(0, 1)])
        model = FakeModel()
        result = self.run_job(model)
        self.assertEqual(result["segments"], 0)
        doc = json.loads((self.job_dir / "transcripts" / "chunk-00000.json").read_text())
        self.assertEqual(doc["segments"], [])
        self.assertEqual(doc["processing"]["status"], "complete")

    def test_mixed_tamil_english_text_and_confidence_metrics_preserved(self):
        self.set_chunks([(0, 1)])
        word = SimpleNamespace(start=0.1, end=0.5, word="GTA", probability=0.88)
        model = FakeModel({"chunk-00000.wav": [self.segment(0.1, 0.6, "இங்க பாரு, GTA fast போகுது", [word])]})
        self.run_job(model)
        doc = json.loads((self.job_dir / "transcripts" / "chunk-00000.json").read_text())
        seg = doc["segments"][0]
        self.assertEqual(seg["text"], "இங்க பாரு, GTA fast போகுது")
        self.assertEqual(seg["words"][0]["text"], "GTA")
        self.assertEqual(seg["words"][0]["probability"], 0.88)
        self.assertEqual(seg["metrics"]["avg_logprob"], -0.2)
        self.assertEqual(doc["configuration"]["task"], "transcribe")

    def test_english_text_and_word_timestamps_are_preserved(self):
        self.set_chunks([(0, 1)])
        words = [
            SimpleNamespace(start=0.1, end=0.35, word=" Hello", probability=0.97),
            SimpleNamespace(start=0.35, end=0.8, word=" gamer!", probability=0.94),
        ]
        model = FakeModel({"chunk-00000.wav": [self.segment(0.1, 0.8, " Hello gamer!", words)]})
        self.run_job(model, config=TranscriptionConfig(model_name="test-model", model_revision="test-revision"))
        doc = json.loads((self.job_dir / "transcripts" / "chunk-00000.json").read_text())
        segment = doc["segments"][0]
        self.assertEqual(model.calls[0][1]["language"], "en")
        self.assertEqual(doc["configuration"]["language"], "en")
        self.assertEqual(segment["text"], " Hello gamer!")
        self.assertEqual([word["text"] for word in segment["words"]], [" Hello", " gamer!"])
        self.assertEqual([(word["start_seconds"], word["end_seconds"]) for word in segment["words"]], [(0.1, 0.35), (0.35, 0.8)])

    def test_zero_duration_word_timestamp_is_preserved_without_fabrication(self):
        converted = _convert_segments(
            [self.segment(0.1, 0.9, " picked up-", [SimpleNamespace(start=0.9, end=0.9, word="-", probability=0.5)])],
            chunk_id="chunk-00000", chunk_index=0, chunk_start=0.0,
            chunk_end=1.0, source_duration=1.0,
        )
        self.assertEqual(converted[0]["words"][0]["text"], "-")
        self.assertEqual(converted[0]["words"][0]["start_seconds"], 0.9)
        self.assertEqual(converted[0]["words"][0]["end_seconds"], 0.9)
        _validate_transcript_document(self._transcript_document(converted, language="en"))

    def test_english_default_invalidates_tamil_checkpoint(self):
        self.set_chunks([(0, 1)])
        tamil_model = FakeModel({"chunk-00000.wav": [self.segment(0.1, 0.8, "வணக்கம்") ]})
        tamil_config = TranscriptionConfig(model_name="test-model", model_revision="test-revision", language="ta")
        first = self.run_job(tamil_model, config=tamil_config)
        self.assertEqual(first["processed_chunks"], 1)

        english_model = FakeModel({"chunk-00000.wav": [self.segment(0.1, 0.8, " Hello gamer!") ]})
        second = self.run_job(english_model, config=TranscriptionConfig(model_name="test-model", model_revision="test-revision"))
        self.assertEqual(second["processed_chunks"], 1)
        self.assertEqual(english_model.calls[0][1]["language"], "en")
        doc = json.loads((self.job_dir / "transcripts" / "chunk-00000.json").read_text())
        self.assertEqual(doc["configuration"]["language"], "en")
        self.assertEqual(doc["segments"][0]["text"], " Hello gamer!")

    def _transcript_document(self, segments, *, language="en"):
        return {
            "schema_version": "1.0",
            "job_id": "job-a",
            "source": {"identity": "source-fingerprint", "duration_seconds": 2.0},
            "model": {"name": "test-model", "revision": "test-revision", "package": "faster-whisper", "package_version": "1.2.1"},
            "configuration": TranscriptionConfig(model_name="test-model", model_revision="test-revision", language=language).as_dict(),
            "chunk": {"chunk_id": "chunk-00000", "start_seconds": 0.0, "end_seconds": 1.0, "audio_sha256": "0" * 64},
            "processing": {"status": "complete", "completed_at": "2026-01-01T00:00:00+00:00", "language": language, "language_probability": 1.0, "duration_after_vad_seconds": 1.0},
            "segments": segments,
        }

    def test_absolute_timestamp_conversion_and_missing_word_times(self):
        converted = _convert_segments(
            [self.segment(0.25, 0.75, "Tamil English", words=None)],
            chunk_id="chunk-00001", chunk_index=1, chunk_start=10.0,
            chunk_end=11.0, source_duration=20.0,
        )
        self.assertEqual((converted[0]["start_seconds"], converted[0]["end_seconds"]), (10.25, 10.75))
        self.assertIsNone(converted[0]["words"])

    def test_out_of_range_and_nonchronological_timestamps_rejected(self):
        for segments in (
            [self.segment(-0.1, 0.2)], [self.segment(0.1, 1.1)],
            [self.segment(0.5, 0.6), self.segment(0.2, 0.3)],
        ):
            with self.subTest(segments=segments), self.assertRaises(TranscriptionError):
                _convert_segments(segments, chunk_id="chunk-00000", chunk_index=0, chunk_start=0, chunk_end=1, source_duration=2)

    def test_out_of_source_manifest_offsets_rejected(self):
        path = self.write_wav("too-long.wav", 0, 1)
        self.write_manifest(chunks=[{"index": 0, "start_seconds": 1.5, "end_seconds": 2.5, "path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "status": "complete"}])
        with self.assertRaisesRegex(TranscriptionError, "invalid source offsets"):
            self.run_job(FakeModel())

    def test_sequential_chunks_offset_and_single_model_load(self):
        self.set_chunks([(0, 1), (1, 2)])
        model = FakeModel({
            "chunk-00000.wav": [self.segment(0.7, 1.0, "end phrase")],
            "chunk-00001.wav": [self.segment(0.0, 0.3, "start phrase")],
        })
        result = self.run_job(model)
        self.assertEqual(result["processed_chunks"], 2)
        self.assertEqual(len(model.calls), 2)
        docs = [json.loads(p.read_text()) for p in sorted((self.job_dir / "transcripts").glob("*.json"))]
        self.assertEqual(docs[1]["segments"][0]["start_seconds"], 1.0)
        self.assertEqual(docs[1]["segments"][0]["end_seconds"], 1.3)

    def test_interruption_and_checkpoint_resume(self):
        self.set_chunks([(0, 1), (1, 2)])
        first = FakeModel({"chunk-00000.wav": [self.segment(0.1, 0.2, "done")], "chunk-00001.wav": KeyboardInterrupt()})
        with self.assertRaises(KeyboardInterrupt):
            self.run_job(first)
        self.assertEqual(read_manifest(self.job_dir / "job.json")["transcription"]["status"], "interrupted")
        second = FakeModel({"chunk-00001.wav": [self.segment(0.1, 0.2, "resumed")]})
        result = self.run_job(second)
        self.assertEqual(result["processed_chunks"], 1)
        self.assertEqual(result["skipped_chunks"], 1)
        self.assertEqual([Path(call[0]).name for call in second.calls], ["chunk-00001.wav"])

    def test_transcription_failure_preserves_prior_chunk_and_recovers(self):
        self.set_chunks([(0, 1), (1, 2)])
        first = FakeModel({"chunk-00000.wav": [self.segment(0.1, 0.2, "kept")], "chunk-00001.wav": RuntimeError("decode failed")})
        with self.assertRaisesRegex(TranscriptionError, "Transcription failed"):
            self.run_job(first)
        manifest = read_manifest(self.job_dir / "job.json")
        self.assertEqual(manifest["transcription"]["status"], "failed")
        self.assertIn("chunk-00000", manifest["transcription"]["chunks"])
        resumed = FakeModel({"chunk-00001.wav": [self.segment(0.1, 0.2, "recovered")]})
        result = self.run_job(resumed)
        self.assertEqual((result["processed_chunks"], result["skipped_chunks"]), (1, 1))
        self.assertEqual([Path(call[0]).name for call in resumed.calls], ["chunk-00001.wav"])

    def test_corrupt_checkpoint_is_reprocessed(self):
        self.set_chunks([(0, 1)])
        model = FakeModel({"chunk-00000.wav": [self.segment(0.1, 0.2, "first")]})
        self.run_job(model)
        transcript_path = self.job_dir / "transcripts" / "chunk-00000.json"
        transcript_path.write_text("{corrupt")
        second = FakeModel({"chunk-00000.wav": [self.segment(0.2, 0.3, "recovered")]})
        result = self.run_job(second)
        self.assertEqual(result["processed_chunks"], 1)
        self.assertEqual(json.loads(transcript_path.read_text())["segments"][0]["text"], "recovered")

    def test_changed_model_configuration_invalidates_completed_chunks(self):
        self.set_chunks([(0, 1)])
        self.run_job(FakeModel({"chunk-00000.wav": [self.segment(0.1, 0.2, "old config")] }))
        changed = TranscriptionConfig(model_name="other-model", model_revision="other-revision")
        model = FakeModel({"chunk-00000.wav": [self.segment(0.2, 0.3, "new config")]})
        result = transcribe_job(self.job_dir, config=changed, model_loader=self.loader(model), model_cache=self.root / "model-cache")
        self.assertEqual(result["processed_chunks"], 1)
        doc = json.loads((self.job_dir / "transcripts" / "chunk-00000.json").read_text())
        self.assertEqual(doc["model"]["name"], "other-model")
        self.assertEqual(doc["segments"][0]["text"], "new config")

    def test_changed_source_identity_invalidates_completed_chunks(self):
        self.set_chunks([(0, 1)])
        self.run_job(FakeModel({"chunk-00000.wav": [self.segment(0.1, 0.2, "old source")] }))
        manifest = read_manifest(self.job_dir / "job.json")
        manifest["source"]["fingerprint"] = "different-source-fingerprint"
        write_manifest(self.job_dir / "job.json", manifest)
        model = FakeModel({"chunk-00000.wav": [self.segment(0.2, 0.3, "new source")]})
        result = self.run_job(model)
        doc = json.loads((self.job_dir / "transcripts" / "chunk-00000.json").read_text())
        self.assertEqual(result["processed_chunks"], 1)
        self.assertEqual(doc["source"]["identity"], "different-source-fingerprint")

    def test_duplicate_seam_segment_is_marked_and_filtered(self):
        self.set_chunks([(0, 1), (1, 2)])
        model = FakeModel({
            "chunk-00000.wav": [self.segment(0.8, 1.0, "same phrase")],
            "chunk-00001.wav": [self.segment(0.0, 0.2, "same phrase")],
        })
        self.run_job(model)
        unique = list(iter_transcript_segments(self.job_dir))
        all_segments = list(iter_transcript_segments(self.job_dir, include_duplicates=True))
        self.assertEqual(len(unique), 1)
        self.assertEqual(len(all_segments), 2)
        self.assertEqual(all_segments[1]["duplicate_of"], all_segments[0]["segment_id"])
        raw_second = json.loads((self.job_dir / "transcripts" / "chunk-00001.json").read_text())
        self.assertEqual(len(raw_second["segments"]), 1)

    def test_json_transcript_schema_contract(self):
        self.set_chunks([(0, 1)])
        model = FakeModel({"chunk-00000.wav": [self.segment(0.1, 0.2, "valid")]})
        self.run_job(model)
        doc = json.loads((self.job_dir / "transcripts" / "chunk-00000.json").read_text())
        _validate_transcript_document(doc)
        bad = dict(doc)
        bad["unexpected"] = True
        with self.assertRaises(TranscriptionError):
            _validate_transcript_document(bad)
        schema = json.loads((Path(__file__).parents[1] / "schemas" / "transcript-v1.schema.json").read_text())
        self.assertEqual(schema["properties"]["schema_version"]["const"], "1.0")
        self.assertEqual(set(schema["required"]), set(doc))
        invalid = json.loads(json.dumps(doc))
        invalid["segments"][0]["words"] = "not-an-array"
        with self.assertRaises(TranscriptionError):
            _validate_transcript_document(invalid)

    def test_audio_chunk_metadata_and_sha_are_checkpointed(self):
        chunks = self.set_chunks([(0, 1)])
        self.run_job(FakeModel())
        manifest = read_manifest(self.job_dir / "job.json")
        checkpoint = manifest["transcription"]["chunks"]["chunk-00000"]
        self.assertEqual(checkpoint["audio_sha256"], chunks[0]["sha256"])
        self.assertEqual(checkpoint["status"], "complete")
        self.assertEqual(manifest["state"], "transcribed")


if __name__ == "__main__":
    unittest.main()

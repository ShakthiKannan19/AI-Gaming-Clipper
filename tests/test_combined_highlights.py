from __future__ import annotations

import hashlib
import json
import tempfile
import tracemalloc
import unittest
from pathlib import Path

from ai_gaming_clipper.highlights.combined import (
    CombinedAnalysisConfig, CombinedAnalysisError, ScoreWeights, _canonical_hash,
    combine_highlight_events,
)
from ai_gaming_clipper.jobs.manifest import write_manifest

IDENTITY = "test-source-identity"
SOURCE_SHA = "a" * 64
DURATION = 120.0


def event(signal: str, t: float, *, score: float = 80, strength: str = "strong", event_id: str | None = None,
          start: float | None = None, end: float | None = None, category: str | None = None,
          warnings: list[str] | None = None, text: str = "We made it, let's go!") -> dict:
    start = t - 0.5 if start is None else start
    end = t + 0.5 if end is None else end
    event_id = event_id or {"transcript": "te-", "audio": "ae-", "visual": "ve-"}[signal] + hashlib.md5(f"{signal}-{t}-{score}".encode()).hexdigest()[:16]
    base = {"event_id": event_id, "source_identity": IDENTITY, "start_seconds": start, "end_seconds": end,
            "category": category or {"transcript": "celebration", "audio": "sustained_high_energy", "visual": "sustained_visual_activity"}[signal],
            "evidence_strength": strength, "selection_reasons": [{"code": "test_signal", "detail": "Synthetic test evidence."}],
            "quality_warnings": warnings or []}
    if signal == "transcript":
        base.update({"transcript_score": score, "trigger_start_seconds": t - .1, "trigger_end_seconds": t + .1,
                     "transcript_context": [{"segment_id": f"seg-{event_id}", "start_seconds": max(0, t - 3),
                                             "end_seconds": min(DURATION, t + 3), "text": text}],
                     "evidence": [{"code": "celebration_phrase", "start_seconds": t - .1, "end_seconds": t + .1, "score": score / 100}]})
    else:
        base.update({"peak_timestamp_seconds": t, "features": {"test_value": 1.0},
                     f"{signal}_score": score})
    return base


class CombinedHighlightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clipper combined ")
        self.root = Path(self.temp.name)
        self.job_counter = 0
        self.job = self._job(DURATION)

    def tearDown(self):
        self.temp.cleanup()

    def _job(self, duration: float, *, signals: dict[str, list[dict]] | None = None,
             unavailable: set[str] | None = None, signal_chunks: dict[str, list[list[dict]]] | None = None) -> Path:
        signals = signals or {}
        unavailable = unavailable or set()
        self.job_counter += 1
        root = self.root / f"job-{self.job_counter:03d}"
        root.mkdir(parents=True, exist_ok=True)
        transcript_doc = root / "transcripts" / "chunk-00000.json"
        transcript_doc.parent.mkdir(parents=True, exist_ok=True)
        transcript_doc.write_text(json.dumps({"schema_version": "1.0", "segments": []}))
        transcript_sha = hashlib.sha256(transcript_doc.read_bytes()).hexdigest()
        audio_sha = "b" * 64
        manifest = {"schema_version": 1, "job_id": "combined-job", "state": "complete", "stage": "transcription",
                    "source": {"path": str(root / "source.mp4"), "fingerprint": IDENTITY, "duration_seconds": duration},
                    "chunks": [{"index": 0, "start_seconds": 0.0, "end_seconds": duration, "sha256": audio_sha, "status": "complete"}],
                    "transcription": {"status": "complete", "configuration": {"language": "en", "task": "transcribe"},
                                      "chunks": {"chunk-00000": {"status": "complete", "document_sha256": transcript_sha, "path": str(transcript_doc)}}}}
        write_manifest(root / "job.json", manifest)
        defaults = {s: list(signals.get(s, [])) for s in ("transcript", "audio", "visual")}
        for signal in ("transcript", "audio", "visual"):
            if signal in unavailable:
                continue
            folder, package_name, schema, analyzer_name, version = {
                "transcript": ("transcript-analysis", "transcript-events-v1.json", "1.1", "transcript-highlight-analysis", "0.2.1"),
                "audio": ("audio-analysis", "audio-events-v1.json", "1.0", "adaptive-audio-activity", "0.1.2"),
                "visual": ("visual-analysis", "visual-events-v1.json", "1.0", "sparse-visual-activity", "0.1.2"),
            }[signal]
            config_hash = hashlib.sha256(f"{signal}-config".encode()).hexdigest()
            chunks = signal_chunks.get(signal) if signal_chunks else None
            if not chunks:
                chunks = [defaults[signal]]
            base = root / "highlights" / folder
            (base / "chunks").mkdir(parents=True, exist_ok=True)
            chunk_statuses = []
            package_events = []
            for index, chunk_events in enumerate(chunks):
                chunk_id = f"chunk-{index:05d}"
                chunk_statuses.append({"chunk_id": chunk_id, "status": "processed"})
                package_events.extend(chunk_events)
                cp = {"status": "complete", "events": chunk_events}
                if signal == "transcript":
                    cp.update({"source_identity": IDENTITY, "chunk_id": chunk_id,
                               "transcript_sha256": transcript_sha, "config_sha256": config_hash})
                elif signal == "audio":
                    state = {"state": index}
                    cp.update({"schema_version": schema, "algorithm_version": version, "source_identity": IDENTITY,
                               "source_duration_seconds": duration, "chunk_id": chunk_id,
                               "chunk_start_seconds": 0.0, "chunk_end_seconds": duration, "audio_sha256": audio_sha,
                               "config_sha256": config_hash, "next_state": state,
                               "next_state_sha256": _canonical_hash(state)})
                else:
                    state = {"state": index}
                    cp.update({"schema_version": schema, "algorithm_version": version, "source_identity": IDENTITY,
                               "source_sha256": SOURCE_SHA, "config_sha256": config_hash,
                               "chunk_id": chunk_id, "start_seconds": 0.0, "end_seconds": duration,
                               "next_state": state, "next_state_sha256": _canonical_hash(state)})
                (base / "chunks" / f"{chunk_id}.json").write_text(json.dumps(cp, ensure_ascii=False))
            package = {"schema_version": schema, "analysis_stage": f"{signal}_analysis", "job_id": "combined-job",
                       "source": {"identity": IDENTITY, "duration_seconds": duration},
                       "analyzer": {"name": analyzer_name, "version": version, "config_sha256": config_hash,
                                    "configuration": {"chunk_seconds": int(duration) + 1} if signal == "visual" else {}},
                       "available_signals": [signal], "unavailable_signals": [s for s in ("transcript", "audio", "visual") if s != signal],
                       "chunk_statuses": chunk_statuses, "events": package_events,
                       "status": "complete", "analysis_warnings": []}
            if signal == "visual":
                package["source"]["sha256"] = SOURCE_SHA
            (base / package_name).write_text(json.dumps(package, ensure_ascii=False))
        return root

    def _run(self, job=None, config=None, output="candidates.json"):
        job = job or self.job
        return combine_highlight_events(job, config=config,
                                        output_path=job / "highlights" / "combined-analysis" / output,
                                        rejected_path=job / "highlights" / "combined-analysis" / output.replace(".json", "-rejected.json"))

    def _package(self, result):
        return json.loads(Path(result["output_path"]).read_text())

    def test_weights_validate_and_offer_both_design_configurations(self):
        self.assertEqual(ScoreWeights().as_dict(), {"transcript": .4, "audio": .3, "visual": .2, "context": .1})
        self.assertEqual(ScoreWeights.lower_visual().as_dict(), {"transcript": .4, "audio": .35, "visual": .15, "context": .1})
        with self.assertRaises(ValueError):
            ScoreWeights(transcript=.4, audio=.3, visual=.4, context=.1)
        with self.assertRaises(ValueError):
            CombinedAnalysisConfig(min_combined_score=101)
        with self.assertRaises(ValueError):
            CombinedAnalysisConfig(min_clip_seconds=61)

    def test_strong_multimodal_event_correlates_once_and_is_explainable(self):
        signals = {s: [event(s, 60, score=85, strength="strong")] for s in ("transcript", "audio", "visual")}
        job = self._job(DURATION, signals=signals)
        result = self._run(job)
        pkg = self._package(result)
        self.assertEqual(result["input_event_counts"], {"transcript": 1, "audio": 1, "visual": 1})
        self.assertEqual(result["correlated_event_groups"], 1)
        self.assertEqual(len(pkg["candidates"]), 1)
        c = pkg["candidates"][0]
        self.assertEqual(len(c["supporting_event_ids"]), 3)
        self.assertEqual(c["evidence_strength"], "strong")
        self.assertEqual(c["ranking_position"], 1)
        self.assertTrue(all(20 <= c[k] <= 60 for k in ("duration_seconds",)))

    def test_weak_single_modality_is_capped_and_rejected(self):
        job = self._job(DURATION, signals={"transcript": [event("transcript", 60, score=20, strength="weak")]},
                        unavailable={"audio", "visual"})
        result = self._run(job)
        self.assertEqual(result["status"], "no_meaningful_highlights")
        self.assertEqual(result["missing_signals"], ["audio", "visual"])
        self.assertGreaterEqual(result["rejected_candidates"], 1)
        rejected = json.loads(Path(result["rejected_output_path"]).read_text())
        self.assertTrue(rejected["rejected"])

    def test_meaningful_nonverbal_audio_visual_event_is_supported(self):
        job = self._job(DURATION, signals={"audio": [event("audio", 60, score=78, strength="strong")],
                                           "visual": [event("visual", 62, score=76, strength="strong")]},
                        unavailable={"transcript"})
        result = self._run(job)
        c = self._package(result)["candidates"][0]
        self.assertEqual(c["category"], "mixed")
        self.assertIn("transcript", c["missing_signals"])
        self.assertIsNone(c["signal_scores"]["transcript"])
        self.assertEqual(set(c["supporting_event_ids"]), {event("audio", 60, score=78, strength="strong")["event_id"], event("visual", 62, score=76, strength="strong")["event_id"]})

    def test_quiet_meaningful_dialogue_survives_when_other_signals_have_zero_events(self):
        job = self._job(DURATION, signals={"transcript": [event("transcript", 60, score=82, strength="strong")],
                                           "audio": [], "visual": []})
        result = self._run(job)
        c = self._package(result)["candidates"][0]
        self.assertEqual(c["signal_scores"]["audio"], 0)
        self.assertEqual(c["signal_scores"]["visual"], 0)
        self.assertEqual(c["missing_signals"], [])
        self.assertEqual(c["transcript_context"]["text"], "We made it, let's go!")

    def test_missing_signal_is_null_while_available_empty_signal_is_zero(self):
        job = self._job(DURATION, signals={"transcript": [event("transcript", 60, score=82, strength="strong")],
                                           "audio": []}, unavailable={"visual"})
        result = self._run(job)
        c = self._package(result)["candidates"][0]
        self.assertEqual(c["signal_scores"]["audio"], 0)
        self.assertIsNone(c["signal_scores"]["visual"])
        self.assertIn("visual", c["missing_signals"])

    def test_weak_flash_does_not_corrobate_weak_transcript(self):
        weak_text = event("transcript", 90, score=15, strength="weak")
        flash = event("visual", 90, score=90, strength="moderate", warnings=["brief_flash_candidate"])
        job = self._job(DURATION, signals={"transcript": [weak_text], "audio": [], "visual": [flash]})
        result = self._run(job)
        self.assertEqual(result["status"], "no_meaningful_highlights")

    def test_nearby_unrelated_events_are_not_merged_by_distance_alone(self):
        text = event("transcript", 30, score=85, strength="strong", start=29, end=31)
        sound = event("audio", 47, score=85, strength="strong", start=46, end=48)
        screen = event("visual", 64, score=85, strength="strong", start=63, end=65)
        job = self._job(DURATION, signals={"transcript": [text], "audio": [sound], "visual": [screen]})
        result = self._run(job)
        rejected = json.loads(Path(result["rejected_output_path"]).read_text())
        proposals = [c for c in self._package(result)["candidates"]]
        all_ids = [e for c in proposals for e in c["supporting_event_ids"]]
        self.assertFalse(any({"te-", "ae-", "ve-"}.issubset({i[:3] for i in c["supporting_event_ids"]}) for c in proposals))
        self.assertGreaterEqual(result["rejected_candidates"], 1)

    def test_delayed_commentary_and_cross_modal_events_correlate_within_windows(self):
        signals = {"transcript": [event("transcript", 60, score=90, strength="strong")],
                   "audio": [event("audio", 64.5, score=80, strength="moderate")],
                   "visual": [event("visual", 67.5, score=78, strength="moderate")]}
        job = self._job(DURATION, signals=signals)
        result = self._run(job)
        candidates = self._package(result)["candidates"]
        self.assertTrue(candidates)
        self.assertEqual(len(candidates[0]["supporting_event_ids"]), 3)

    def test_weak_reaction_does_not_correlate_with_nearby_routine_loudness(self):
        text = event("transcript", 60, score=18, strength="weak", category="unexpected_reaction")
        sound = event("audio", 63, score=82, strength="strong", category="sustained_high_energy")
        job = self._job(DURATION, signals={"transcript": [text], "audio": [sound], "visual": []})
        result = self._run(job)
        package = self._package(result)
        self.assertEqual(result["correlated_event_groups"], 2)
        self.assertTrue(all(len(candidate["supporting_event_ids"]) == 1 for candidate in package["candidates"]))

    def test_nonoverlapping_audio_visual_activity_needs_specific_strong_pair(self):
        sound = event("audio", 60, score=50, strength="moderate", category="sustained_high_energy")
        picture = event("visual", 62, score=50, strength="moderate", category="sustained_visual_activity")
        job = self._job(DURATION, signals={"audio": [sound], "visual": [picture]}, unavailable={"transcript"})
        result = self._run(job)
        self.assertEqual(result["correlated_event_groups"], 2)
        self.assertTrue(all(len(candidate["supporting_event_ids"]) == 1 for candidate in self._package(result)["candidates"]))

    def test_same_evidence_ids_are_not_double_counted(self):
        signals = {s: [event(s, 60, score=80, strength="strong")] for s in ("transcript", "audio", "visual")}
        job = self._job(DURATION, signals=signals)
        result = self._run(job)
        self.assertEqual(result["correlated_event_groups"], 1)
        self.assertEqual(result["candidate_proposals"], 1)

    def test_overlapping_candidate_clips_are_suppressed_and_explained(self):
        texts = [event("transcript", t, score=90, strength="strong", text=f"Moment at {t}") for t in (60, 72)]
        job = self._job(DURATION, signals={"transcript": texts}, unavailable={"audio", "visual"})
        result = self._run(job)
        package = self._package(result)
        self.assertLessEqual(len(package["candidates"]), 1)
        rejected = json.loads(Path(result["rejected_output_path"]).read_text())
        self.assertTrue(any(row["reason_code"] == "overlap_suppressed" for row in rejected["rejected"]))

    def test_actual_dialogue_boundary_is_preserved_when_near_candidate_edge(self):
        transcript = event("transcript", 60, score=85, strength="strong")
        transcript["transcript_context"] = [{"segment_id": "dialogue", "start_seconds": 43.0,
                                              "end_seconds": 64.0, "text": "A complete supporting dialogue turn."}]
        job = self._job(DURATION, signals={"transcript": [transcript]}, unavailable={"audio", "visual"})
        result = self._run(job)
        c = self._package(result)["candidates"][0]
        self.assertLessEqual(c["start_seconds"], 43.0)
        self.assertGreaterEqual(c["end_seconds"], 64.0)

    def test_source_boundary_context_is_clamped_and_warned(self):
        job = self._job(DURATION, signals={"transcript": [event("transcript", 4, score=90, strength="strong")]}, unavailable={"audio", "visual"})
        result = self._run(job)
        c = self._package(result)["candidates"][0]
        self.assertEqual(c["start_seconds"], 0)
        self.assertLessEqual(c["end_seconds"], DURATION)
        self.assertIn("source_boundary_context_limited", c["quality_warnings"])

    def test_short_source_follows_no_fabrication_policy(self):
        job = self._job(18, signals={"transcript": [event("transcript", 9, score=95, strength="strong")]}, unavailable={"audio", "visual"})
        result = self._run(job, output="short.json")
        self.assertEqual(result["status"], "no_meaningful_highlights")
        self.assertEqual(self._package(result)["candidates"], [])

    def test_chunk_boundary_evidence_is_correlated_once(self):
        split = 60.0
        signals = {"transcript": [event("transcript", 59.7, score=90, strength="strong")],
                   "audio": [event("audio", 60.2, score=80, strength="moderate")],
                   "visual": [event("visual", 60.4, score=80, strength="moderate")]}
        job = self._job(DURATION, signals=signals)
        result = self._run(job)
        c = self._package(result)["candidates"][0]
        self.assertEqual(len(c["supporting_event_ids"]), 3)
        self.assertEqual(len(set(c["supporting_event_ids"])), 3)

    def test_candidate_checkpoint_recovery_and_no_duplicate_resume(self):
        signals = {s: [event(s, 60, score=88, strength="strong")] for s in ("transcript", "audio", "visual")}
        job = self._job(DURATION, signals=signals)
        first = self._run(job)
        second = self._run(job)
        self.assertEqual(second["processed_chunks"], 0)
        self.assertEqual(second["reused_chunks"], 1)
        self.assertEqual(self._package(first)["candidates"], self._package(second)["candidates"])

    def test_corrupted_candidate_checkpoint_is_recomputed(self):
        job = self._job(DURATION, signals={s: [event(s, 60, score=88, strength="strong")] for s in ("transcript", "audio", "visual")})
        first = self._run(job)
        cp = next((job / "highlights" / "combined-analysis" / "chunks").rglob("chunk-00000.json"))
        cp.write_text("{broken")
        again = self._run(job)
        self.assertEqual(again["processed_chunks"], 1)
        self.assertEqual(again["invalidated_chunks"], 1)
        self.assertEqual(self._package(first)["candidates"][0]["candidate_id"], self._package(again)["candidates"][0]["candidate_id"])

    def test_configuration_changes_invalidate_checkpoint(self):
        job = self._job(DURATION, signals={s: [event(s, 60, score=88, strength="strong")] for s in ("transcript", "audio", "visual")})
        self._run(job)
        changed = self._run(job, CombinedAnalysisConfig(weights=ScoreWeights.lower_visual()), output="lower.json")
        self.assertEqual(changed["processed_chunks"], 1)
        self.assertEqual(changed["reused_chunks"], 0)

    def test_corrupt_input_checkpoint_marks_that_signal_unavailable(self):
        job = self._job(DURATION, signals={"transcript": [event("transcript", 60, score=85, strength="strong")], "audio": [], "visual": []})
        audio_cp = job / "highlights/audio-analysis/chunks/chunk-00000.json"
        audio_cp.write_text("not json")
        result = self._run(job)
        self.assertIn("audio", result["missing_signals"])
        self.assertIn("audio_checkpoint_invalid", " ".join(result["analysis_warnings"]))

    def test_deterministic_ranking_and_ids(self):
        job = self._job(DURATION, signals={s: [event(s, 60, score=90, strength="strong")] for s in ("transcript", "audio", "visual")})
        first = self._run(job, output="first.json")
        config2 = CombinedAnalysisConfig()
        second = self._run(job, config2, output="second.json")
        a, b = self._package(first)["candidates"], self._package(second)["candidates"]
        self.assertEqual([(x["candidate_id"], x["combined_score"], x["ranking_position"]) for x in a],
                         [(x["candidate_id"], x["combined_score"], x["ranking_position"]) for x in b])

    def test_candidate_output_matches_schema_required_fields(self):
        job = self._job(DURATION, signals={s: [event(s, 60, score=90, strength="strong")] for s in ("transcript", "audio", "visual")})
        package = self._package(self._run(job))
        schema = json.loads(Path(__file__).parents[1].joinpath("schemas/highlight-candidates-v1.schema.json").read_text())
        required = set(schema["$defs"]["candidate"]["required"])
        self.assertEqual(package["schema_version"], schema["properties"]["schema_version"]["const"])
        for candidate in package["candidates"]:
            self.assertTrue(required.issubset(candidate))
            self.assertLessEqual(candidate["end_seconds"], package["source"]["duration_seconds"])

    def test_long_synthetic_event_stream_is_processed_with_bounded_python_memory(self):
        duration = 7200.0
        texts = [event("transcript", t, score=80, strength="strong", start=t - .2, end=t + .2, text="Quiet but clear line.") for t in range(60, 3060, 6)]
        sounds = [event("audio", t + .1, score=70, strength="moderate") for t in range(60, 3060, 6)]
        visuals = [event("visual", t + .2, score=70, strength="moderate") for t in range(60, 3060, 6)]
        job = self._job(duration, signals={"transcript": texts, "audio": sounds, "visual": visuals})
        tracemalloc.start()
        result = self._run(job, output="long.json")
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        self.assertGreater(result["correlated_event_groups"], 100)
        self.assertLess(peak, 20_000_000)

    def test_no_meaningful_events_is_a_valid_empty_result(self):
        job = self._job(DURATION, signals={"transcript": [], "audio": [], "visual": []})
        result = self._run(job)
        self.assertEqual(result["status"], "no_meaningful_highlights")
        self.assertEqual(self._package(result)["candidates"], [])

    def test_output_path_must_remain_inside_job(self):
        with self.assertRaises(CombinedAnalysisError):
            combine_highlight_events(self.job, output_path=self.root / "outside.json")


if __name__ == "__main__":
    unittest.main()

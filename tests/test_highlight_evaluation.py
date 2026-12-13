from __future__ import annotations

import json
import unittest
from pathlib import Path

from ai_gaming_clipper.highlights.evaluation import (
    aggregate_evaluation_results,
    evaluate_candidate_package,
    validate_reference_annotations,
)


IDENTITY = "synthetic-source-identity"


def reference(events=None, *, none=False):
    return {"schema_version": "1.0", "annotation_status": "complete", "source_identity": IDENTITY,
            "source_duration_seconds": 600.0, "recording_category": "funny", "no_meaningful_highlights": none,
            "annotations": list(events or [])}


def annotation(hid, start, end, *, category="funny_dialogue_candidate", before=5.0, after=5.0):
    return {"highlight_id": hid, "event_start_seconds": start, "event_end_seconds": end, "category": category,
            "interest_reason": "Synthetic event for deterministic metric testing.",
            "required_context": {"before_seconds": before, "after_seconds": after, "notes": "Preserve setup and reaction."},
            "importance_rating": 3}


def package(candidates=None):
    candidates = list(candidates or [])
    return {"schema_version": "1.0", "job_id": "synthetic-job",
            "source": {"identity": IDENTITY, "duration_seconds": 600.0},
            "detector": {"name": "gaming-highlight-analysis", "version": "0.1.2", "config_sha256": "a" * 64},
            "status": "complete" if candidates else "no_meaningful_highlights", "candidates": candidates}


def candidate(cid, start, end, *, category="funny_dialogue_candidate", score=80):
    return {"candidate_id": cid, "source_identity": IDENTITY, "start_seconds": start, "end_seconds": end,
            "duration_seconds": end - start, "category": category, "combined_score": score}


class HighlightEvaluationTests(unittest.TestCase):
    def test_perfect_predictions_include_context_and_category_metrics(self):
        refs = reference([annotation("r1", 110, 115, before=10, after=10)])
        preds = package([candidate("p1", 100, 125)])
        result = evaluate_candidate_package(refs, preds, run_metrics={"processing_time_seconds": 12.5, "peak_memory_bytes": 123456,
                                                                     "measurement_scope": "full_pipeline", "memory_scope": "process_tree"})
        self.assertEqual(result["counts"], {"true_positives": 1, "false_positives": 0, "false_negatives": 0,
                                             "reference_highlights": 1, "predicted_candidates": 1})
        self.assertEqual(result["metrics"]["precision"], 1)
        self.assertEqual(result["metrics"]["recall"], 1)
        self.assertEqual(result["metrics"]["f1"], 1)
        self.assertEqual(result["metrics"]["mean_clip_boundary_quality"], 1)
        self.assertEqual(result["matches"][0]["category_agreement"], True)
        self.assertEqual(result["run_metrics"]["peak_memory_bytes"], 123456)
        self.assertFalse(result["subjective_ratings"]["importance_ratings_used"])

    def test_partial_temporal_overlap_uses_reference_event_coverage_threshold(self):
        result = evaluate_candidate_package(reference([annotation("r", 100, 120)]),
                                            package([candidate("p", 108, 128)]))
        self.assertEqual(result["counts"]["true_positives"], 1)
        self.assertEqual(result["matches"][0]["event_coverage"], 0.6)
        self.assertEqual(result["matches"][0]["intersection_over_union"], 0.4286)

    def test_missing_reference_highlight_is_false_negative(self):
        result = evaluate_candidate_package(reference([annotation("r", 100, 110)]), package())
        self.assertEqual((result["counts"]["true_positives"], result["counts"]["false_negatives"]), (0, 1))
        self.assertIsNone(result["metrics"]["precision"])
        self.assertEqual(result["metrics"]["recall"], 0)
        self.assertEqual(result["metrics"]["f1"], 0)

    def test_false_positive_is_unmatched_prediction(self):
        result = evaluate_candidate_package(reference([], none=True), package([candidate("p", 100, 120)]))
        self.assertEqual(result["counts"]["false_positives"], 1)
        self.assertEqual(result["metrics"]["precision"], 0)
        self.assertIsNone(result["metrics"]["recall"])
        self.assertEqual(result["metrics"]["f1"], 0)

    def test_duplicate_prediction_is_counted_as_false_positive_and_duplicate(self):
        result = evaluate_candidate_package(reference([annotation("r", 105, 110)]),
                                            package([candidate("p1", 100, 120, score=90), candidate("p2", 100, 120, score=80)]))
        self.assertEqual(result["counts"]["true_positives"], 1)
        self.assertEqual(result["counts"]["false_positives"], 1)
        self.assertEqual(result["metrics"]["duplicate_predictions"], 1)
        self.assertEqual(result["metrics"]["duplicate_rate"], 0.5)

    def test_multiple_nearby_events_use_maximum_cardinality_one_to_one_matching(self):
        refs = reference([annotation("r1", 30, 40, before=0, after=0), annotation("r2", 70, 80, before=0, after=0)])
        preds = package([candidate("broad", 30, 80, score=90), candidate("short", 30, 50, score=80)])
        result = evaluate_candidate_package(refs, preds)
        self.assertEqual(result["counts"]["true_positives"], 2)
        self.assertEqual({(m["highlight_id"], m["candidate_id"]) for m in result["matches"]},
                         {("r1", "short"), ("r2", "broad")})

    def test_incorrect_clip_boundaries_are_measured(self):
        refs = reference([annotation("r", 110, 135, before=10, after=10)])
        result = evaluate_candidate_package(refs, package([candidate("p", 105, 125)]))
        match = result["matches"][0]
        self.assertFalse(match["event_fully_contained"])
        self.assertEqual(match["required_context_before_coverage"], 0.5)
        self.assertEqual(match["required_context_after_coverage"], 0)
        self.assertLess(match["clip_boundary_quality"], 1)

    def test_zero_predictions_and_zero_references_are_explicitly_undefined(self):
        result = evaluate_candidate_package(reference([], none=True), package())
        self.assertEqual(result["counts"]["true_positives"], 0)
        self.assertIsNone(result["metrics"]["precision"])
        self.assertIsNone(result["metrics"]["recall"])
        self.assertIsNone(result["metrics"]["f1"])
        self.assertEqual(result["metrics"]["duplicate_rate"], 0)
        self.assertIsNone(result["metrics"]["mean_event_coverage_all_references"])

    def test_category_disagreement_does_not_discard_temporal_match(self):
        refs = reference([annotation("r", 100, 110, category="surprise")])
        result = evaluate_candidate_package(refs, package([candidate("p", 95, 115)]))
        self.assertEqual(result["counts"]["true_positives"], 1)
        self.assertEqual(result["metrics"]["category_agreement_rate_matched"], 0)

    def test_deterministic_results_and_matching_order(self):
        refs = reference([annotation("r2", 100, 110), annotation("r1", 100, 110)])
        preds = package([candidate("p2", 95, 115, score=80), candidate("p1", 95, 115, score=80)])
        first = evaluate_candidate_package(refs, preds)
        second = evaluate_candidate_package(refs, preds)
        self.assertEqual(first, second)
        self.assertEqual(first["matches"], sorted(first["matches"], key=lambda m: (m["highlight_id"], m["candidate_id"])))

    def test_invalid_annotation_ranges_and_duplicate_ids_are_rejected(self):
        invalid = reference([annotation("r", 120, 100)])
        with self.assertRaises(ValueError):
            validate_reference_annotations(invalid)
        duplicate = reference([annotation("r", 10, 12), annotation("r", 20, 22)])
        with self.assertRaises(ValueError):
            evaluate_candidate_package(duplicate, package())

    def test_zero_highlights_flag_must_match_empty_annotation_list(self):
        invalid = reference([annotation("r", 10, 12)], none=True)
        with self.assertRaises(ValueError):
            validate_reference_annotations(invalid)

    def test_unknown_annotation_fields_and_boolean_importance_are_rejected(self):
        unknown = reference([], none=True)
        unknown["detector_candidates"] = []
        with self.assertRaises(ValueError):
            validate_reference_annotations(unknown)
        malformed = reference([annotation("r", 10, 12)])
        malformed["annotations"][0]["importance_rating"] = True
        with self.assertRaises(ValueError):
            validate_reference_annotations(malformed)

    def test_source_mismatch_and_invalid_run_metrics_are_rejected(self):
        refs = reference([], none=True)
        preds = package()
        preds["source"]["identity"] = "another-source"
        with self.assertRaises(ValueError):
            evaluate_candidate_package(refs, preds)
        preds = package()
        with self.assertRaises(ValueError):
            evaluate_candidate_package(refs, preds, run_metrics={"processing_time_seconds": -1, "peak_memory_bytes": 3,
                                                                 "measurement_scope": "combined_scoring", "memory_scope": "python_process"})

    def test_example_template_is_synthetic_and_valid(self):
        root = Path(__file__).resolve().parents[1]
        example = json.loads((root / "docs/examples/highlight-reference-template-v1.json").read_text())
        validate_reference_annotations(example)
        self.assertEqual(example["reviewer_id"], "synthetic-example")

    def test_incomplete_empty_template_is_not_evaluable_as_a_finished_reference(self):
        incomplete = reference([], none=True)
        incomplete["annotation_status"] = "incomplete"
        incomplete["no_meaningful_highlights"] = None
        with self.assertRaises(ValueError):
            evaluate_candidate_package(incomplete, package())

    def test_aggregate_comparison_keeps_profiles_and_gameplay_categories_separate(self):
        ref = reference([annotation("r", 100, 110)])
        pred = package([candidate("p", 95, 115)])
        first = evaluate_candidate_package(ref, pred, profile_name="baseline_40_30_20_10")
        lower_ref = dict(ref, source_identity="second-source", recording_category="horror")
        lower_package = package([candidate("p2", 95, 115)])
        lower_package["source"] = dict(lower_package["source"], identity="second-source")
        for item in lower_package["candidates"]:
            item["source_identity"] = "second-source"
        second = evaluate_candidate_package(lower_ref, lower_package, profile_name="baseline_40_30_20_10")
        third = evaluate_candidate_package(lower_ref, lower_package, profile_name="lower_visual_40_35_15_10")
        report = aggregate_evaluation_results([first, second, third])
        self.assertEqual(report["profiles"]["baseline_40_30_20_10"]["overall"]["recordings"], 2)
        self.assertIn("horror", report["profiles"]["baseline_40_30_20_10"]["by_recording_category"])
        self.assertEqual(report["profiles"]["lower_visual_40_35_15_10"]["overall"]["counts"]["true_positives"], 1)

    def test_aggregate_rejects_duplicate_source_within_profile(self):
        result = evaluate_candidate_package(reference([], none=True), package(), profile_name="baseline")
        with self.assertRaises(ValueError):
            aggregate_evaluation_results([result, result])


if __name__ == "__main__":
    unittest.main()

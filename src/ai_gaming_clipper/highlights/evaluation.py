"""Deterministic evaluation against blinded, manually authored references."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping


ANNOTATION_SCHEMA_VERSION = "1.0"
RECORDING_CATEGORIES = {"horror", "funny", "competitive", "calm"}
HIGHLIGHT_CATEGORIES = {
    "excitement", "funny_dialogue_candidate", "surprise", "frustration", "panic",
    "celebration", "gaming_slang", "interesting_conversation", "unexpected_reaction", "mixed",
}
MAX_REFERENCES = 500
MAX_CANDIDATES = 5000


def _load(value: Mapping[str, Any] | str | Path, label: str) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    try:
        document = json.loads(Path(value).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError) as exc:
        raise ValueError(f"Cannot read {label} JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise ValueError(f"{label} must be a JSON object")
    return document


def _number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def validate_reference_annotations(document: Mapping[str, Any]) -> None:
    """Validate the v1 manual reference contract without external dependencies."""
    allowed_root = {"schema_version", "annotation_status", "source_identity", "source_duration_seconds",
                    "recording_category", "reviewer_id", "no_meaningful_highlights", "annotations"}
    if set(document) - allowed_root:
        raise ValueError("Manual annotation document contains unsupported fields")
    if document.get("schema_version") != ANNOTATION_SCHEMA_VERSION:
        raise ValueError("Unsupported manual annotation schema_version")
    identity = document.get("source_identity")
    duration = document.get("source_duration_seconds")
    if not isinstance(identity, str) or not identity or len(identity) > 512:
        raise ValueError("source_identity must be a non-empty string")
    if not _number(duration) or duration <= 0:
        raise ValueError("source_duration_seconds must be finite and positive")
    if document.get("recording_category") not in RECORDING_CATEGORIES:
        raise ValueError("recording_category must be horror, funny, competitive, or calm")
    if "reviewer_id" in document and (not isinstance(document["reviewer_id"], str) or len(document["reviewer_id"]) > 128):
        raise ValueError("reviewer_id must be a string of at most 128 characters")
    if document.get("annotation_status") != "complete":
        raise ValueError("Only complete, manually reviewed reference annotations can be evaluated")
    none = document.get("no_meaningful_highlights")
    annotations = document.get("annotations")
    if not isinstance(none, bool) or not isinstance(annotations, list) or len(annotations) > MAX_REFERENCES:
        raise ValueError("no_meaningful_highlights and bounded annotations are required")
    if none != (len(annotations) == 0):
        raise ValueError("no_meaningful_highlights must be true exactly when annotations is empty")
    ids: set[str] = set()
    for item in annotations:
        if not isinstance(item, dict):
            raise ValueError("Each annotation must be an object")
        allowed_item = {"highlight_id", "event_start_seconds", "event_end_seconds", "category", "interest_reason",
                        "required_context", "importance_rating", "reviewer_notes"}
        if set(item) - allowed_item:
            raise ValueError("Annotation contains unsupported fields")
        highlight_id = item.get("highlight_id")
        if not isinstance(highlight_id, str) or not highlight_id or len(highlight_id) > 128 or highlight_id in ids:
            raise ValueError("highlight_id values must be non-empty and unique")
        ids.add(highlight_id)
        start, end = item.get("event_start_seconds"), item.get("event_end_seconds")
        if not _number(start) or not _number(end) or not 0 <= start < end <= duration:
            raise ValueError(f"Annotation {highlight_id} has invalid source-bounded event timestamps")
        if item.get("category") not in HIGHLIGHT_CATEGORIES:
            raise ValueError(f"Annotation {highlight_id} has an unsupported category")
        reason = item.get("interest_reason")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
            raise ValueError(f"Annotation {highlight_id} needs a concise interest_reason")
        context = item.get("required_context")
        if not isinstance(context, dict):
            raise ValueError(f"Annotation {highlight_id} needs required_context")
        if set(context) != {"before_seconds", "after_seconds", "notes"}:
            raise ValueError(f"Annotation {highlight_id} required_context has unsupported or missing fields")
        before, after = context.get("before_seconds"), context.get("after_seconds")
        notes = context.get("notes")
        if (not _number(before) or before < 0 or not _number(after) or after < 0
                or not isinstance(notes, str) or len(notes) > 1000):
            raise ValueError(f"Annotation {highlight_id} has invalid required_context")
        if "importance_rating" in item and (isinstance(item["importance_rating"], bool)
                or not isinstance(item["importance_rating"], int) or not 1 <= item["importance_rating"] <= 5):
            raise ValueError(f"Annotation {highlight_id} importance_rating must be an integer from 1 to 5")
        if "reviewer_notes" in item and (not isinstance(item["reviewer_notes"], str) or len(item["reviewer_notes"]) > 2000):
            raise ValueError(f"Annotation {highlight_id} reviewer_notes must be a string of at most 2000 characters")


def _candidate_records(package: dict[str, Any], identity: str, duration: float) -> list[dict[str, Any]]:
    if package.get("schema_version") != "1.0":
        raise ValueError("Unsupported candidate package schema_version")
    source = package.get("source")
    if not isinstance(source, dict) or source.get("identity") != identity:
        raise ValueError("Candidate and reference source_identity do not match")
    if not _number(source.get("duration_seconds")) or abs(source["duration_seconds"] - duration) > 0.01:
        raise ValueError("Candidate and reference source durations do not match")
    if package.get("status") not in {"complete", "no_meaningful_highlights"}:
        raise ValueError("Candidate package has an unsupported status")
    detector = package.get("detector")
    if (not isinstance(detector, dict) or not isinstance(detector.get("config_sha256"), str)
            or len(detector["config_sha256"]) != 64
            or any(char not in "0123456789abcdef" for char in detector["config_sha256"])):
        raise ValueError("Candidate package must identify its detector configuration hash")
    candidates = package.get("candidates")
    if not isinstance(candidates, list) or len(candidates) > MAX_CANDIDATES:
        raise ValueError("Candidate package must contain a bounded candidates list")
    if (package["status"] == "no_meaningful_highlights") != (len(candidates) == 0):
        raise ValueError("Candidate package status does not agree with its candidates list")
    ids: set[str] = set()
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError("Each candidate must be an object")
        cid = candidate.get("candidate_id")
        start, end = candidate.get("start_seconds"), candidate.get("end_seconds")
        if not isinstance(cid, str) or not cid or cid in ids:
            raise ValueError("candidate_id values must be non-empty and unique")
        ids.add(cid)
        if (candidate.get("source_identity") != identity or not _number(start) or not _number(end)
                or not 0 <= start < end <= duration + 1e-6):
            raise ValueError(f"Candidate {cid} has invalid source identity or timestamps")
        clip_duration = candidate.get("duration_seconds")
        if (not _number(clip_duration) or not 20 <= clip_duration <= 60
                or abs((end - start) - clip_duration) > 0.01):
            raise ValueError(f"Candidate {cid} has inconsistent duration")
        if candidate.get("category") not in HIGHLIGHT_CATEGORIES:
            raise ValueError(f"Candidate {cid} has an unsupported category")
        if "combined_score" in candidate and (not _number(candidate["combined_score"]) or not 0 <= candidate["combined_score"] <= 100):
            raise ValueError(f"Candidate {cid} has an invalid combined score")
    return candidates


def _intersection(a: dict[str, Any], b: dict[str, Any]) -> float:
    return max(0.0, min(a["end"], b["end"]) - max(a["start"], b["start"]))


def _duplicate_count(predictions: list[dict[str, Any]], threshold: float) -> int:
    ordered = sorted(predictions, key=lambda p: (-p["score"], p["start"], p["id"]))
    kept: list[dict[str, Any]] = []
    duplicates = 0
    for pred in ordered:
        if any(_intersection(pred, prior) / min(pred["end"] - pred["start"], prior["end"] - prior["start"]) >= threshold
               for prior in kept):
            duplicates += 1
        else:
            kept.append(pred)
    return duplicates


def evaluate_candidate_package(reference: Mapping[str, Any] | str | Path,
                               candidate_package: Mapping[str, Any] | str | Path, *,
                               min_reference_coverage: float = 0.5,
                               duplicate_overlap_threshold: float = 0.8,
                               profile_name: str = "unspecified",
                               run_metrics: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Compute deterministic one-to-one event metrics for one recording/profile.

    Matching first maximizes match count with augmenting paths; ties use descending
    reference coverage/IoU, predicted rank score, start timestamp, IDs, then stable
    reference IDs. Reference coverage is overlap/reference-event duration.
    """
    if not _number(min_reference_coverage) or not 0 < min_reference_coverage <= 1:
        raise ValueError("min_reference_coverage must be in (0, 1]")
    if not _number(duplicate_overlap_threshold) or not 0 < duplicate_overlap_threshold <= 1:
        raise ValueError("duplicate_overlap_threshold must be in (0, 1]")
    if not isinstance(profile_name, str) or not profile_name or len(profile_name) > 100:
        raise ValueError("profile_name must be a non-empty string up to 100 characters")
    ref = _load(reference, "reference annotations")
    package = _load(candidate_package, "candidate package")
    validate_reference_annotations(ref)
    identity, duration = ref["source_identity"], float(ref["source_duration_seconds"])
    candidates = _candidate_records(package, identity, duration)
    references = sorted(ref["annotations"], key=lambda r: r["highlight_id"])
    preds = [{"id": c["candidate_id"], "start": float(c["start_seconds"]), "end": float(c["end_seconds"]),
              "score": float(c.get("combined_score", 0)), "candidate": c} for c in candidates]
    eligible: dict[str, list[dict[str, Any]]] = {}
    for annotation in references:
        ref_duration = annotation["event_end_seconds"] - annotation["event_start_seconds"]
        ref_bounds = {"start": annotation["event_start_seconds"], "end": annotation["event_end_seconds"]}
        options = []
        for pred in preds:
            overlap = _intersection(ref_bounds, pred)
            coverage = overlap / ref_duration
            union = max(ref_bounds["end"], pred["end"]) - min(ref_bounds["start"], pred["start"])
            iou = overlap / union if union else 0.0
            if coverage >= min_reference_coverage:
                options.append((coverage, iou, pred["score"], pred["start"], pred["id"], pred))
        eligible[annotation["highlight_id"]] = [item[-1] for item in sorted(options, key=lambda x: (-x[0], -x[1], -x[2], x[3], x[4]))]

    # Process the most constrained references first; DFS reassignment ensures a
    # maximum-cardinality matching rather than greedy candidate consumption.
    ref_order = sorted(references, key=lambda r: (len(eligible[r["highlight_id"]]), r["highlight_id"]))
    assigned: dict[str, dict[str, Any]] = {}

    def augment(annotation: dict[str, Any], visited: set[str]) -> bool:
        for pred in eligible[annotation["highlight_id"]]:
            if pred["id"] in visited:
                continue
            visited.add(pred["id"])
            prior = assigned.get(pred["id"])
            if prior is None or augment(prior, visited):
                assigned[pred["id"]] = annotation
                return True
        return False

    for annotation in ref_order:
        augment(annotation, set())
    pairs = []
    for pred_id, annotation in assigned.items():
        pred = next(p for p in preds if p["id"] == pred_id)
        event_start, event_end = annotation["event_start_seconds"], annotation["event_end_seconds"]
        overlap = _intersection({"start": event_start, "end": event_end}, pred)
        event_duration = event_end - event_start
        union = max(event_end, pred["end"]) - min(event_start, pred["start"])
        context = annotation["required_context"]
        available_before = min(context["before_seconds"], event_start)
        available_after = min(context["after_seconds"], duration - event_end)
        before = min(available_before, max(0.0, event_start - pred["start"]))
        after = min(available_after, max(0.0, pred["end"] - event_end))
        before_fraction = before / available_before if available_before else 1.0
        after_fraction = after / available_after if available_after else 1.0
        coverage = overlap / event_duration
        pairs.append({"highlight_id": annotation["highlight_id"], "candidate_id": pred_id,
                      "overlap_seconds": round(overlap, 3), "intersection_over_union": round(overlap / union if union else 0.0, 4),
                      "event_coverage": round(coverage, 4), "event_fully_contained": pred["start"] <= event_start and pred["end"] >= event_end,
                      "category_agreement": pred["candidate"].get("category") == annotation["category"],
                      "required_context_before_coverage": round(before_fraction, 4),
                      "required_context_after_coverage": round(after_fraction, 4),
                      "clip_boundary_quality": round((coverage + before_fraction + after_fraction) / 3, 4),
                      "start_boundary_error_seconds": round(pred["start"] - max(0.0, event_start - context["before_seconds"]), 3),
                      "end_boundary_error_seconds": round(pred["end"] - min(duration, event_end + context["after_seconds"]), 3)})
    pairs.sort(key=lambda item: (item["highlight_id"], item["candidate_id"]))
    tp = len(pairs)
    fp = len(preds) - tp
    fn = len(references) - tp
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) else None
    matched = pairs
    reference_coverage_values = [next((p["event_coverage"] for p in matched if p["highlight_id"] == r["highlight_id"]), 0.0) for r in references]
    result: dict[str, Any] = {
        "schema_version": "1.0", "source_identity": identity, "profile_name": profile_name,
        "recording_category": ref["recording_category"], "candidate_detector_config_sha256": package.get("detector", {}).get("config_sha256"),
        "thresholds": {"minimum_reference_event_coverage": min_reference_coverage, "duplicate_overlap_threshold": duplicate_overlap_threshold},
        "counts": {"true_positives": tp, "false_positives": fp, "false_negatives": fn,
                   "reference_highlights": len(references), "predicted_candidates": len(preds)},
        "metrics": {"precision": precision, "recall": recall, "f1": f1,
                    "mean_matched_iou": round(sum(p["intersection_over_union"] for p in matched) / tp, 4) if tp else None,
                    "mean_event_coverage_all_references": round(sum(reference_coverage_values) / len(references), 4) if references else None,
                    "category_agreement_rate_matched": round(sum(p["category_agreement"] for p in matched) / tp, 4) if tp else None,
                    "mean_clip_boundary_quality": round(sum(p["clip_boundary_quality"] for p in matched) / tp, 4) if tp else None,
                    "duplicate_predictions": _duplicate_count(preds, duplicate_overlap_threshold),
                    "duplicate_rate": _duplicate_count(preds, duplicate_overlap_threshold) / len(preds) if preds else 0.0},
        "matches": pairs,
        "unmatched_reference_ids": sorted(r["highlight_id"] for r in references if all(p["highlight_id"] != r["highlight_id"] for p in pairs)),
        "unmatched_candidate_ids": sorted(p["id"] for p in preds if all(pair["candidate_id"] != p["id"] for pair in pairs)),
        "subjective_ratings": {"status": "not_included_in_automated_metrics", "importance_ratings_used": False},
    }
    if run_metrics is not None:
        elapsed = run_metrics.get("processing_time_seconds")
        rss = run_metrics.get("peak_memory_bytes")
        scope = run_metrics.get("measurement_scope")
        memory_scope = run_metrics.get("memory_scope")
        if (not _number(elapsed) or elapsed < 0 or not isinstance(rss, int) or isinstance(rss, bool) or rss < 0
                or scope not in {"full_pipeline", "combined_scoring"}
                or memory_scope not in {"python_process", "process_tree"}):
            raise ValueError("run_metrics requires valid durations, integer RSS, measurement_scope and memory_scope")
        result["run_metrics"] = {"processing_time_seconds": elapsed, "peak_memory_bytes": rss,
                                 "measurement_scope": scope, "memory_scope": memory_scope}
    else:
        result["run_metrics"] = {"processing_time_seconds": None, "peak_memory_bytes": None,
                                 "measurement_scope": None, "memory_scope": None}
    return result


def aggregate_evaluation_results(results: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate per-recording reports by scoring profile and recording category."""
    if not isinstance(results, list) or not results:
        raise ValueError("At least one per-recording evaluation result is required")
    buckets: dict[str, dict[str, list[Mapping[str, Any]]]] = {}
    seen: set[tuple[str, str]] = set()
    for result in results:
        profile, category, identity = result.get("profile_name"), result.get("recording_category"), result.get("source_identity")
        if not isinstance(profile, str) or not profile or category not in RECORDING_CATEGORIES or not isinstance(identity, str):
            raise ValueError("Each result must identify its profile, recording category, and source")
        key = (profile, identity)
        if key in seen:
            raise ValueError("Duplicate source/profile result would double-count evaluation data")
        seen.add(key)
        counts = result.get("counts")
        metrics = result.get("metrics")
        if not isinstance(counts, dict) or not isinstance(metrics, dict):
            raise ValueError("Per-recording result has no counts or metrics")
        buckets.setdefault(profile, {}).setdefault(category, []).append(result)

    def summarize(items: list[Mapping[str, Any]]) -> dict[str, Any]:
        total = {key: sum(int(item["counts"][key]) for item in items)
                 for key in ("true_positives", "false_positives", "false_negatives", "reference_highlights", "predicted_candidates")}
        tp, fp, fn = total["true_positives"], total["false_positives"], total["false_negatives"]
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
        dupes = sum(int(item["metrics"]["duplicate_predictions"]) for item in items)

        def matched_average(key: str) -> float | None:
            denominators = [int(item["counts"]["true_positives"]) for item in items]
            denominator = sum(denominators)
            if not denominator:
                return None
            return round(sum(float(item["metrics"][key]) * count for item, count in zip(items, denominators)
                             if item["metrics"].get(key) is not None) / denominator, 4)

        reference_count = sum(int(item["counts"]["reference_highlights"]) for item in items)
        mean_ref_coverage = (round(sum(float(item["metrics"]["mean_event_coverage_all_references"]) * int(item["counts"]["reference_highlights"])
                                       for item in items if item["metrics"].get("mean_event_coverage_all_references") is not None) / reference_count, 4)
                             if reference_count else None)
        defined_f1 = [item["metrics"]["f1"] for item in items if item["metrics"].get("f1") is not None]
        runtimes = [item["run_metrics"].get("processing_time_seconds") for item in items
                    if isinstance(item.get("run_metrics"), dict) and _number(item["run_metrics"].get("processing_time_seconds"))]
        rss_values = [item["run_metrics"].get("peak_memory_bytes") for item in items
                      if isinstance(item.get("run_metrics"), dict) and isinstance(item["run_metrics"].get("peak_memory_bytes"), int)]
        measurement_scopes = sorted({item["run_metrics"].get("measurement_scope") for item in items
                                      if isinstance(item.get("run_metrics"), dict) and item["run_metrics"].get("measurement_scope")})
        memory_scopes = sorted({item["run_metrics"].get("memory_scope") for item in items
                                if isinstance(item.get("run_metrics"), dict) and item["run_metrics"].get("memory_scope")})
        return {"recordings": len(items), "counts": total,
                "metrics": {"precision": precision, "recall": recall, "f1": f1,
                            "macro_f1_per_recording": round(sum(defined_f1) / len(defined_f1), 4) if defined_f1 else None,
                            "mean_matched_iou": matched_average("mean_matched_iou"),
                            "mean_event_coverage_all_references": mean_ref_coverage,
                            "mean_clip_boundary_quality": matched_average("mean_clip_boundary_quality"),
                            "category_agreement_rate_matched": matched_average("category_agreement_rate_matched"),
                            "duplicate_predictions": dupes,
                            "duplicate_rate": dupes / total["predicted_candidates"] if total["predicted_candidates"] else 0.0},
                "run_metrics": {"total_processing_time_seconds": round(sum(runtimes), 3) if runtimes else None,
                                "peak_memory_bytes_max": max(rss_values) if rss_values else None,
                                "measurement_scopes": measurement_scopes, "memory_scopes": memory_scopes}}

    profiles: dict[str, Any] = {}
    for profile, categories in sorted(buckets.items()):
        flattened = [result for category in sorted(categories) for result in categories[category]]
        profiles[profile] = {"overall": summarize(flattened),
                             "by_recording_category": {category: summarize(categories[category]) for category in sorted(categories)}}
    return {"schema_version": "1.0", "profiles": profiles,
            "note": "Micro metrics pool event counts; macro F1 averages defined per-recording F1. Subjective ratings are not included."}

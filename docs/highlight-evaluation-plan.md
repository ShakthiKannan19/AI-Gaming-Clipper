# Phase 4.6.1 — Real gameplay evaluation framework

**Status: Framework prepared; user review pending. No new gameplay recording was processed.** Phase 4.5 is approved as component-level PASS. This plan measures real candidate quality but makes no accuracy claim before manually reviewed data exists.

## Benchmark set

Use only local footage the user owns or is permitted to evaluate. Each recording should be approximately 10 minutes and assigned one recording category:

| Recording category | Look for during reference review |
|---|---|
| `horror` | Jump scares, suspense payoffs, panic or meaningful reactions. |
| `funny` | Humorous dialogue, failures, unexpected events or reactions. |
| `competitive` | Clutches, combat turning points, celebrations and decisive plays. |
| `calm` | Ordinary commentary and quiet gameplay; deliberately useful for false-positive checks. |

First run a pilot with one recording from each category to check annotation guidance and evaluator behavior. Do not tune weights on these and then report them as held-out validation. If tuning is later authorized, split by **whole source identity**, not by clips, chunks or timestamps: keep calibration sources separate from a held-out set that is not used for threshold/weight changes. Prefer multiple independent sources per category in each split; a single source per category cannot establish category-wide generalization. Record source identities and split assignment before reviewing scores.

The current comparison profiles remain unchanged:

- `baseline_40_30_20_10`: transcript 0.40, audio 0.30, visual 0.20, context 0.10.
- `lower_visual_40_35_15_10`: transcript 0.40, audio 0.35, visual 0.15, context 0.10.

Run both against the same frozen detector evidence and same reference annotations. Preserve each package separately; do not let one profile overwrite the other. No production default or threshold is selected by the framework.

## Blinded manual annotation workflow

1. Select a permitted local recording and category. Use the source duration and exact `source_identity`/fingerprint from its job manifest. Do not put private filesystem paths into the reference file.
2. Before running or viewing detector candidates, review the complete recording. Mark every moment you consider a meaningful highlight, including its **event interval** rather than the final 20–60 second clip. Do not infer moments from ASR text alone.
3. For each moment, enter a stable `highlight_id`, event start/end seconds, event category, concise reason, and how much context before/after is required. `required_context` is the desired context around the event, not a detector-derived boundary.
4. An empty preparation template uses `annotation_status: "incomplete"`, `no_meaningful_highlights: null`, and `annotations: []`. After the complete video review, set `annotation_status: "complete"`; then use `no_meaningful_highlights: true` and an empty list only if there really are no meaningful moments. Do not leave an unreviewed recording looking like a zero-highlight reference.
5. Optionally add an importance rating from 1 (lower priority) to 5 (highest). It is a human preference field and is **not used** by automated metrics. Keep reviewer notes factual; subjective quality judgments are not folded into precision/recall.
6. Save and freeze `reference-v1.json` before generating/viewing candidates. Record its SHA-256 and do not revise timestamps after seeing results without recording a new annotation version and rationale.
7. Only after the reference is frozen, run both scoring profiles and preserve outputs under profile-specific filenames. Compare them with the same annotation file. Blind candidate labels/ranks from the annotator where practical.

Keep local evaluation artifacts under the ignored `work/evaluation/` directory, e.g. `work/evaluation/<source-identity>/reference-v1.json`, `baseline-candidates-v1.json`, and `lower-visual-candidates-v1.json`. This keeps private review data and generated candidate packages out of Git.

## Exact annotation input format

Use `schemas/manual-highlight-annotations-v1.schema.json`. Copy `docs/examples/highlight-reference-template-v1.json` and replace the synthetic values. Required root fields:

- `schema_version`: `"1.0"`
- `annotation_status`: `"incomplete"` until the full recording is reviewed; then `"complete"`
- `source_identity`: exact manifest fingerprint
- `source_duration_seconds`: source duration in seconds
- `recording_category`: `horror`, `funny`, `competitive`, or `calm`
- `no_meaningful_highlights`: `null` while incomplete; after review, a boolean consistent with whether `annotations` is empty
- `annotations`: independently reviewed event records

Each record requires event bounds, category, `interest_reason`, and `required_context` (`before_seconds`, `after_seconds`, `notes`). `importance_rating` and `reviewer_notes` are optional. Times are absolute source seconds, finite, chronological (`start < end`) and inside source duration. IDs must be unique. The example contains **synthetic-only** content and is not a reference annotation for a real video.

## Matching and metrics

The evaluator in `src/ai_gaming_clipper/highlights/evaluation.py` validates source identity and duration, annotation version/status, event and clip bounds, candidate durations/IDs, and detector configuration provenance before computing metrics. It has no media/model dependency and never calls the detector.

- A prediction can match a reference when intersection divided by reference event duration is at least **0.50** by default. The threshold is configurable and must be held constant for both profiles. Report it with results.
- Matching is deterministic, one-to-one and maximum-cardinality. Stable tie ordering prioritizes reference coverage, IoU, candidate score, start time and IDs. A candidate cannot claim multiple reference events; one reference cannot be counted twice.
- `TP` is the number of matched pairs; `FP` is unmatched candidates; `FN` is unmatched manual references. F1 is `2TP / (2TP + FP + FN)`.
- Precision or recall is `null` when its denominator is zero. If both denominators are zero (no references and no predictions), F1 is `null`; if either side exists but there are no matches, F1 is `0`. This avoids labeling a no-event run as perfect.
- Report matched intersection-over-union (IoU) and event coverage separately. Mean event coverage across all references assigns zero to missed events.
- Clip boundary quality for each match is the mean of event coverage and the fractions of attainable requested pre-event and post-event context included. Also report signed start/end boundary errors against the requested-context bounds. Context unavailable at a source edge is excluded from the attainable padding denominator.
- Duplicate predictions are additional candidates whose interval overlaps at least **80% of the shorter interval** with a higher-ranked prediction. Report both count and fraction of all predictions. They remain part of FP unless independently matched under the one-to-one rule.
- Category agreement is reported separately; category mismatch does not erase a temporally matched event. Recording category (horror/funny/competitive/calm) is a dataset stratum, not the individual highlight label.
- Automated metrics do not use importance ratings or reviewer notes. Reviewers should separately record whether a candidate is genuinely interesting, whether the explanation is sensible, and any serious miss/false-positive reason.

`aggregate_evaluation_results()` reports micro metrics pooled by profile and recording category, plus macro mean per-recording F1. Never pool different scoring profiles together. Ensure each source appears once per profile; the utility rejects duplicate source/profile records. Processing time and peak RSS are passed as measured metadata, not inferred by the evaluator.

Example call after candidate files exist:

```python
from ai_gaming_clipper.highlights import evaluate_candidate_package, aggregate_evaluation_results

reference = "work/evaluation/<source-identity>/reference-v1.json"
baseline = evaluate_candidate_package(
    reference,
    "work/evaluation/<source-identity>/baseline-candidates-v1.json",
    profile_name="baseline_40_30_20_10",
)
lower_visual = evaluate_candidate_package(
    reference,
    "work/evaluation/<source-identity>/lower-visual-candidates-v1.json",
    profile_name="lower_visual_40_35_15_10",
)
comparison = aggregate_evaluation_results([baseline, lower_visual])
```

In a real run, supply measured `run_metrics` to each evaluator call (including `measurement_scope` and `memory_scope`) and persist each returned JSON result. This example does not access any media itself.

## Performance measurement protocol

For each permitted recording, capture fresh pipeline and per-profile fusion measurements separately. Use a fresh Python process per profile when recording process peak RSS; the OS process high-water mark is not resettable. Record wall time, process-tree peak RSS when measurable, whether timings include model initialization/checkpoint reuse, system available RAM, swap and detector checkpoint reuse. Profile comparison should use the same frozen upstream checkpoints, and report fusion time separately from shared ingest/transcription/detection work. If measuring a full pipeline, state that clearly and run both profiles under equivalent conditions. Do not compare a fresh run to a checkpoint-only resume as if they were equivalent.

Example measurement wrapper to run later, after the user authorizes media processing:

```python
import resource, time
from ai_gaming_clipper.highlights import CombinedAnalysisConfig, ScoreWeights, combine_highlight_events

started = time.perf_counter()
result = combine_highlight_events(job_dir, config=CombinedAnalysisConfig())  # baseline
elapsed = time.perf_counter() - started
peak_rss_bytes = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024  # Linux KiB
run_metrics = {
    "processing_time_seconds": elapsed,
    "peak_memory_bytes": peak_rss_bytes,
    "measurement_scope": "combined_scoring",
    "memory_scope": "python_process",
}
```

Run the lower-visual profile in a separate process with `CombinedAnalysisConfig(weights=ScoreWeights.lower_visual())`. Record whether each profile was fresh or resumed. For FFmpeg/PyAV child memory, use a process-tree monitor and label `memory_scope` as `process_tree`; do not present Python-only RSS as total pipeline RSS.

## Limitations and decision gate

Temporal overlap is an operational event-detection metric, not a complete subjective entertainment metric. Annotation boundaries can be uncertain; record timestamp precision and re-review disagreements. The default coverage threshold is an evaluation convention, not a validated product threshold. Importance and reviewer judgments remain separate human evidence. Four approximately 10-minute recordings are a pilot, not enough to claim broad generalization. Any weight/threshold tuning requires a calibration set and a later untouched held-out set. General highlight accuracy and production weights remain unverified until the user reviews the results. No gameplay is to be processed until the user approves the framework and provides or identifies permitted recordings.

# Highlight scoring rules — proposed v1

**Status:** Transcript, audio and visual component detectors are user-approved. Phase 4.5 implements combined scoring and candidate selection; weights, thresholds and correlation rules remain experimental pending Phase 4.6 manual gameplay review. Scores are deterministic rankings, not probabilities of virality.

Phase 4.2 emits intermediate transcript events under `schemas/transcript-events-v1.schema.json`; it does not apply the combined 40/30/20/10 weights or create final highlight candidates. Those weights remain an experimental baseline for later multimodal fusion.

Phase 4.3 emits audio-only events under `schemas/audio-events-v1.schema.json`; Phase 4.4 emits visual-only events under `schemas/visual-events-v1.schema.json`. Neither component assigns semantics or computes combined scores. Phase 4.5 consumes their verified per-chunk checkpoints and leaves the original detector artifacts unchanged.

Transcript event schema 1.1 carries `evidence_strength` (`weak`, `moderate`, `strong`), exact `trigger_start_seconds`/`trigger_end_seconds`, and supporting ASR segment/dialogue `start_seconds`/`end_seconds`. ASR segment bounds may include more than one utterance; the trigger bounds preserve the exact cue independently. An isolated short interjection is retained as weak evidence for future modalities, even below the transcript review floor. Strong transcript-only evidence requires a score of at least 55 plus at least two distinct cue families; ASR quality concerns or truncation force weak classification. Punctuation is preserved but contributes no score or structural support. These strength labels describe evidence support under the current rules, not calibrated confidence.

The current transcript-only experimental score is `100 * clamp(0.55*lexical + 0.20*structure + 0.15*context_support + 0.10*speech_density - routine_penalty, 0, 1)`. Phrase repetitions are capped. `routine_penalty` is currently 0.10 when configured routine narration patterns occur. Isolated `oh`, `ooh`, and standalone `what` are low-strength cues retained below `min_event_score`; they do not get promoted by question/exclamation punctuation. Multi-turn dialogue uses lexical question openings and adjacent response patterns, preserving quiet conversation candidates without depending on ASR punctuation.

## Feature scales

Each component score is normalized to `[0,1]`; candidate JSON stores `[0,100]`. A feature that was successfully analyzed but produced no evidence is `0`. A feature that could not be analyzed is `null` and named in `missing_signals`. Do not confuse “no evidence” with “unavailable.” Keep raw measurements and evidence codes in the local checkpoint for explainability.

### Transcript `T`

Use the preserved English ASR text plus segment/word times. Initial interpretable subfeatures:

- `cue_families` (0–1): weighted distinct cue families, with phrase matches capped so repeated keywords cannot dominate. Categories include excitement, celebration, surprise, frustration/failure, funny-dialogue candidate, unexpected reaction, gaming slang, and interesting conversation.
- `dialogue_structure` (0–1): short exchange/turn sequence inferred from adjacent ASR segments, question/reaction pair, contrast/setup-payoff markers, repetition/self-correction, and completion of a thought. There is no speaker identity signal, so do not label speakers.
- `reaction_shape` (0–1): strong textual reaction followed or preceded by related context, not punctuation alone.
- `gaming_context` (0–1): versioned gaming vocabulary in meaningful context. A single “kill”, “shot”, “GG”, or “lag” occurrence is weak evidence.

Provisional formula: `T = 0.35*cue_families + 0.30*dialogue_structure + 0.20*reaction_shape + 0.15*gaming_context`.

Do not use Faster Whisper probability/log-probability metrics as a humor or excitement signal. Use them only for transcript-quality warnings. Missing word times fall back to valid segment times and lower timing precision with a warning; they do not erase transcript evidence.

### Audio `A`

Calculate 100 ms RMS dBFS, peak dBFS, short-term level delta against a centered rolling 10-second baseline, and speech-adjacent activity. Use the rolling median and `1.4826 × MAD` to calculate a robust residual, then apply the same fixed, versioned clamp/floor across every chunk. Preserve rolling state at chunk boundaries. This adapts to recording level without per-chunk scores using different scales.

Provisional formula: `A = 0.40*relative_energy + 0.25*positive_level_change + 0.20*event_persistence + 0.15*speech_adjacency`. Proposed initial `relative_energy = clamp((robust_z - 1) / 4, 0, 1)` is an unbenchmarked tunable starting point; the absolute-delta normalization range must be recorded in the detector config.

An isolated peak has low persistence and emits `audio_spike_only`; continuous loud gameplay/music is compared with its local baseline. Silence lowers event plausibility/context but does not create excitement. No audio feature labels laughter, screaming, emotion, or meaning.

### Visual `V`

Sample one downscaled 160×90 grayscale frame every two seconds on a fixed source-time grid. Compare adjacent frames for robust mean absolute difference and local motion novelty; maintain a separate scene-change feature. Normalize against robust source/chunk distributions.

Provisional formula: `V = 0.45*motion_novelty + 0.35*sustained_change + 0.20*scene_change_context`.

An isolated cut or high-motion sample alone is weak. Static scenes are not negative evidence when transcript/audio evidence is strong. No object/action classifier is implied.

### Context and completeness `C`

Provisional formula: `C = 0.35*utterance_completeness + 0.25*setup_reaction_context + 0.20*duration_fit + 0.20*source_boundary_safety`.

This measures whether the proposed window preserves usable setup/reaction, respects the source, and fits 20–60 seconds. It does not measure entertainment quality. If a context subfeature cannot be computed (for example, transcript is missing so utterance completeness is unavailable), renormalize the remaining context subfeature weights; if none are measurable, the context score is null. If speech timing is absent, use segment boundaries where valid and emit a warning.

## Combined score and missing signals

Initial baseline weights from the requested design:

| Signal | Weight |
|---|---:|
| Transcript | 0.40 |
| Audio | 0.30 |
| Visual | 0.20 |
| Context/completeness | 0.10 |

For available signal set `S`, compute:

`combined = 100 * sum(weight[s] * score[s] for s in S) / sum(weight[s] for s in S)`

Round only at serialization (proposed one decimal place). Context is available when candidate bounds/context were evaluated. If an extractor fails or a source track is absent, set its score to `null`, list it as missing, and renormalize over available weights; add a quality warning. If an available signal has no evidence, its score is zero and it remains in the denominator. This avoids penalizing a candidate solely because an optional modality was absent while keeping absent evidence distinct from failed analysis.

Weights are preliminary. Keep 40/30/20/10 as the reproducible baseline. In manual review, compare it with at least one lower-visual alternative (for example 40/35/15/10). Change defaults only if reviewed true positives, false positives, and misses support the change. Scores are rankings, not calibrated probabilities, virality likelihood, or proof of quality.

Phase 4.5 exposes the lower-visual alternative `0.40/0.35/0.15/0.10`; it is a comparison profile, not a selected production default. Context is always measured for a valid candidate window. An unavailable or invalid analyzer yields `null` and a missing-signal warning; an available analyzer with no correlated event yields `0` and remains in the denominator. Missing modalities are renormalized over available modalities plus context, but a single-signal candidate is capped at 45, weak single-signal evidence is capped at 28, and weak evidence cannot pass the selection gate. Single-modality evidence cannot be labelled strong. A visual event carrying `brief_flash_candidate` does not count as corroboration of weak transcript evidence.

## Evidence thresholds and quality warnings

Initial implementation should expose configurable thresholds and persist them in the config hash. A candidate requires a real timestamped evidence anchor from at least one available signal and a valid source-bounded 20–60 second window. A multi-signal candidate is preferred, but a quiet, transcript-led conversation must remain eligible. Single-signal candidates remain reviewable with `single_signal_only`; do not silently discard them solely for lacking visual/audio confirmation.

Use warnings such as `transcript_segment_only_timing`, `asr_quality_concern`, `audio_spike_only`, `continuous_loud_baseline`, `visual_cut_only`, `sparse_visual_sampling`, `chunk_boundary_context`, `truncated_utterance`, `missing_audio`, `missing_transcript`, and `missing_visual_analysis`. Warnings explain uncertainty; they are not fabricated confidence values.

Do not set a quality quota. A configurable review threshold may be proposed after manual annotation. Until then, retain score ordering and report “no meaningful highlights” when no candidate meets the approved threshold.

## Event merge, windowing, and overlap policy

- Anchor to transcript word times where valid; otherwise segment interval; audio/visual windows use their exact sample intervals.
- Merge evidence from the same event when intervals are within a versioned 8-second default gap and have related evidence/category. Never merge on distance alone.
- Correlate transcript/audio events within 5 seconds, transcript/visual within 8 seconds, and audio/visual within 3 seconds. Interval overlap is eligible; disjoint pairs also need a supporting relation: moderate/strong transcript evidence, a qualifying short audio transient for weak text, or high-scoring compatible audio/visual activity categories. Weak interjections do not pair with routine sustained loudness, and a time window by itself never joins disjoint events. For each anchor event, retain at most one best event from each other signal; scores from repeated events in the same modality are not summed. Deduplicate identical supporting-event sets.
- Start with 6 seconds of lead-in and 10 seconds of follow-through, then align to a nearby complete utterance when possible. Clamp to source boundaries and 20–60 seconds. If the source itself is under 20 seconds, return no duration-valid candidate under v1.
- Suppress duplicate evidence identities. Candidate windows are ranked by score descending, start ascending, then candidate ID; any positive source-time overlap is suppressed so selected clips do not overlap. Record bounded rejection explanations.
- Reconcile events over chunk seams before assigning candidate IDs. Candidate IDs are deterministic hashes of source identity, detector/config version, normalized absolute time bounds, category, and stable evidence keys.

## Candidate package v1 contract

The draft JSON Schema is `schemas/highlight-candidates-v1.schema.json`. Its runtime validator must additionally enforce cross-field invariants JSON Schema cannot express portably: end after start, exact duration arithmetic, source-bound times, unique candidate IDs, source identity matching the package, available/missing signals disjoint, and scores consistent with available modalities.

```json
{
  "schema_version": "1.0",
  "job_id": "job-id",
  "source": {"identity": "source-fingerprint", "duration_seconds": 3600.0},
  "detector": {"name": "gaming-highlight-analysis", "version": "1.0", "config_sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
  "status": "complete",
  "candidates": [{
    "candidate_id": "cand-0123456789abcdef",
    "source_identity": "source-fingerprint",
    "start_seconds": 121.4,
    "end_seconds": 158.2,
    "duration_seconds": 36.8,
    "primary_event_timestamp_seconds": 140.0,
    "category": "surprise",
    "supporting_event_ids": ["te-0123456789abcdef", "ae-0123456789abcdef"],
    "transcript_context": {"text": "No way! ...", "start_seconds": 118.0, "end_seconds": 161.0, "segment_ids": ["chunk-00000-s000014"]},
    "signal_scores": {"transcript": 82.0, "audio": 68.0, "visual": null, "context": 91.0},
    "combined_score": 77.9,
    "evidence_strength": "moderate",
    "selection_reasons": [{"code": "surprise_reaction_with_followup", "detail": "Text reaction and adjacent gameplay audio rise."}],
    "available_signals": ["transcript", "audio", "context"],
    "missing_signals": ["visual"],
    "quality_warnings": ["visual_analysis_unavailable"],
    "evidence": [{"signal": "transcript", "code": "surprise_phrase", "start_seconds": 133.1, "end_seconds": 134.0, "score": 0.8}],
    "ranking_position": 1
  }]
}
```

The runtime package follows this contract; `primary_event_timestamp_seconds`, `supporting_event_ids`, `evidence_strength` and `ranking_position` are emitted by the implementation and required by the schema. Required invariants: `end_seconds > start_seconds`; duration equals end-start within serialization tolerance; primary event and clip bounds are within source duration; scores are null or within 0–100; signal names come from a fixed enum; `available_signals` and `missing_signals` are disjoint; reasons/evidence/support IDs are bounded; candidate IDs are unique; ranking positions are positive and unique. Root includes schema/job/source/detector/status/candidates. Candidate includes all listed fields. Do not include full transcripts, absolute private filesystem paths, model data, or frame dumps.

For Phase 7, a separate selection object should refer only to `candidate_id` values and include the exact source identity and schema version. Import validation must reject unknown IDs, changed source identity, invalid bounds/durations, duplicate selections, and overlap. Codex is not a runtime dependency, API, or automatic publisher.

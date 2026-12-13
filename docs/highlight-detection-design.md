# Phase 4.1 — Gaming highlight detection design

**State: approved technical design.** This document specifies a local, deterministic engine for English gameplay. Transcript, audio, and visual component stages are implemented and user-approved separately. Combined scoring/selection is implemented in Phase 4.5 and awaits user review; general accuracy validation remains Phase 4.6. Ingestion and transcription are unchanged.

## Goals and boundaries

The detector ranks moments for human review; it does not decide whether a clip will go viral or prove that a moment is funny. It combines the existing raw English transcript and word timestamps with low-cost audio activity and sparse visual evidence. It must work without Codex, APIs, a GPU, or a large model. Codex-assisted ranking remains a later optional consumer of a compact candidate package.

The source video and transcript remain immutable. Candidate timestamps refer to the original source timeline. English is the active Version 1 transcript language. Tamil/Tanglish and automatic caption generation are out of scope.

## Existing pipeline interfaces

- Ingestion creates a source fingerprint and versioned job manifest (`src/ai_gaming_clipper/ingestion/jobs.py`).
- Audio extraction creates sequential mono 16 kHz PCM16 WAV chunks, currently 1,800 seconds by default, with absolute offsets and SHA-256 checksums (`src/ai_gaming_clipper/audio/extract.py`).
- Faster Whisper writes an atomic versioned JSON transcript per audio chunk. The transcript records source identity, model/configuration, chunk offsets/checksum, segment/word times, and available ASR metrics (`src/ai_gaming_clipper/transcription/faster_whisper.py`, `schemas/transcript-v1.schema.json`).
- Detection should consume these artifacts and validate their identity, range, schema, and checksums. It must not rerun ASR or load the whole transcript/video into memory.

## Proposed stage architecture

1. **Preflight:** verify source manifest/fingerprint, video duration, ordered completed audio chunks, chunk hashes, transcript schema/hashes, required FFmpeg tools, disk reserve, and detector configuration. Report unavailable signal sources explicitly.
2. **Transcript evidence:** read and validate one transcript chunk at a time. Convert word/segment timestamps to absolute source seconds using recorded chunk offsets (while checking the current transcript contract, which already stores absolute segment times). Keep ASR text unchanged. Emit compact evidence events, not a rewritten transcript.
3. **Audio features:** stream each existing WAV chunk, computing 100 ms RMS, peak amplitude and level delta against a rolling 10-second median/MAD baseline. Apply one fixed, versioned normalization formula across all chunks and carry the small baseline/window state across seams. Do not retain PCM or full-video features. Treat silence as a context/quality feature, not an excitement signal.
4. **Visual features:** use FFmpeg/PyAV to decode a sparse, fixed source-time sample grid (approved design proposal: 0.5 FPS at 160×90 grayscale; Phase 4.4 evaluates a configurable 2 FPS cadence). Compare adjacent samples using coarse mean absolute luma difference and a cut-change measure. Record sustained motion novelty separately from single-frame changes. Do not run object recognition, face recognition, OCR, or learned vision models.
5. **Evidence fusion and windows:** align transcript, audio, and visual events on source time. Group nearby evidence into event anchors, form 20–60 second windows around them, and retain setup/reaction context where available. Reconcile chunk-seam events before assigning IDs.
6. **Deduplication and ranking:** merge duplicate evidence, suppress near-identical/overlapping windows deterministically, explain each score, and preserve quality warnings. A low-quality candidate is omitted or left below threshold; the engine never fills a target count.
7. **Checkpoint and export:** atomically checkpoint each analyzed chunk and a final versioned local candidate package. The package stays compact and contains no dense frame dump or full transcript. A future Phase 7 adapter can use candidate IDs and return selections; Mode A remains complete without that adapter.

Audio analysis and video decoding run sequentially, not concurrently. Chunks are processed in source order. Each expensive stage is interruptible at a completed chunk boundary.

## Transcript evidence model

Rules produce evidence labels rather than asserting semantic truth. Initial English cue families can cover:

- excitement/celebration: reactions such as “let’s go”, “yes”, “we got it”, and emphatic short exclamations;
- surprise/unexpected event: “what?”, “no way”, “where did…”, “I didn’t expect…”, abrupt question/reaction patterns;
- frustration/failure: “come on”, “that’s not fair”, “I died”, “again?”, repeated attempts or self-correction;
- humor candidates: contrast/setup/payoff phrasing, incongruous self-reaction, repeated punchline-like wording, or a reaction immediately following a stated expectation;
- gaming slang/conversation: configured gaming terms and phrases, plus multi-utterance exchanges and complete topic turns.

These are transparent lexicons and structural heuristics, not a sentiment classifier. A keyword match alone is weak evidence. Combine it with surrounding utterance structure, a follow-up reaction, repeated/corrected speech, speech timing, or independent audio/visual context. Do not infer speaker identity because the current transcript has no speaker diarization. Do not label laughter or screaming from loudness.

Use word-level timings to place a trigger anchor when present; otherwise use the segment interval. Preserve model text, including punctuation and recognized slang, but do not use ASR punctuation as independent evidence. The intermediate event stores both the trigger interval and the complete supporting ASR segment/dialogue interval. ASR segments may combine multiple utterances; retain the narrower trigger interval for precise localization. Existing `avg_logprob`, `no_speech_prob`, compression ratio, and word probability may flag transcript-quality concerns; do not reinterpret them as calibrated correctness or entertainment scores. Missing word timestamps fall back to validated segment times and add a warning. Transcript event schema 1.1 classifies evidence as weak, moderate or strong; short reactions remain weak for later audio/visual corroboration and cannot independently be presented as strong highlights.

## Audio evidence model

For each 100 ms window, calculate RMS in dBFS with a documented floor for silence, sample peak, and change from a centered 10-second rolling baseline. Define robust level as the rolling median and spread as `1.4826 × MAD`; normalize the residual with a small documented epsilon and a fixed clamp into [0,1]. The same formula on every chunk adapts to quiet/loud recordings without per-chunk score scales drifting. Keep baseline history across adjacent audio chunks and use a one-sided edge window at source start/end. Exact floors, clamp bounds, and thresholds are versioned settings, not hidden constants.

Candidate evidence may include sustained relative energy rise, rapid level change, speech-adjacent energy, repeated peaks, and a preceding quiet-to-active transition. A one-window spike is weak and should carry a false-positive warning; silence is not positive. Continuous loud gameplay/music should approach the recording baseline and must not score as a new event merely for being loud. RMS/peaks cannot identify laughter, screaming, or meaning.

## Visual evidence model

Sample at a fixed cadence aligned to source time, initially 0.5 frames/second at 160×90 grayscale. For each sampled pair, calculate downscaled absolute frame difference, a robust motion-change measure, and a scene-change candidate. Keep scene cuts separate from sustained motion. Single cuts and motion can be game transitions, menus, camera shake, or unrelated effects; they only corroborate another signal. Static game screens must not be penalized when dialogue is compelling.

FFmpeg may still decode intervening compressed frames to reach sample positions, but the detector analyzes only sparse downscaled samples. Measure actual CPU time in implementation benchmarks; this design makes no runtime guarantee for five- or eight-hour sources.

## Candidate construction, context, and selection

- Choose an event anchor from timestamped evidence. Expand toward nearby sentence/segment boundaries with configurable pre/post context (initial defaults: 6 seconds before and 10 seconds after); extend only as needed to preserve a setup/reaction, with a hard 20–60 second duration.
- Prefer a complete transcript turn and its response. If a boundary or 60-second limit forces a truncation, retain exact source bounds and add a warning; never invent or stretch timestamps.
- Clamp to `[0, source_duration]`. If the source is shorter than 20 seconds, do not fabricate media; mark the job as having no duration-valid candidate and allow a later explicit short-source policy.
- Merge evidence events within a configurable temporal gap (initial proposal: 8 seconds) when their intervals/category context indicate one event. Do not merge unrelated events solely because they are close.
- Deduplicate same-event windows by evidence identity and temporal intersection-over-union; apply deterministic non-maximum suppression to overlapping candidates, favoring the higher explainable score, then earlier start, then candidate ID. Preserve a rejected/merged reason in the local analysis record.
- Return candidates chronologically in the full local artifact; provide an optional score-ranked compact shortlist for review. Long-video counts are targets only (10–30 when supported), never quotas. A `no_meaningful_highlights` result is valid.

## Combined scoring

Scores are normalized features in [0,1] and exposed as 0–100 in JSON. Initial baseline weights are transcript 0.40, audio 0.30, visual 0.20, context/completeness 0.10. Scoring details and missing-signal behavior are defined in `docs/highlight-scoring-rules.md`.

The supplied weights are a starting experiment, not measured optimal values. Gameplay motion and scene cuts are especially ambiguous, so Phase 4.6 should compare the baseline against a lower visual-weight variant on manually reviewed footage before changing production defaults. Scores are explainable ranking values, not calibrated probabilities, virality likelihoods, or human-quality judgments.

## Candidate package contract

The package is versioned and source-bound, with deterministic IDs derived from source identity, detector/config version, absolute event window, category, and stable evidence keys. Avoid wall-clock timestamps in the deterministic content. Include transcript excerpts only for candidate context; never export a complete transcript or private source path to a future Codex handoff unless explicitly required. The draft JSON Schema is `schemas/highlight-candidates-v1.schema.json`; scoring and an example are in `docs/highlight-scoring-rules.md`.

Every candidate has: ID, source identity, absolute start/end/duration, category, raw transcript context, individual nullable signal scores, combined score, structured reasons, available/missing signals, quality warnings, and compact evidence references. A future Phase 7 selection must reference known candidate IDs and be revalidated against source identity, exact duration limits, source bounds, and overlap rules.

## Checkpoints, determinism, and recovery

Store a versioned detection manifest and one atomic JSON result per source chunk. Each record binds to source fingerprint/duration, audio chunk SHA-256, transcript file SHA-256/schema, detector version, canonical configuration hash, and relevant FFmpeg version/filter settings. Write temporary files beside the destination, flush, then atomically replace. On resume, validate every field and checksum; skip only valid chunks, and reprocess missing/corrupt/mismatched chunks. Never append blindly to a final package.

Use stable feature ordering, fixed numeric rounding at serialization, deterministic tie-breaks, and IDs independent of process order. Keep a one-chunk seam buffer: do not finalize events whose possible 60-second candidate window or configured merge gap extends across the next chunk. Merge adjacent evidence after validating both chunks, then checkpoint the finalized seam exactly once. The current non-overlapping transcription chunks cannot recover speech the ASR model omitted or cut at the edge; flag partial/truncated segment context and never synthesize missing words.

## Performance budget and dependencies

Run one analysis job at a time, one chunk/stage at a time, and keep the existing CPU transcription separate from visual analysis. Stream WAV and FFmpeg stdout. At 0.5 fps, an eight-hour source yields about 14,400 small sample frames; process one 14.4 KB grayscale frame and its predecessor at a time rather than retaining all frames. Audio windows and transcripts are bounded to one 30-minute chunk. Candidate/event buffers are seam-bounded and final export is compact.

No new Python package is required by this design. Use Python standard library (`wave`, `array`, `math`, `statistics`, `hashlib`, `json`, subprocess/tempfile) and existing FFmpeg/FFprobe; reuse existing PyAV only if later profiling establishes a clear benefit. Do not add OpenCV, librosa, PySceneDetect, GPU packages, or a vision model by default. Check free disk and configured reserve before writing checkpoints; observe process RSS, system available RAM, swap, CPU time/utilization, wall time, and per-stage throughput during implementation benchmarks.

## Limitations and validation gates

Rule-based transcript analysis misses subtle humor, sarcasm, context, and ASR errors. English cue lists can be streamer/game specific and require editable configuration. Audio/visual activity is not semantics and can rank loud music, combat, camera shake, or transitions. Sparse samples can miss brief visual events. A long continuous decode can be CPU intensive even when memory remains bounded. Chunk-edge ASR truncation remains an upstream limitation. The initial two-minute transcript benchmark does not validate game-specific recognition or long-video detector quality.

Before accepting defaults, manually annotate permitted gameplay, including quiet reactions and false positives, review ranked and rejected moments, and report precision-at-k/missed events. No claim of accurate detection should be made from synthetic fixtures or score distributions alone.

## Implementation sequence

1. **Transcript event stage (Phase 4.2/4.2.1): component complete and user-approved.** It emits a separate versioned transcript-event artifact and does not create final multimodal candidates. General accuracy remains unverified.
2. **Audio analysis (Phase 4.3): component complete and user-approved.** Streaming RMS/peak events and versioned checkpoints are reported in `reports/phase-4-audio-analysis-report.md`. Semantic accuracy remains unverified.
3. **Sparse visual analysis (Phase 4.4): component complete and user-approved.** Configurable 2 FPS 160×90 grayscale sampling with source presentation timestamps and checkpoints is reported separately; general accuracy remains unverified.
4. **Multimodal fusion (Phase 4.5): implementation and component verification complete; user review pending.** The separate report records checkpoint validation, cross-modal event grouping, two experimental weight sets, source-bounded clips and deterministic overlap suppression.
5. **General accuracy validation (Phase 4.6): future.** Use permitted manually reviewed gameplay with annotated true positives, false positives and misses; tune weights only from review results.

The 40/30/20/10 weights remain an experimental baseline. Phase 4.2 emits transcript-only events, Phase 4.3 emits audio-only events, and neither stage produces visual or combined scores.

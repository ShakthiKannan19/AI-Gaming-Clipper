# Phase 4.6.4 — Funny gameplay benchmark evaluation

**Status: evaluation complete; awaiting manual candidate review.** This one funny-gameplay recording is an initial evaluation/calibration sample, not held-out validation. No scoring weights, thresholds, selection rules, or annotations were changed after detection.

## Skills and method

Verified native Codex discovery and invoked `gaming-highlight-analysis`, `english-transcription`, `ffmpeg-processing`, `low-memory-processing`, `video-ingestion`, and `project-testing`. Read `AGENTS.md`, the evaluation plan, schema and scoring rules, plus the prior horror benchmark preparation, evaluation and manual-review reports. Used the existing local ingestion, audio extraction, Faster Whisper, detector and evaluator implementations. All stages ran sequentially; references were completed, validated and checksummed before automatic detection.

Job: `20261212T110031Z-dac36a219f`
Source fingerprint: `5afb1d0596b1fde0c3f5bfffe8e6e8c6906d498a916dae2049e22219d0cda2a9`
Video: `raw footage/funny_benchmark_01.mp4` (600.033367 seconds, 1280×720, 29.97 FPS, H.264/AAC).

## Frozen independent reference annotations

The complete five-event reference is `work/evaluation/20261212T110031Z-dac36a219f/manual-annotations-v1.json`. It preserves every user-provided timestamp and observation. The annotations were validated through `validate_reference_annotations()` before detection. F02 (65 seconds) and F04 (70 seconds) remain complete at their original event intervals even though they exceed the 60-second clip maximum. The evaluator accepts event references longer than candidate clips.

The schema requires category, context, and permits importance ratings. These were inferred only for schema compatibility: F01/F02 `mixed`, F03/F04 `excitement`, F05 `funny_dialogue_candidate`; context padding is provisional 5 seconds before/after; importance 3 is a neutral provisional value. Each annotation’s reviewer note says those fields are not user-provided. The five observation strings are the user's exact wording.

Annotation SHA-256 recorded before detection: `e837cc63ecc2db53b826bbc7266fdc3cf0f65eed0d99b61993a4e9808f08b5df`. The post-run SHA-256 is identical. Benchmark-file SHA-256 before and after processing is `f6982a9c51bfb1f67b7d83ccd22f3529e8e844d92434b75594e5cc4c063a4c82`.

## Transcription and analysis

Transcription used the existing cached Faster Whisper multilingual small model, revision `536b0662742c02347bc0e980a01041f333bce120`, faster-whisper 1.2.1, CPU INT8, English, transcribe task, 4 CPU threads, one worker, word timestamps and configured VAD. No model download occurred. Fresh transcription processed the single 600.033367-second 16 kHz mono PCM chunk and produced **203 segments / 900 words**. Fifteen zero-duration word timestamps were preserved as output; there were no missing word timestamp arrays. This count is not an accuracy metric.

| Stage | Fresh wall time | Fresh chunks / work | Resume verification |
|---|---:|---|---|
| Audio extraction | 1.184 s | 1 chunk | 0.036 s; existing chunk reused |
| English transcription | 282.637 s | 1 processed, 0 skipped; 203 segments | 0.058 s; 1 skipped, 0 processed |
| Transcript analysis | 0.099 s | 1 chunk; 18 events | 0.019 s; 1 reused |
| Audio analysis | 3.987 s | 1 chunk; 79 events | 0.040 s; 1 reused |
| Sparse visual analysis | 98.257 s | 3 chunks; 1,201 frames; 2.00156 FPS actual; 71 events | 0.529 s; 3 reused |
| Baseline combined scoring | 0.207 s | 3 chunks; 144 correlated event groups; 13 selected | 0.204 s; 3 reused |
| Lower-visual combined scoring | 0.197 s | 3 chunks; 144 correlated event groups; 14 selected | 0.193 s; 3 reused |
| Evaluation | 0.003 s / 0.002 s | One profile each | Metrics read from saved outputs |

Total summed fresh stage time, including transcription, three detectors, both scoring runs, and evaluation: **386.574 seconds (6m26.6s)**. A full orchestration interval including resume checks and reporting was 387.664 seconds. Resume was measured separately and did not rerun ASR or detector feature extraction. A follow-up direct checkpoint check confirmed `processed_chunks=0`, `reused_chunks=3` for each combined profile.

Peak Python process RSS was **1,452,441,600 bytes (~1.35 GiB)**. The largest child-process high-water RSS was **80,384,000 bytes (~76.7 MiB)**; these high-water measurements are not additive and do not represent a simultaneous process-tree sum. System memory available before/after the run was 3,705,663,488 / 3,001,700,352 bytes; swap free changed 7,093,014,528 / 6,980,210,688 bytes (about 107.6 MiB consumed). Measured total CPU time was 1,185.44 CPU seconds; ASR averaged about 382% of one core over its wall interval (process plus completed child usage accounting), consistent with threaded CPU inference. RAM and CPU figures are environment measurements, not long-video projections.

## Official evaluation metrics

Matching followed the existing deterministic one-to-one evaluator with minimum reference-event coverage **0.50** and duplicate-overlap threshold **0.80**. FPs mean selected predictions unmatched to the five references, not confirmed bad clips. FN means an annotation with no assigned prediction. Temporal metrics do not adjudicate semantic usefulness.

| Profile | Candidates | TP | FP | FN | Precision | Recall | F1 | Mean matched IoU | Mean coverage, all references | Mean boundary quality | Duplicates (rate) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline 40/30/20/10 | 13 | 2 | 11 | 3 | 0.1538 | 0.4000 | 0.2222 | 0.5634 | 0.3008 | 0.5190 | 0 (0.00%) |
| Lower-visual 40/35/15/10 | 14 | 2 | 12 | 3 | 0.1429 | 0.4000 | 0.2105 | 0.5634 | 0.3008 | 0.5190 | 0 (0.00%) |

Both profiles matched F03 and F05 only. Both left F01, F02 and F04 unmatched. Baseline F03 candidate coverage was 65.62%; F05 coverage was 84.76%. The lower-visual profile produced the same temporal matches and these coverage values. Category agreement was 1/2 (50%); F05 was temporally matched despite detector category `unexpected_reaction` versus provisional reference category `funny_dialogue_candidate`.

| Reference | Profile | Matched candidate | Temporal overlap | IoU | Reference event coverage | Boundary quality |
|---|---|---|---:|---:|---:|---:|
| F03 | Baseline | `cand-022c8f83a5bfe579` | 9.843 s | 0.3913 | 65.62% | 0.5521 |
| F03 | Lower-visual | `cand-34f3bff6fb03ef3b` | 9.843 s | 0.3913 | 65.62% | 0.5521 |
| F05 | Baseline | `cand-dc57f2b35a069194` | 16.951 s | 0.7354 | 84.76% | 0.4858 |
| F05 | Lower-visual | `cand-1627596f1ecde743` | 16.951 s | 0.7354 | 84.76% | 0.4858 |

F01, F02 and F04 had no one-to-one match at the unchanged 0.50 reference coverage threshold. Their partial overlaps are detailed separately below.

### Long reference event coverage (supplemental; official metrics unchanged)

The following is diagnostic single-candidate overlap divided by the full human event duration. It does not shorten references or change the evaluator threshold:

| Event | Full reference interval | Profile | Best overlapping selected candidate | Coverage | Other overlapping selected candidate(s) |
|---|---:|---|---|---:|---|
| F02 | 45.000–110.000 s | Baseline 40/30/20/10 | best single: `cand-4b304dfa64fbfbda` 65.717–85.717, 20.000s (30.77%) | 30.77% | — |
| F02 | 45.000–110.000 s | Lower-visual 40/35/15/10 | best single: `cand-57983e475a32665a` 65.717–85.717, 20.000s (30.77%) | 30.77% | — |
| F04 | 365.000–435.000 s | Baseline 40/30/20/10 | best single: `cand-6a9f00e2436f2369` 409.284–429.284, 20.000s (28.57%) | 28.57% | `cand-9a108848b26e384a` 429.392–449.392: 5.608s (8.01%) |
| F04 | 365.000–435.000 s | Lower-visual 40/35/15/10 | best single: `cand-71875dd1e2331fa4` 388.281–408.281, 20.000s (28.57%) | 28.57% | `cand-12f5a355f70594cc` 409.284–429.284: 20.000s (28.57%); `cand-1439e76395438457` 429.392–449.392: 5.608s (8.01%); `cand-6f457c6cef8f6b18` 346.815–366.815: 1.815s (2.59%) |

F02's complete 45–110 s event has best single-candidate coverage of only 20/65 = 30.77% in each profile (`65.717–85.717`); it is below the official 50% criterion. F04's complete 365–435 s event has maximum single-candidate coverage of 20/70 = 28.57% in both profiles. Lower-visual has two separated clips over parts of F04 (`388.281–408.281` and `409.284–429.284`), but the matching protocol does not union multiple predictions to claim a TP. No candidate reaches 50% coverage of either full event. The source event intervals remain untouched.

## All selected candidates

Exact artifact timestamps are shown to milliseconds. “Unmatched” is strictly relative to the five human reference intervals; do not assume these candidates are bad before manual review.

### Baseline 40/30/20/10

| Candidate ID | Start (s) | End (s) | Duration | Score | Matched reference | Matching status |
|---|---:|---:|---:|---:|---|---|
| `cand-9a108848b26e384a` | 429.392 | 449.392 | 20.000s | 71.7 | — | Unmatched to supplied references; not yet judged bad |
| `cand-022c8f83a5bfe579` | 290.157 | 310.157 | 20.000s | 66.8 | F03 | Matched; 65.62% event coverage (partial clip) |
| `cand-dc57f2b35a069194` | 541.951 | 561.951 | 20.000s | 57.6 | F05 | Matched; 84.76% event coverage (partial clip) |
| `cand-26ea601e07047f26` | 480.872 | 500.872 | 20.000s | 57.2 | — | Unmatched to supplied references; not yet judged bad |
| `cand-4bb19a94f780b3c1` | 503.303 | 523.303 | 20.000s | 55.1 | — | Unmatched to supplied references; not yet judged bad |
| `cand-5cfe93a8d096f954` | 342.630 | 362.630 | 20.000s | 49.1 | — | Unmatched to supplied references; not yet judged bad |
| `cand-88a5475c1e50814a` | 137.850 | 157.850 | 20.000s | 47.3 | — | Unmatched to supplied references; not yet judged bad |
| `cand-6a9f00e2436f2369` | 409.284 | 429.284 | 20.000s | 41.3 | — | Unmatched to supplied references; not yet judged bad |
| `cand-4b304dfa64fbfbda` | 65.717 | 85.717 | 20.000s | 39.9 | — | Unmatched to supplied references; not yet judged bad |
| `cand-957894fd88b45909` | 314.611 | 334.611 | 20.000s | 35.4 | — | Unmatched to supplied references; not yet judged bad |
| `cand-4ddaa21c3a76f504` | 236.993 | 256.993 | 20.000s | 35.0 | — | Unmatched to supplied references; not yet judged bad |
| `cand-ae63a0afb165cf42` | 175.534 | 195.534 | 20.000s | 33.5 | — | Unmatched to supplied references; not yet judged bad |
| `cand-138967efe7454706` | 457.952 | 477.952 | 20.000s | 30.1 | — | Unmatched to supplied references; not yet judged bad |

### Lower-visual 40/35/15/10

| Candidate ID | Start (s) | End (s) | Duration | Score | Matched reference | Matching status |
|---|---:|---:|---:|---:|---|---|
| `cand-1439e76395438457` | 429.392 | 449.392 | 20.000s | 71.1 | — | Unmatched to supplied references; not yet judged bad |
| `cand-34f3bff6fb03ef3b` | 290.157 | 310.157 | 20.000s | 67.0 | F03 | Matched; 65.62% event coverage (partial clip) |
| `cand-f0fff45622da2573` | 480.872 | 500.872 | 20.000s | 57.4 | — | Unmatched to supplied references; not yet judged bad |
| `cand-1627596f1ecde743` | 541.951 | 561.951 | 20.000s | 56.5 | F05 | Matched; 84.76% event coverage (partial clip) |
| `cand-c47c9acf39af73ea` | 503.303 | 523.303 | 20.000s | 55.3 | — | Unmatched to supplied references; not yet judged bad |
| `cand-6f457c6cef8f6b18` | 346.815 | 366.815 | 20.000s | 52.2 | — | Unmatched to supplied references; not yet judged bad |
| `cand-12f5a355f70594cc` | 409.284 | 429.284 | 20.000s | 44.4 | — | Unmatched to supplied references; not yet judged bad |
| `cand-516a684c6a859bab` | 137.850 | 157.850 | 20.000s | 43.7 | — | Unmatched to supplied references; not yet judged bad |
| `cand-57983e475a32665a` | 65.717 | 85.717 | 20.000s | 43.0 | — | Unmatched to supplied references; not yet judged bad |
| `cand-b1e1d7b8cde0d116` | 236.993 | 256.993 | 20.000s | 36.8 | — | Unmatched to supplied references; not yet judged bad |
| `cand-bb0d72bbe61bc71c` | 314.611 | 334.611 | 20.000s | 36.6 | — | Unmatched to supplied references; not yet judged bad |
| `cand-0671e5e745b415e4` | 457.952 | 477.952 | 20.000s | 33.8 | — | Unmatched to supplied references; not yet judged bad |
| `cand-71875dd1e2331fa4` | 388.281 | 408.281 | 20.000s | 30.9 | — | Unmatched to supplied references; not yet judged bad |
| `cand-b246994d5079d023` | 170.850 | 191.445 | 20.595s | 30.7 | — | Unmatched to supplied references; not yet judged bad |

## Deduplicated chronological viewing list

There are **16 unique intervals** across both profiles (11 exact intervals are shared). Watch each interval once; the adjacent F04 clips below are not identical and contain a short gap.

| Start (s) | End (s) | Duration | Profile candidate IDs |
|---:|---:|---:|---|
| 65.717 | 85.717 | 20.000s | baseline: `cand-4b304dfa64fbfbda`; lower-visual: `cand-57983e475a32665a` |
| 137.850 | 157.850 | 20.000s | baseline: `cand-88a5475c1e50814a`; lower-visual: `cand-516a684c6a859bab` |
| 170.850 | 191.445 | 20.595s | lower-visual: `cand-b246994d5079d023` |
| 175.534 | 195.534 | 20.000s | baseline: `cand-ae63a0afb165cf42` |
| 236.993 | 256.993 | 20.000s | baseline: `cand-4ddaa21c3a76f504`; lower-visual: `cand-b1e1d7b8cde0d116` |
| 290.157 | 310.157 | 20.000s | baseline: `cand-022c8f83a5bfe579`; lower-visual: `cand-34f3bff6fb03ef3b` |
| 314.611 | 334.611 | 20.000s | baseline: `cand-957894fd88b45909`; lower-visual: `cand-bb0d72bbe61bc71c` |
| 342.630 | 362.630 | 20.000s | baseline: `cand-5cfe93a8d096f954` |
| 346.815 | 366.815 | 20.000s | lower-visual: `cand-6f457c6cef8f6b18` |
| 388.281 | 408.281 | 20.000s | lower-visual: `cand-71875dd1e2331fa4` |
| 409.284 | 429.284 | 20.000s | baseline: `cand-6a9f00e2436f2369`; lower-visual: `cand-12f5a355f70594cc` |
| 429.392 | 449.392 | 20.000s | baseline: `cand-9a108848b26e384a`; lower-visual: `cand-1439e76395438457` |
| 457.952 | 477.952 | 20.000s | baseline: `cand-138967efe7454706`; lower-visual: `cand-0671e5e745b415e4` |
| 480.872 | 500.872 | 20.000s | baseline: `cand-26ea601e07047f26`; lower-visual: `cand-f0fff45622da2573` |
| 503.303 | 523.303 | 20.000s | baseline: `cand-4bb19a94f780b3c1`; lower-visual: `cand-c47c9acf39af73ea` |
| 541.951 | 561.951 | 20.000s | baseline: `cand-dc57f2b35a069194`; lower-visual: `cand-1627596f1ecde743` |

## Integrity, tests and limitations

- Benchmark SHA-256 and frozen annotation SHA-256 still match their recorded values after the pipeline.
- Original Downloads source checksum remains `8f8292dae31740f9acab7fddafc1d01aec9cac789b3d84bbe1ae4428dbd2cf2d`; no source media was modified.
- Private video, job artifacts and annotation are excluded by `.gitignore` rules previously verified during preparation; they remain under ignored `raw footage/` and `work/` paths.
- Existing Python 3.12 environment: **173 tests passed** via `PYTHONPATH=src python -m unittest discover -s tests -q` in 14.745 s.
- `git diff --check` passed. No code, scoring, thresholds or annotations were modified after detection, and no commit was made.

This is one calibration recording, one annotator and five references. The results do not establish broad funny-gameplay accuracy. F01 has no selected clip overlap. F02 and F04 span longer than a candidate and their coverage is fragmented or sparse. ASR may omit game-only actions; audio energy and sparse motion do not identify comedic meaning. Several selected candidates have empty transcript context and activity-only support. The footage's continuous/unedited status is unverified. Unmatched candidates require the user's manual review; no semantic error labels are inferred here.

**Evaluation complete. Waiting for the user's manual candidate review; no Phase 4.7 work has begun.**

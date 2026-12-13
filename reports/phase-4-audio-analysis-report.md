# Phase 4.3 — Audio Activity Analysis

**Status: PASS for component-level completion (user-approved).** Implementation, automated checks, fresh-data smoke test, source integrity, and checkpoint resume passed. This component emits acoustic activity events only. It does not classify laughter, screaming, gameplay action, emotion, or highlight quality. General semantic accuracy remains unverified and is reserved for Phase 4.6.

## Approval and scope

The user approved Phase 4.2 and Phase 4.2.1 for component-level completion. Their approval and the Phase 4.6 accuracy-validation reservation are recorded in the transcript reports, design report, and roadmap. General highlight accuracy remains unverified until Phase 4.6.

Invoked and followed `gaming-highlight-analysis`, `ffmpeg-processing`, `low-memory-processing`, and `project-testing`. Read `AGENTS.md`, the approved detection design and scoring rules, existing audio extraction and manifest/checkpoint code, and the transcript-event implementation. No package/model/API was added. No video was downloaded or opened, and the source video, original WAV chunk and transcript were not modified.

## Implementation

Added `src/ai_gaming_clipper/highlights/audio.py` and exported `AudioAnalysisConfig`, `AudioAnalysisError`, and `analyze_audio_job` from `src/ai_gaming_clipper/highlights/__init__.py`.

The analyzer consumes only completed job-manifest audio chunks and validates their source identity, absolute range, 16 kHz mono PCM16 metadata, job-contained path, and SHA-256. It reads each WAV sequentially in 100 ms windows; it does not concatenate chunks or load whole audio files. The initial chunk uses at most ten seconds of feature-only calibration, then a rolling ten-second median/MAD baseline is carried forward in checkpoint state. For each window it calculates RMS dBFS, linear peak amplitude, peak/RMS robust deviation, signed level change magnitude, normalized relative energy, 1.5-second persistence, silence, and clipped sample count.

Silence uses a configurable -55 dBFS threshold and is recorded as context, not positive excitement. Relative event thresholds adapt to each recording's rolling baseline. Stable low-level audio, stable high-level audio, and steady music-like tones therefore do not become events merely because of their absolute volume. Sudden level transitions and short/sustained relative activity can be emitted. PCM samples at or above the near-full-scale clipping threshold produce a warning.

The experimental audio ranking formula is `0.40 × relative energy + 0.25 × sudden change + 0.20 × persistence + 0.15 × peak deviation`, normalized to 0–100. The default review floor is 30; a clear sudden drop to silence is also retained as a weak activity transition. A brief event (two or fewer active windows), clipped event, or event with score below 35 is weak. Strong denotes sustained high acoustic evidence under these rules, not a semantic reaction or a highlight.

Events have deterministic IDs, source-absolute start/end and peak sample timestamps, category, individual feature values, audio score, evidence strength, reasons and warnings. The package declares audio available and transcript/visual unavailable; it contains no transcript score, visual score, or combined score. Event categories are `short_audio_burst`, `sudden_energy_change`, `sustained_high_energy`, and `relative_energy_rise`.

Events that stay active across chunk boundaries carry their small active-event state into the next chunk, include both chunk IDs, and are emitted once when activity closes or the source ends. The rolling baseline and activity history are carried with that state. Gaps or invalid chunks reset continuity and produce warnings rather than joining unrelated audio.

Added `schemas/audio-events-v1.schema.json` (schema 1.0). Per-chunk checkpoints and the final package use atomic temporary-file writes, flush/fsync and replace. Reuse checks source identity/duration, chunk ID and source offsets, audio SHA-256, analyzer version, schema version, canonical config hash, rolling-state hash, checkpoint status and event validity. Missing/corrupt audio is reported as invalid input; corrupt analysis checkpoints are recomputed. Existing source media and WAV chunks are read only.

## Files created or modified

- Added `src/ai_gaming_clipper/highlights/audio.py`.
- Modified `src/ai_gaming_clipper/highlights/__init__.py` to export the audio API.
- Added `schemas/audio-events-v1.schema.json`.
- Added `tests/test_audio_highlights.py` (28 tests).
- Updated `docs/development-roadmap.md`, `docs/highlight-detection-design.md`, and `docs/highlight-scoring-rules.md` to record approved transcript components, the separate audio event stage, and 4.4–4.6 remaining work.
- Updated `reports/phase-4-transcript-analysis-report.md`, `reports/phase-4-transcript-stabilization-report.md`, and `reports/phase-4-design-report.md` to record component approvals and defer general accuracy claims to Phase 4.6.
- Added this report.

No audio extraction, ingestion, transcription, or video-rendering implementation was changed. No Git commit was created.

## Automated verification

The new audio test module contains **28 passing tests** for silence, steady low/high volume, sudden isolated spikes and drops, sustained activity, gradual volume change, repeated bursts, music-like tones, clipping, very short WAVs, missing/corrupt chunks, invalid WAV format, chunk-boundary continuity, absolute timestamps, duplicate-free resume, checkpoint recovery/invalidation by configuration/source/checksum/offset/algorithm/schema, deterministic output, no-activity results, and a sparse eight-hour timeline fixture with bounded Python heap.

Complete suite:

```bash
PYTHONPATH=src "$HOME/.venvs/ai-gaming-clipper/bin/python" -m unittest discover -s tests -v
```

Result: **102 passed, 0 failed** in 8.238 seconds (74 prior tests plus 28 audio tests). JSON schema syntax and event required fields are checked, and generated event ranges/features are runtime-validated. The environment does not have the optional `jsonschema` package, so no external JSON Schema validator was installed or run.

The bounded-memory synthetic fixture processed 16 one-second PCM chunks placed across an eight-hour source timeline. It completed with 0 events and an intentional `partial` status due to the fixture's deliberate source-time gaps. `tracemalloc` measured **1,149,863 bytes** peak Python heap for that run. This verifies sequential handling and bounded working state; it is not a throughput or full eight-hour audio benchmark.

## Existing Outlast audio smoke test

Input: existing job `work/jobs_english_stabilization/20261212T053920Z-e69abe6cf7`, audio file `audio/chunk-00000.wav`. It is mono PCM16 at 16 kHz with 1,920,208 frames (120.013 s), matching the manifest's 120.014 s chunk range within validation tolerance. The SHA-256 was checked against the manifest. No video/transcript processing was performed.

Analyzer version 0.1.2 performed a **fresh** analysis: one chunk processed, zero reused, zero invalid, 1,201 analysis windows, zero silent windows, zero clipped samples, and eight audio events. Wall time was **0.2733 s**, process CPU time **0.2697 s**, and process maximum RSS **24,780 KiB** (about 24.2 MiB). System `MemAvailable` was **4,174,848,000 bytes** before and **4,174,381,056 bytes** after; `SwapFree` was **7,085,801,472 bytes** at both readings. These are point-in-time system readings, not peak system usage.

A separate resume run processed zero chunks, reused one valid checkpoint, returned the same eight events, and took **0.0059 s**. The checkpoint was invalidated by the analyzer version update from the earlier development run before the fresh analysis was measured.

### Detected audio events

The following are acoustic events only. Scores and strengths do not assert semantic importance.

| Absolute interval | Peak time | Category | Score / strength | RMS peak | Peak amplitude | Reasons | Warnings |
|---|---:|---|---:|---:|---:|---|---|
| 01:00.800–01:01.900 | 01:01.611 | `sustained_high_energy` | 48.6 / moderate | -16.998 dBFS | 0.636322 | relative energy; peak above baseline; sustained activity | none |
| 01:02.600–01:03.100 | 01:02.720 | `short_audio_burst` | 37.8 / moderate | -18.154 dBFS | 0.621033 | relative energy above baseline | none |
| 01:25.500–01:25.700 | 01:25.601 | `short_audio_burst` | 45.9 / weak | -15.720 dBFS | 0.595215 | relative energy; peak above baseline; brief transient | `brief_audio_transient` |
| 01:25.900–01:26.400 | 01:25.973 | `short_audio_burst` | 44.6 / moderate | -16.583 dBFS | 0.706512 | relative energy; peak above baseline | none |
| 01:29.400–01:29.500 | 01:29.422 | `sudden_energy_change` | 44.0 / weak | -20.255 dBFS | 0.462097 | relative energy; peak above baseline; brief transient | `brief_audio_transient` |
| 01:29.700–01:30.100 | 01:29.763 | `short_audio_burst` | 51.9 / moderate | -17.424 dBFS | 0.476532 | relative energy; peak above baseline | none |
| 01:30.500–01:30.600 | 01:30.554 | `sudden_energy_change` | 64.9 / weak | -16.283 dBFS | 0.582733 | relative energy; peak above baseline; brief transient | `brief_audio_transient` |
| 01:30.800–01:31.100 | 01:30.987 | `short_audio_burst` | 46.7 / moderate | -17.703 dBFS | 0.552551 | relative energy; peak above baseline | none |

Several detections are close in time, particularly from 01:25–01:31. They may reflect ordinary voice, music, or gameplay mix changes. This smoke test did not compare them with manually reviewed audio/video; it does not verify highlight relevance or semantic accuracy. Weak transient events are explicitly kept low-strength for future corroboration.

## Limitations and status

- RMS/peak dynamics do not distinguish speech from music, game effects, microphone handling, clipping, or other sounds. The analyzer does not claim laughter, screaming, combat, celebration, or emotion.
- Adaptive robust baselines reduce sensitivity to recording gain and steady loudness, but a level shift can still create several nearby events. Phase 4.5 fusion may use transcript/visual context; it is not implemented here.
- The `-55 dBFS` silence floor and activity thresholds are tunable heuristics. Quiet but meaningful speech can be classified as silence/low activity; full-scale clipping warns that waveform shape may be lost.
- The first chunk uses a bounded ten-second calibration pass. The complete 8-hour test used a sparse synthetic timeline, not eight hours of audio; long-video throughput is unmeasured.
- Per-chunk event limits bound event buffers. Package chunk-status metadata grows with chunk count, while event JSON is assembled from checkpoints sequentially.
- The real Outlast result is an unreviewed acoustic event list. It cannot demonstrate semantic highlight accuracy. General accuracy remains assigned to Phase 4.6.
- No audio-plus-transcript fusion, visual analysis, final candidate scoring, clip selection, or rendering was added.

## User approval and component status

The user approved Phase 4.3 as **PASS for component-level completion**. The detector passed 102 automated tests, preserved source integrity, and successfully resumed from its checkpoint. Semantic highlight accuracy remains unverified and is reserved for Phase 4.6. This approval does not validate audio semantics or multimodal ranking. Phase 4.4 visual analysis and Phase 4.5 combined scoring are also approved as component-level completions. No Git commit was created.

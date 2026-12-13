# Phase 4.4 — Visual activity analysis report

**Status: PASS for component-level completion (user-approved).** The user approved Phase 4.4 after reviewing its verification results. This is a lightweight visual activity signal, not a semantic highlight detector. General highlight accuracy remains unverified and is reserved for Phase 4.6.

## Scope and skills

Implemented only the visual activity stage. The existing transcript and audio detectors, ingestion behavior, source media and transcription were not changed. The Phase 4.3 report and roadmap now record the user's PASS approval for audio component completion; audio semantic accuracy remains unverified.

The installed `gaming-highlight-analysis`, `ffmpeg-processing`, `low-memory-processing`, and `project-testing` skills were verified in the native Codex skill catalog and invoked during implementation and verification. The project already has PyAV 18.1.1 as a declared dependency through its existing environment. No dependency was added or changed.

## Implementation

`analyze_visual_job()` reads the source path, identity, and duration from the existing job manifest. It hashes the video before and after processing, divides the source timeline into configurable sequential time chunks, decodes one chunk at a time through PyAV/FFmpeg, and samples frames on a configurable 2 FPS source-time cadence. Each selected frame is converted to 160×90 grayscale; only the current frame, previous frame, bounded rolling motion history, and an open event are retained. FFmpeg decoding is single-threaded (`thread_count=1`, no frame threading) and no GPU is used.

The default 2 FPS sampling was explicitly requested for this phase. It is four times denser than Phase 4.1's proposed 0.5 FPS cadence, so it better captures short activity changes at the cost of more decode and CPU time. Both cadence and analysis dimensions are configurable. PyAV is used because it is already installed; no FFmpeg CLI subprocess is spawned by this stage. Decoder open/read timeouts and a chunk wall-time limit are configured, and the container closes in `finally` on normal completion, decoder errors, and cancellation.

For consecutive selected frames, the detector computes normalized mean absolute pixel difference, the fraction of pixels changing by at least 48 luma levels, mean brightness and brightness delta. Motion uses a rolling median/MAD baseline. Events are generated for above-baseline motion, large frame-change candidates, and significant brightness transitions. Persistence across samples separates sustained activity from short bursts. Static/near-static and black sample counts are retained as chunk metrics. Scene changes, camera motion, menus, flashes, fades, loading transitions, and other visual activity remain ambiguous; they are never labeled as confirmed gameplay events or emotions. No minimum event count is forced.

The versioned output is `schemas/visual-events-v1.schema.json`. The package identifies the visual signal as available and explicitly lists transcript/audio signals as unavailable. Events carry deterministic IDs, source identity, source-time interval and peak timestamp, category, feature values, score from 0–100, evidence strength, reasons, chunk provenance, and warnings. These are intermediate visual events, not final highlight candidates or multimodal scores.

### Timestamp and seam behavior

Frames are sampled using their FFmpeg presentation timestamps, normalized to the stream's source-time origin. Variable-frame-rate timestamps are not reconstructed from nominal FPS. The selected sample timestamp is the actual selected frame PTS. On the 60 FPS smoke-test source, event onset/offset localization is quantized by the 0.5-second sample cadence, plus at most roughly one source frame (about 17 ms) for the selected frame. On VFR sources with larger presentation-time gaps, uncertainty can be larger; the event retains the measured sample timestamps rather than inventing sub-frame timing.

Chunk boundaries use a global sample grid. Each chunk seeks backward to a keyframe but discards decoded frames before its source-time start; each global sample belongs to one chunk only. The prior grayscale frame and any open event state are included in the next checkpoint, so motion and events can continue across chunk seams without duplicate frame/event emission.

### Checkpoints and recovery

Each chunk checkpoint is atomically written and validates schema, algorithm version, source manifest identity, full source SHA-256, configuration hash, source-time range, and prior state hash. Configuration/version/source changes, absent checkpoints, invalid JSON, and mismatched state cause recomputation. Completed checkpoints are reused without appending events. The final package is atomically written from per-chunk checkpoints. A source checksum change during analysis prevents the output package from being finalized. Cancellation leaves completed checkpoints available for resume and does not touch the original media.

## Files changed

- `src/ai_gaming_clipper/highlights/visual.py` — visual analyzer, event and checkpoint logic.
- `src/ai_gaming_clipper/highlights/__init__.py` — public visual API exports.
- `schemas/visual-events-v1.schema.json` — versioned intermediate event format.
- `tests/test_visual_highlights.py` — synthetic and local FFmpeg/PyAV regression tests.
- `docs/development-roadmap.md` — Phase 4.3 approval and Phase 4.4 status.
- `docs/highlight-detection-design.md` — component status and sampling configuration note.
- `reports/phase-4-audio-analysis-report.md` — records the user's Phase 4.3 PASS approval.
- `reports/phase-4-design-report.md` — updated component status.
- `reports/phase-4-visual-analysis-report.md` — this verification report.

No dependencies were installed; no model or video was downloaded; no Git commit was made.

## Automated verification

The complete suite was run with:

```bash
PYTHONPATH=src "$HOME/.venvs/ai-gaming-clipper/bin/python" -m unittest discover -s tests -v
```

Result: **129 passed, 0 failed** (102 prior audio/transcript/ingestion/transcription tests plus 27 visual tests). Visual cases cover static and black frames, brightness changes/flashes, scene changes, camera-like continuous motion, short/sustained activity, repeated frames, multiple resolutions and rates, variable-frame-rate PTS, very short and end-boundary sources, missing/corrupt media, decoder timeout/failure, chunk seams, duplicate prevention, source mutation, deterministic output, resume, corrupt/config-invalidated checkpoints, and an eight-hour synthetic timeline. The synthetic eight-hour test remains below its 5 MB Python-heap guard; it is not an eight-hour decode benchmark.

The JSON schema file parses, and the generated smoke-test package has the required top-level and event fields, finite 0–100 scores, ordered nonnegative source timestamps, and explicit unavailable signals. No JSON Schema validation dependency was installed.

## Existing two-minute Outlast smoke test

Input was the existing local video in job `20261212T053920Z-e69abe6cf7`, with manifest duration 120.014 seconds, source resolution 1280×720, and reported 60 FPS. No video was downloaded, retranscribed, or modified. Its full SHA-256 before and after analysis was identical:

`a52173d6dfc6db89486b9fb712cbddf31be6f156639297b1a791ebdec5d054ca`

Fresh analysis with defaults sampled **240 frames** at **1.99977 FPS**, 160×90 grayscale. It processed one chunk, reused zero, and reported eight events. Wall time was **19.082 s**; process CPU time was **18.905 s** (about **99.1% of one logical CPU**). Peak process RSS was **66,412 KiB** (about **65.0 MiB**). PyAV decodes in-process, so no separate FFmpeg child RSS applies. Available system RAM was 4.13 GB before and 4.16 GB after (about 3.84 and 3.87 GiB). Swap total was 7.98 GB and free swap was 7.06 GB before and after; no meaningful swap increase was observed. These are point-in-time system readings.

A separate resume call completed in **0.053 s**, processed zero chunks, reused the one valid checkpoint, returned the same eight events, and introduced no duplicates. The fresh and resume results both had `complete` status and zero invalid chunks or warnings.

### Detected visual activity events

The following are motion/visual-change observations only. Scores and strengths are not probabilities or semantic quality assessments.

| Interval | Peak | Category | Score / evidence | Selection reasons | Quality warnings |
|---|---:|---|---:|---|---|
| 00:00.000–00:00.500 | 00:00.500 | visual activity burst | 48.6 / weak | motion above adaptive baseline; activity persisted across samples | — |
| 00:41.500–00:42.500 | 00:42.500 | visual activity burst | 51.0 / moderate | motion above adaptive baseline | — |
| 00:44.500–00:48.500 | 00:47.500 | sustained visual activity | 48.9 / moderate | motion above adaptive baseline; activity persisted across samples | — |
| 00:51.000–00:51.500 | 00:51.500 | visual activity burst | 57.5 / weak | motion above adaptive baseline | — |
| 01:17.000–01:21.500 | 01:19.500 | sustained visual activity | 62.5 / moderate | motion above adaptive baseline; activity persisted across samples | — |
| 01:35.500–01:36.000 | 01:36.000 | visual activity burst | 36.7 / weak | motion above adaptive baseline | — |
| 01:42.500–01:44.000 | 01:43.000 | scene-change candidate | 63.2 / moderate | motion above adaptive baseline; large frame-change candidate | isolated frame change is not semantic evidence |
| 01:54.500–01:56.500 | 01:55.500 | sustained visual activity | 87.8 / moderate | motion above adaptive baseline; large frame-change candidate; brightness-transition candidate; activity persisted across samples | isolated frame change is not semantic evidence; brief flash candidate |

The high-scoring final event includes a large brightness and frame change; it may be a flash or scene transition rather than an interesting gameplay moment. The video was not manually reviewed frame-by-frame for highlight meaning. No semantic accuracy claim is made.

Example intermediate event (shortened only for display; the full, original values are in the generated JSON):

```json
{
  "event_id": "81352d7c00eeb7a8fca7",
  "source_identity": "4485acb6ad1625492910387484741e930d9c22521f7777be8b09511264dc4eba",
  "chunk_ids": ["chunk-00000"],
  "start_seconds": 44.5,
  "end_seconds": 48.5,
  "peak_timestamp_seconds": 47.5,
  "category": "sustained_visual_activity",
  "features": {
    "max_motion_intensity": 0.08154520697167757,
    "max_changed_fraction": 0.1297222222222222,
    "max_brightness_delta": 0.02380310457516341,
    "max_adaptive_novelty": 0.8655824482570807,
    "persistence": 0.5,
    "active_samples": 7
  },
  "visual_score": 48.9,
  "evidence_strength": "moderate",
  "available_signals": ["visual"],
  "unavailable_signals": ["transcript", "audio"]
}
```

## Limitations and readiness

- Pixel changes cannot distinguish player camera movement, game animation, combat, menus, loading screens, visual effects, or meaningful events.
- The 2 FPS setting samples more often than the approved 0.5 FPS proposal but still misses brief events between samples. Sparse analysis reduces pixel processing, although FFmpeg must decode intervening compressed frames.
- Scores/strengths are heuristic and uncalibrated. Scene transitions and camera movement can score highly; weak events are retained as possible future corroboration.
- VFR timestamps are exact selected-frame PTS, but event onset precision is constrained by sample spacing and any source timestamp gaps.
- Only a two-minute source was measured. Five-to-eight-hour decode throughput, disk behavior under long sessions, and broader game-style performance are not verified.
- The Outlast list was not manually judged for semantic interest. General highlight accuracy remains assigned to Phase 4.6.
- Transcript/audio fusion, final candidate construction, facecam analysis, clip selection, and rendering are out of scope.

The user approved Phase 4.4 and Phase 4.5 as PASS for component-level completion. General visual and multimodal semantic accuracy remains unverified and is reserved for Phase 4.6. The real gameplay evaluation framework is prepared in `docs/highlight-evaluation-plan.md`; media evaluation has not started. No Git commit was created.

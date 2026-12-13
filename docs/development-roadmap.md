# Development roadmap

## Current state
Planning and Phases 1–3 are complete. Phase 2 has local video ingestion, a permitted-URL yt-dlp adapter, persistent job manifests and sequential chunked audio extraction. Downloader timeout stabilization and 20 automated tests are recorded in `reports/phase-2-stabilization-report.md`. Phase 3 English transcription stabilization is approved; its implementation, 44 automated tests, checkpoint recovery and one manually reviewed two-minute English benchmark are recorded in `reports/phase-3-english-stabilization-report.md`. The benchmark does not establish accuracy across all English gameplay or long-video performance. The five project skills are natively discovered. Version 1 is English-only; earlier Tamil and mixed-language benchmarks remain historical and are deferred from the active scope.

| Phase | Status | Verification record |
|---|---|---|
| Phase 1 — planning and project foundation | Complete | `reports/project-vision-alignment.md` and foundation documentation |
| Phase 2 — ingestion and chunked audio extraction | Complete | `reports/phase-2-stabilization-report.md` |
| Phase 3 — English speech recognition stabilization | Complete and user-approved | `reports/phase-3-english-stabilization-report.md` |

Every completed phase requires an approved local Git checkpoint before work begins on the next phase; see `AGENTS.md` and the `project-testing` skill.

## Phase 3 — English speech recognition stabilization
Use the existing Faster Whisper multilingual `small` model with CPU INT8, four CPU threads, one worker, English transcription (not translation), word timestamps, atomic per-chunk JSON and validated checkpoint recovery. Keep language configurable for future versions while defaulting to English. Preserve raw transcript/timestamps. Benchmark English WER/CER and timestamp quality on human-verified excerpts before considering a larger model. Investigate zero-duration word timestamps without fabricating timing.

**Exit:** a permitted English sample transcribes sequentially; checkpoints resume; raw English transcript and word timestamps are preserved; measured CPU/RAM and manually reviewed English quality are reported.

## Phase 4 — automatic highlight detection
### Phase 4.1 — technical design
Define the local architecture, normalized signal scoring, candidate contract, bounded-memory processing, checkpointing and test plan. The current proposal is in `docs/highlight-detection-design.md`, `docs/highlight-scoring-rules.md`, and `schemas/highlight-candidates-v1.schema.json`; `reports/phase-4-design-report.md` records its approved status.

### Phase 4.2 — transcript analysis (component complete; user-approved)
Implement the approved deterministic transcript-analysis component as a distinct intermediate event stage. Preserve absolute ASR text/times, use explainable normalized transcript scores, and keep unavailable audio/visual signals explicit. Process transcript checkpoints sequentially with source/config validation, atomic per-chunk event checkpoints, and seam context. The current implementation is reported in `reports/phase-4-transcript-analysis-report.md`; transcript events are not final combined highlight candidates.

**Transcript-stage exit:** completed English checkpoints produce deterministic timestamped transcript events; malformed/missing checkpoints recover safely; tests cover seams and long sequential inputs. Component approved. General highlight accuracy remains unverified.

### Phase 4.2.1 — transcript evidence stabilization (component complete; user-approved)
Reduce punctuation-driven and isolated-reaction score inflation; expose weak/moderate/strong evidence; preserve weak cues for later corroboration; report exact trigger and supporting utterance intervals separately; invalidate checkpoints when the analyzer rules version changes. Results are in `reports/phase-4-transcript-stabilization-report.md`. Synthetic tests and the single existing Outlast transcript do not establish general real-world accuracy.

### Phase 4.3 — audio activity analysis (component complete; user-approved)
Implement streaming, adaptive audio activity events from the existing WAV chunks. Keep transcript and visual signals explicitly unavailable; do not fuse scores or produce final clips. The user approved this component as PASS. Checkpoint recovery and 102 tests passed. Semantic highlight accuracy remains unverified and is reserved for Phase 4.6; see `reports/phase-4-audio-analysis-report.md`.

### Phase 4.4 — sparse visual activity analysis (component complete; user-approved)
Implement configurable sparse FFmpeg/PyAV frame sampling and lightweight motion/scene-change features. The user approved Phase 4.4 as PASS for component-level completion. The approved design proposed 0.5 FPS at 160×90; Phase 4.4 evaluated the requested 2 FPS initial setting. Keep this an intermediate visual signal, separate from final candidates. General accuracy and long-video performance remain unverified; see `reports/phase-4-visual-analysis-report.md`.

### Phase 4.5 — multimodal evidence fusion (component complete; user-approved)
Validate existing transcript/audio/visual checkpoints; correlate events using configurable modality-pair windows; score with the 40/30/20/10 experimental baseline and 40/35/15/10 lower-visual alternative; construct source-bounded 20–60 second clips; preserve dialogue context; rank and suppress overlaps; checkpoint candidate proposals and keep bounded rejection explanations. The user approved Phase 4.5 as PASS for component-level completion. Both weight sets remain experimental; general highlight accuracy, production weights and long-video performance are unverified. Results are in `reports/phase-4-combined-scoring-report.md`.

### Phase 4.6 — general highlight accuracy validation (future)
Evaluate accuracy across permitted, manually reviewed gameplay with annotated true positives, false positives and misses. Phase 4.2/4.2.1 component approval and synthetic/single-transcript checks do not establish general highlight accuracy.

#### Phase 4.6.1 — evaluation framework preparation (complete; user-approved)
The user approved Phase 4.6.1 as PASS. Its blinded manual-reference annotation contract and deterministic one-to-one temporal evaluation are documented in `docs/highlight-evaluation-plan.md`. The 40/30/20/10 baseline and 40/35/15/10 alternative remain unchanged.

**Phase 4 exit:** candidate quality and missed moments are reviewed; approved candidates produce decodable clips with verified boundaries, captions, crop and source immutability.

## Phase 5 — English captions
Add editable English captions from the raw English transcript and word timestamps, with manual corrections for punctuation, casing and gaming names. Do not invent or translate dialogue. Tamil/Tanglish caption generation is deferred to a future version.

**Exit:** reviewed English captions preserve recognized speech and timing, group naturally around 2–4 words where appropriate, and contain no invented dialogue.

## Phase 6 — vertical video editing and rendering
Add 9:16 1080x1920 H.264/AAC output, ASS/libass caption rendering, conservative gameplay crop/facecam handling, manual crop correction and fallback layouts. Caption safe zones exclude top 15% and bottom 20%.

**Exit:** approved 10-minute candidates produce decodable clips with verified boundaries, captions, crop and source immutability.

## Phase 7 — Codex-assisted ranking
Export compact local JSON packages for shortlisted candidates; use the interactive Codex session to return structured selections, timestamps, reasons and suggested titles. Validate all output against candidate IDs, source bounds and selection constraints. No API wrapper; local Mode A remains available.

**Exit:** valid and malformed responses are tested, package size stays bounded, and operation succeeds without Codex.

## Phase 8 — complete automated clipping pipeline
Integrate ingestion through candidate review, captions, rendering and publishing-preparation metadata. Human approval remains mandatory before final rendering/publication as configured; uploads remain disabled by default.

**Exit:** 10-minute end-to-end acceptance passes, targeting 3–5 quality Shorts only when justified.

## Phase 9 — long-video performance and recovery
Scale the validated pipeline through 1-hour, 5-hour and 8-hour permitted inputs. Test pause/resume, interruption, disk pressure, RSS, sequential chunk coverage, cleanup, checkpoint integrity and throughput. For 5–8 hours target 10–30 clips only when sufficient quality candidates exist.

**Exit:** each duration meets documented acceptance criteria; operating limits reflect measured hardware results.

## Phase 10 — user interface and final quality verification
Only after the core pipeline and long-video behavior pass, consider a local user interface. Verify transcript correction, candidate review, crop/caption preview, manual approval, metadata and safe local file handling. No web server until separately justified and approved.

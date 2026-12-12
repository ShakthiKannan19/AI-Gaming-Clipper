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
Implement Mode A deterministic candidate generation/ranking from transcript, speech activity, audio intensity/reaction indicators and sparse visual motion/scene/static evidence. Use explainable scores, confidence and reasons; do not treat peaks or motion alone as semantic evidence. Suppress duplicates and overlaps.

**Exit:** a 10-minute sample yields 3–5 clips only if enough candidates meet quality threshold; reviewed precision/missed moments are logged.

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

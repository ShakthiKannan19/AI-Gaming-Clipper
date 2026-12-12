# Phase 3 — English transcription stabilization

**Status: PASS — implementation, tests and fresh benchmark pass; the user manually verified and approved the English transcript.** This approval covers the initial two-minute benchmark only. Version 1 is scoped to English; the Faster Whisper multilingual implementation and historical Tamil reports remain intact for future reference. No Phase 4 work was started.

## Scope and behavior

The active Version 1 product supports English gameplay transcription and English captions. Tamil and Tanglish transcription/captioning are deferred. The model remains `Systran/faster-whisper-small`; only the default `TranscriptionConfig.language` changed from `ta` to `en`. Other model/runtime defaults remain CPU INT8, four CPU threads, one worker, transcribe task, word timestamps and the existing VAD configuration. The language field remains configurable; an explicit Tamil configuration remains valid for future-version work.

Changing the language changes the transcription configuration hash. A previous Tamil checkpoint therefore cannot be silently reused for an English job; the new regression test verifies it is reprocessed. The original Tamil benchmark reports were preserved unchanged.

## Files modified

- `AGENTS.md`, `README.md`
- `docs/architecture.md`, `docs/technical-design.md`, `docs/development-roadmap.md`, `docs/testing-strategy.md`
- `docs/skills-and-agents-plan.md`
- `docs/tamil-transcription.md` and `docs/tamil-transcription-skill.md` (marked as retained/deferred future-version material)
- `docs/english-transcription-skill.md` (new Codex-format skill source)
- `reports/project-vision-alignment.md` (scope update appended; earlier alignment is retained as historical context)
- `pyproject.toml` (description only; no dependency or lockfile changes)
- `src/ai_gaming_clipper/transcription/faster_whisper.py` (default language and validation example)
- `tests/test_transcription.py` (English, default-change and zero-duration timestamp regressions)
- `reports/phase-3-english-stabilization-report.md` (this report)

The existing Tamil reports `reports/phase-3-transcription-report.md` and `reports/phase-3-optimization-report.md` were not modified or deleted.

## English transcription skill

The source at `docs/english-transcription-skill.md` follows the Codex skill YAML format. The installed skill is `.agents/skills/english-transcription/SKILL.md`; it is present in the native Codex skill catalog. This final verification also validated all five installed project skills with the Codex `quick_validate.py` validator.

## Tests

Command:

```bash
PYTHONPATH=src "$HOME/.venvs/ai-gaming-clipper/bin/python" -m unittest discover -s tests -v
```

**44 tests passed, 0 failed** in 9.501 seconds. This is the previous 41-test suite plus three tests for English text/word timestamp preservation, zero-duration word timestamp preservation, and invalidating a Tamil checkpoint when the English default is used. The configuration test now expects English and explicitly confirms Tamil remains configurable. All routine ASR tests use mocked model output.

## Fresh media benchmark

The existing downloaded English video was reused; it was not downloaded again. Source: `VZGKPhHR2GU`, “Outlast Gameplay in Slow, Clear English | Can I Survive?” The existing ingestion job pipeline probed the source, extracted mono 16 kHz PCM16 audio into one 120.014-second chunk, and wrote job artifacts under `work/jobs_english_stabilization/20261212T053920Z-e69abe6cf7/`. The pinned model was loaded from the existing cache with `HF_HUB_OFFLINE=1`; no model or dependency download occurred.

| Measurement | Result |
|---|---:|
| Source clip | 120.014 s, 1280×720, existing local file 22,780,454 bytes |
| Audio processed | 120.014 s, one mono 16 kHz PCM16 chunk |
| Transcription wall time | 38.185 s (the transcription function's internal elapsed field was 35.639 s) |
| Real-time factor | 0.318 |
| Peak process RSS high-water mark | 926,281,728 bytes (0.862 GiB) |
| Available system RAM before / after | 3,459,264,512 / 3,398,578,176 bytes (3.22 / 3.17 GiB) |
| Swap used before / after | 106,496 / 27,463,680 bytes (about 0.1 / 26.2 MiB) |
| Process CPU | 143.87 CPU seconds; 376.77% of one core averaged over transcription wall time |
| Sampled whole-system CPU | 46.88% |
| Segments / word timestamps | 12 / 200 |
| First pass | processed 1 chunk, skipped 0; complete |
| Checkpoint resume | 0.0057 s; processed 0, skipped/reused 1; `all_chunks_reused=true` |
| Benchmark working data written | 3,891,200 bytes |

The benchmark's wall timing includes model initialization and inference; Faster Whisper was already cached. The RSS figure is a process high-water mark. RAM/swap and system CPU are point/interval samples from the host and can be affected by unrelated system activity. This single 2-minute English sample does not establish long-video throughput.

### Model and decoding configuration

The generated transcript records model revision `536b0662742c02347bc0e980a01041f333bce120`, Faster Whisper 1.2.1, `language=en`, task `transcribe`, CPU INT8, 4 threads, 1 worker, word timestamps enabled, and VAD enabled with `min_silence_duration_ms=500`. The transcript's forced-language probability is model metadata, not independent language verification.

## Transcript and timestamp verification

The atomic versioned transcript is `work/jobs_english_stabilization/20261212T053920Z-e69abe6cf7/transcripts/chunk-00000.json`; the benchmark and resume evidence is `work/jobs_english_stabilization/20261212T053920Z-e69abe6cf7/benchmark.json`.

Fresh pipeline checks found 12 chronologically ordered segments, 200 word timestamps, no segment overlaps, no out-of-range timestamps, and **zero zero-duration words** in this run. The final segment ends at 119.98 s within the 120.014-second audio. Word timestamp validation permits equal start/end values because Faster Whisper can return them; the implementation preserves those values rather than shifting or stretching them. A regression test verifies that behavior.

The earlier direct comparison artifact `work/benchmarks/language-comparison/VZGKPhHR2GU-first120-720p/results/english.json` did contain a zero-duration `-` token at the exact 119.999-second crop edge. On this fresh production-pipeline run, which used the full 120.014-second extracted chunk, the final hyphen had a nonzero 119.92–119.98s interval. The difference is consistent with a boundary-sensitive model timestamp; it does not justify fabricating an adjustment. Inspect any zero-duration token against its source audio before editorial use.

## Complete recognized transcript for manual verification

The text below is the complete verbatim segment text emitted in the fresh pipeline run. Word-level timing details remain in the transcript JSON. No normalization or correction has been applied.

| Source time | Raw recognized text |
|---|---|
| 0.00–10.82 | ` Hello! My name is Kenzo and in this video I will play Outlast while speaking slow and simple English` |
| 10.82–18.18 | ` to help you practice your English listening skills. This video is part of a special series of videos` |
| 18.18–26.26 | ` that I'm making to celebrate Halloween time. Last week I played a scary mod in Minecraft.` |
| 27.15–36.33 | ` This week I'm playing Outlast. I'll start a new game and I'll play on normal difficulty.` |
| 37.97–45.55 | ` This reminds me that Outlast is rated M for people 17 years old or more.` |
| 46.33–51.29 | ` So if you are younger than 17, don't watch this video.` |
| 53.68–68.58 | ` Oh, I'm driving a car? I'm listening to the radio. I'm listening to FM 107.9. It looks like I'm` |
| 68.58–80.64 | ` approaching some sort of building. I'm driving down a dirt road. It's not a paved road. No,` |
| 80.64–93.86 | ` it's a dirt road. It looks like a very bumpy ride. An asylum. Mount massive asylum. Okay, I think I'm` |
| 93.86–107.62 | ` going to get out of my car here. I turned off my car. Ooh, I have some files. In Outlast,` |
| 108.10–114.12 | ` I'm going to be collecting a bunch of these papers. I'm not going to read all of these` |
| 114.12–119.98 | ` notes. I'll just close it. Ooh, I picked up-` |

The last phrase is cut at the sample boundary. The user reports manually comparing the transcript with the original gameplay video and approves its recognition quality for this initial benchmark. No manually transcribed reference text was supplied, so no WER/CER is available.

## Known limitations and readiness

- Manual review found the initial sample acceptable; this does not establish accuracy across English gameplay videos, accents, noisy conditions, or long videos. Model-returned word probabilities are not accuracy measurements.
- Zero-duration word timestamps can occur at clip boundaries; values are preserved and must be reviewed rather than fabricated or silently changed.
- The transcript ends mid-utterance because the permitted benchmark file covers only two minutes.
- This short sample does not demonstrate memory/thermal behavior for long videos or guarantee English accuracy across accents, noisy gameplay, or different speaking rates.
- Tamil/Tanglish benchmark findings are preserved but do not validate the new English-only Version 1 scope.
- No dependency/model changes, additional downloads, source edits, Git commits, or Phase 4 implementation occurred.

**Phase 3 English stabilization: PASS.** Fresh inference, output validation, word timestamps, checkpoint reuse, all 44 tests, and user manual review of the initial transcript passed. Long-video performance and general English recognition accuracy remain unverified. Phase 4 was not started.

## Final Phase 3 verification

### Skills

All five installed skill files exist under `.agents/skills/`: `video-ingestion`, `ffmpeg-processing`, `low-memory-processing`, `project-testing`, and `english-transcription`. Each file has a YAML frontmatter block with a matching `name`, a non-empty `description`, and a non-empty instruction body. YAML parsing and Codex `skill-creator/scripts/quick_validate.py` both passed for every skill. The current native Codex skill catalog lists all five, so this is native discovery, not merely manual file inspection.

I invoked/applied the `english-transcription` and `project-testing` skill instructions for this verification: the former's English transcription, timestamp-preservation, and checkpoint expectations were checked against the existing configuration/results; the latter's full-suite and mocked-ASR testing requirements were followed. The other three skills were inspected and their files/format verified; no media-processing operation was needed in this final audit.

### Scope, configuration, tests, and Git

The active instructions and documentation (`AGENTS.md`, `README.md`, architecture, technical design, roadmap, testing strategy, and skills plan) consistently state English-only Version 1 with Tamil/Tanglish deferred. The production `TranscriptionConfig()` was loaded from the project environment and reports `language=en`, `model_name=Systran/faster-whisper-small`, revision `536b0662742c02347bc0e980a01041f333bce120`, CPU, INT8, four CPU threads, one worker, transcription task, word timestamps enabled, and the configured VAD filter. The language remains configurable and the multilingual model implementation remains available. Historical Tamil benchmark reports remain present.

The complete test command was rerun:

```bash
PYTHONPATH=src "$HOME/.venvs/ai-gaming-clipper/bin/python" -m unittest discover -s tests -v
```

**44 tests passed, 0 failed** in 7.701 seconds. Tests use mocked ASR where applicable; this verification did not rerun transcription.

`git check-ignore -v --no-index` confirmed that the existing benchmark MP4, extracted WAV, generated transcript/job JSON under `work/`, `.env`/local secret examples, credential paths, `.cache/`, and `models/` paths match ignore rules. Actual generated media, audio, benchmark JSON, and transcript files are under ignored `work/`. The Faster Whisper model cache resolves to `/home/shakthi/.cache/ai-gaming-clipper/models`, outside the project repository. The project-local search found no credential/secret/cookie/key/pem-named files. `git status --short --branch` reports “No commits yet on main” and lists the initial project tree as untracked; `work/`, fixtures, and Python bytecode are ignored. No commit was created. The installed `.agents/skills/` directory is intentionally visible to Git as project content, not ignored.

### Remaining blocker and status

The user has manually checked the complete transcript above against the original gameplay video and approved its quality for this initial English sample. No human reference transcript was supplied, so WER/CER is unavailable. This does not verify recognition accuracy across other English gameplay or long-video performance.

**Final Phase 3 status: PASS — the user approved the manually reviewed initial benchmark transcript.** No dependencies/models were installed or downloaded, no media was downloaded, no transcription was rerun, and Phase 4 was not started.

# Phase 3.1 — Transcription quality and performance optimization

**Status: PARTIAL — manual speech/reference review is required.** Audio extraction and benchmark mechanics were checked, and fresh short-clip inference comparisons were run on the already-authorized, cached media/model. None of the tested changes has proven a recognition-quality improvement against ground truth. The production configuration was left unchanged; no full 10-minute benchmark was rerun, no dependencies/model were installed/downloaded, and Phase 4 was not started.

## Scope and skills

Read `AGENTS.md`, `docs/architecture.md`, `docs/technical-design.md`, `docs/development-roadmap.md`, `docs/testing-strategy.md`, the Phase 3 report, and the prepared Tamil transcription skill. Read and followed the installed `ffmpeg-processing`, `low-memory-processing`, `project-testing`, and `video-ingestion` skills. These are also exposed in the Codex skill catalog. `tamil-transcription` remains a project-prepared skill file, not an installed/native skill.

The test source and experiment outputs are in `work/benchmarks/phase-3.1/`; the original downloaded video, extracted ten-minute WAV, original transcript, and prior benchmark artifact were not modified. Experiment calls used a new Python process and `WhisperModel.transcribe()` directly on each WAV excerpt. They did not call `transcribe_job()`, read/write ASR checkpoints, or reuse a prior transcript. Model loading was timed separately from inference. The existing cached model was required with `HF_HUB_OFFLINE=1` and `local_files_only=True`.

## Root cause investigation and audio verification

The saved input is `work/benchmarks/m5GBe7_CcQ0-first600-720p-1d300e2b/downloads/m5GBe7_CcQ0.mp4`. FFprobe reports AV1 video at 1280×720 and one Opus audio stream: 48 kHz, stereo, 136 kb/s, duration 600.014 s. Its stream language tag says `eng`, but it is the only audio stream; it is not evidence that the spoken language is English. The existing extractor decodes the first/only audio stream and downmixes to mono PCM16 at 16 kHz. The extracted `chunk-00000.wav` is 599.999 s with 9,599,984 samples, matching the source duration within 15 ms.

The WAV had peak −2.09 dBFS, whole-file RMS −26.27 dBFS, and no samples at/near PCM full scale (maximum absolute sample 25,765/32,767). One-second RMS varied widely, indicating quiet intervals mixed with louder audio, rather than clipping. In a 20-second source check, left/right RMS levels were −23.90/−23.90 dBFS, correlation was 0.992, and their mono average was −23.92 dBFS; downmix phase cancellation is not indicated for that check. FFmpeg `silencedetect` at −50 dB for at least 3 seconds found no confirmed full silence across the 10-minute WAV, although low-level or quiet stretches exist.

These measurements establish that the selected stream is decodable and the extraction format/duration are correct. They do **not** establish which intervals contain intelligible human speech: no human listening/reference transcript was available during this run. The three review clips below were selected because the prior transcript had ASR activity there, not because their speech content has been verified.

### Original baseline

- Model: `Systran/faster-whisper-small`, revision `536b0662742c02347bc0e980a01041f333bce120`, already cached at `/home/shakthi/.cache/ai-gaming-clipper/models`.
- CPU, INT8, 4 CPU threads, 1 worker; language forced to `ta`; task `transcribe`; word timestamps on.
- VAD on with `min_silence_duration_ms=500`.
- The application does not set `beam_size`; Faster Whisper's installed API default is 5. Other decode defaults remain library defaults: `best_of=5`, `patience=1`, `condition_on_previous_text=True`, and temperature fallback `[0.0, 0.2, …, 1.0]`.
- The original ten-minute run measured 1,688.228 s transcription time (RTF 2.814), 1.345 GiB peak process/child RSS, and 11 segments/49 word timestamps. Its first pass processed 1 chunk and skipped 0; only the separate 0.035 s resume pass reused that checkpoint. Thus the reported 28m08s ASR time was fresh inference, not checkpoint reuse.

The project’s local `run_benchmark()` path can encounter an existing completed job on repeat invocation. The current implementation times `transcribe_job()` without rejecting a first call that reused completed checkpoints; such a rerun could therefore report near-zero ASR time. This caveat does not invalidate the recorded YouTube benchmark (its first pass processed the chunk), but a future repeat local benchmark must use a fresh job or explicitly assert `processed_chunks > 0`. The excerpt runner used here avoided the issue entirely.

## Short excerpt selection

All timestamps below are absolute times in the source video; clips were cut losslessly from the existing extracted PCM WAV. Please confirm whether each interval actually contains clear speech, mixed Tamil-English, gameplay noise/reactions, or silence. The text snippets below are ASR results, **not** reference transcripts.

| Source range | Duration | Why selected | Review request |
|---|---:|---|---|
| 136–170 s | 34 s | Prior ASR had a Tamil/code-switching cluster and a possible reaction cue | Confirm the spoken Tamil/English and whether `ஓ` is an actual reaction |
| 510–545 s | 35 s | Prior ASR included a possible gaming term (`pickaxe`) | Confirm whether speech is present, what game terms are spoken, and whether loud game audio masks it |
| 570–600 s | 30 s | Prior ASR had a Tamil/game-term phrase near the end | Confirm actual speech, any reaction, and whether any portion is quiet/silent |

No WER/CER was calculated because manually verified references have not been supplied. Segment/word counts are descriptive only, not accuracy measures.

## Controlled configuration comparisons

One variable was changed at a time around the original 136–170s excerpt. The same small model/revision and audio excerpt were used; each row is a separate fresh process/inference. The three original-setting excerpt rows provide context for excerpt-dependent variation. All runs were sequential. Model load was about 1.1–1.5 s; table time/RTF below is inference only. RAM is process peak RSS. CPU is process CPU as a percentage of one core; system CPU is a sampled whole-system interval. Host readings varied during the sequential run, with approximately 3.37–4.58 GiB RAM available and 1.47–1.49 GiB swap used before calls.

| Excerpt/configuration | ASR seconds (RTF) | Peak RSS | Process CPU / system CPU | Segments / timed words | Result notes |
|---|---:|---:|---:|---:|---|
| 136–170 original: VAD on, beam 5, ta, 4 threads | 111.13 (3.269) | 1.236 GiB | 389% / 49.05% | 7 / 42 | Tamil-script output mixed with suspicious English/model artifacts |
| 136–170 VAD off | 97.70 (2.874) | 1.218 GiB | 392% / 42.15% | 1 / 2 | Only one short phrase emitted; not evidence that VAD-on segments are all correct |
| 136–170 beam 1 | 150.40 (4.423) | 1.236 GiB | 391% / 40.81% | 8 / 44 | Slowest 4-thread variant; output highly variable |
| 136–170 beam 3 | 94.03 (2.766) | 1.236 GiB | 392% / 42.35% | 3 / 43 | Faster than this excerpt’s baseline, but transcript remains unverified |
| 136–170 threads 6, run 1 | 91.87 (2.702) | 1.243 GiB | 586% / 59.41% | 0 / 0 | Empty transcript despite same excerpt/settings otherwise |
| 136–170 threads 6, repeat | 165.69 (4.873) | 1.215 GiB | 584% / 59.33% | 7 / 45 | Different text/output and much slower; not repeatable benefit |
| 136–170 language auto | 103.69 (3.050) | 1.236 GiB | 392% / 43.00% | 6 / 25 | Detected `ta` with probability 0.974; output added non-Tamil script fragments |
| 136–170 FFmpeg `loudnorm=I=-23:TP=-3:LRA=7` | 102.83 (3.024) | 1.243 GiB | 393% / 42.64% | 6 / 44 | Output changed substantially; no demonstrated quality improvement |
| 136–170 `condition_on_previous_text=False` | 88.92 (2.615) | 1.236 GiB | 392% / 42.36% | 0 / 0 | Fastest result but emitted nothing; unacceptable as a speed optimization |
| 510–545 original: VAD on, beam 5, ta, 4 threads | 96.55 (2.758) | 1.233 GiB | 392% / 42.52% | 9 / 36 | Mixed scripts; contained a large overlapping timestamp anomaly |
| 510–545 VAD off | 167.55 (4.787) | 1.185 GiB | 391% / 42.64% | 10 / 49 | Slower and garbled; the prior overlap anomaly did not recur in this one run |
| 570–600 original: VAD on, beam 5, ta, 4 threads | 87.05 (2.902) | 1.233 GiB | 392% / 42.52% | 5 / 35 | Output had many non-Tamil fragments; no reference available |

The table shows no justified global setting change. Beam 3 was quicker than beam 5 on one crop, but that is not a quality result. Beam 1 and threads 6 were slower/unstable. VAD-off gave fewer words on the 136–170s crop and slower processing on 510–545s; VAD-on retained 22.896/34 s in the first crop and 33.624/35 s in the second. This does not show VAD removed identifiable speech, and segment counts alone cannot diagnose omissions. Automatic detection selected Tamil but was no more trustworthy than forced Tamil. Normalization changed results without evidence that it recovered more real speech; source audio was not clipped or phase-cancelled.

The short-crop RTF range (2.76–4.87 including tested changes) is highly variable and not a stable long-video throughput estimate. Every trial remained slower than real time. Four-thread runs used about 3.9 CPU-seconds per wall second; six-thread runs used about 5.8, yet the two six-thread results disagreed sharply. The process RSS range was 1.185–1.243 GiB. Available RAM and swap did not show a material sustained degradation during these short sequential trials; the whole-machine CPU samples were about 41–59%.

## Transcript and timestamp observations

Verbatim samples from the fresh runs (Tamil/English punctuation and scripts kept as emitted):

| Timestamp | Configuration | Raw ASR excerpt |
|---|---|---|
| 136.00–142.18 | Original 4-thread baseline | `இப்போது நான் சவ entails பெண்ணி எடுக்கவன் இப்படி செய்யக்கவேற்றோ என்னுடைய தெரியும்.` |
| 147.52–149.96 | Original 4-thread baseline | `ஓ. ஐந்த அடித்து பிறகு உள்ளே.` |
| 516.75–519.09 | 510–545 original baseline | `ப் போ幹嘛 pierwszyகர் கோ puerta பாகியின்ோ` |
| 521.34–540.33 | 510–545 original baseline | `ஒன்று செய்துட்டோம்` |
| 521.50–522.78 | 510–545 original baseline | `ஏது நாம் எடுத்து comigo அமைப்படுத்து` |
| 575.60–580.08 | 570–600 original baseline | `ஊஷார்த Linda யாவே அடிலேயும் வி warrantyயனாக ஓக்ஜத்தின் சென்று இருக்காம` |

The 521.34–540.33 segment spans 19 seconds and overlaps the following 521.50–522.78 segment. The paired VAD-off call on that same crop instead emitted chronological, non-overlapping segments, but its transcript remained poor and its RTF worsened to 4.787. One paired short run cannot identify whether this is a VAD/model timestamp interaction or an isolated decode artifact. Existing timestamp validation enforces valid bounds and chronological starts, but permits overlapping segment intervals; do not treat the timestamp checks in the prior 10-minute report as proof of non-overlap. The overlap should be checked against the source before using the transcript.

## Checkpoint and recovery assessment

The prior ten-minute benchmark artifact records `processed_chunks=1`, `skipped_chunks=0` on the timed pass and `processed_chunks=0`, `skipped_chunks=1` on the separate resume pass. Thus checkpoint reuse did not reduce its 28m08s inference measurement. All Phase 3.1 config trials used fresh direct model inference on newly cut excerpts, not the transcript checkpoints. No full ten-minute rerun was made.

## Recommendation, estimates, and readiness

Keep the current production defaults (Tamil forced, VAD on, 4 threads, one worker, CPU INT8, word timestamps, implicit beam 5) for now. No result establishes a quality-safe speed/accuracy improvement, and no settings or application source code were changed. After you confirm speech/reference text for these samples, beam 3 can be reconsidered as a targeted follow-up because it was the only tested beam alternative faster than beam 5 on the same crop; it must be compared against corrected words before adoption. Do not increase threads or disable VAD based on these data.

The most representative full-source measurement remains the prior 10-minute RTF 2.814. Its linear ASR-only projections remain about **2h49m for 1 hour**, **14h04m for 5 hours**, and **22h31m for 8 hours**. They exclude downloading and extraction, assume constant throughput, and do not account for thermal throttling or machine load. Short-crop results were too variable to improve those estimates; they reinforce that all tested configurations are slower than real time. RTF ≤1 was not achieved.

The 41 existing tests were rerun after the investigation:

```text
PYTHONPATH=src "$HOME/.venvs/ai-gaming-clipper/bin/python" -m unittest discover -s tests -v
Ran 41 tests in 10.160s — OK
```

No application implementation changed, so no tests were added. The experimental runner and audio excerpts are reproducibility artifacts, not production pipeline code. No model/dependency downloads, new dependencies, source-media changes, commits, or Phase 4 work occurred.

### Installing the prepared `tamil-transcription` skill

Run these commands yourself in the Fedora host terminal; they create only the user-approved project-local skill path and do not change sandbox permissions:

```bash
cd "/run/media/shakthi/MY LIFE/Project/AI Gaming Clipper"
mkdir -p .agents/skills/tamil-transcription
cp docs/tamil-transcription-skill.md .agents/skills/tamil-transcription/SKILL.md
```

The skill is not claimed as natively discovered until Codex refreshes/reloads its skill catalog and lists `tamil-transcription`.

**Phase 3 readiness: PARTIAL.** Audio ingestion/extraction, fresh-run experiment isolation, and regression tests are verified. Tamil recognition quality, voice/noise/silence labels, and the timestamp-overlap case still need human review. Wait for that review and approval before another complete ten-minute benchmark or Phase 4.

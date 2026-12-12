# Phase 3 — English/Tamil language comparison

**Status: PARTIAL — one paired comparison completed; manual reference review pending.** The replacement English URL was accessible without sign-in. The first two minutes were downloaded at 720p, extracted with the project's existing pipeline, and compared with an equal-duration crop from the previously authorized Tamil sample. Both ASR runs used fresh inference with the existing cached Faster Whisper model and identical decoding/resource settings except the forced language. No verified reference transcript was supplied, so accuracy and recognition quality cannot be scored. These two samples do not establish a general language effect.

## Skills and approach

Read and followed `AGENTS.md`, architecture, technical design, roadmap, testing strategy, Phase 3/3.1 reports, and the installed `video-ingestion`, `ffmpeg-processing`, `low-memory-processing`, and `project-testing` skills. No production code or settings changed.

The English URL was validated and its metadata retrieved before downloading. The existing `download_video()` was called with the explicit range `(0, 120)` and `max_height=720`; it has no full-download fallback. Existing `probe_video()` and `extract_audio_chunks()` handled media validation and extraction. Inference used the Phase 3.1 excerpt runner directly with `WhisperModel.transcribe()` in separate processes. It did not call the resumable transcription job, read checkpoints, or reuse transcripts. `HF_HUB_OFFLINE=1` and `local_files_only=True` required cached model files.

## Source and download

- URL: `https://youtu.be/VZGKPhHR2GU`; video ID `VZGKPhHR2GU`.
- Metadata: **“Outlast Gameplay in Slow, Clear English | Can I Survive?”**, 1,637 seconds, source metadata resolution 3840×2160.
- Downloaded media: **120.014 s**, independently probed at **1280×720**, 60 fps, with audio; **22,780,454 bytes** (about 21.7 MiB). Download took **83.285 s**. No full-video fallback or additional video download occurred.
- English inference WAV: first extracted chunk, **119.999 s**, mono 16 kHz PCM16.
- Tamil comparison WAV: exact **120.000 s** from source times **120–240 s** of the earlier authorized Minecraft sample, mono 16 kHz PCM16. This includes the earlier candidate dialogue around 136–168s. Its samples from 136–170s were checked byte-for-byte against the prior excerpt.
- The 120.014-second container yielded a final additional 0.014-second extraction chunk; that tail was not part of inference. Effective comparison duration differs by 1 ms.
- Download path: `work/benchmarks/language-comparison/VZGKPhHR2GU-first120-720p/downloads/VZGKPhHR2GU.mp4`.

## Paired configuration

Both calls used `Systran/faster-whisper-small`, revision `536b0662742c02347bc0e980a01041f333bce120`, from `/home/shakthi/.cache/ai-gaming-clipper/models`:

| Setting | English | Tamil |
|---|---|---|
| Device / compute type | CPU / INT8 | CPU / INT8 |
| CPU threads / workers | 4 / 1 | 4 / 1 |
| Forced language | `en` | `ta` |
| Task | `transcribe` | `transcribe` |
| Beam size | 5 | 5 |
| Word timestamps | enabled | enabled |
| VAD | on; `min_silence_duration_ms=500` | same |
| Other decoding parameters | Faster Whisper defaults: `best_of=5`, `patience=1`, prior-text conditioning on, temperature fallback 0.0 through 1.0 | same |

Model load took 1.204s for English and 1.181s for Tamil; inference timing below starts after model initialization and includes exhausting the lazy segment iterator. Language was forced, so the returned language probability of 1.0 is not an independent language-identification or quality measure.

## Measurements

RAM is each fresh process's RSS high-water mark. Process CPU is CPU time as a percentage of one core; system CPU is an interval sample. System available RAM and swap values are point samples immediately around each inference.

| Measurement | English (0–120s) | Tamil (120–240s) |
|---|---:|---:|
| Effective audio duration | 119.999 s | 120.000 s |
| Inference time | **36.409 s** | **306.712 s** |
| Real-time factor | **0.303** | **2.556** |
| Peak process RSS | 1,019,981,824 bytes (0.950 GiB) | 1,335,443,456 bytes (1.244 GiB) |
| Process CPU | 143.86 CPU seconds; 395.12% of one core | 1,200.10 CPU seconds; 391.28% of one core |
| Sampled system CPU | 40.32% | 41.73% |
| Available RAM before / after | 4.32 / 4.27 GiB | 4.44 / 4.33 GiB |
| Swap used before / after | 1.48 / 1.48 GiB | 1.48 / 1.48 GiB |
| VAD-retained duration | 99.455 s | 96.640 s |
| Segments / word timestamps | **12 / 199** | **4 / 16** |
| Segment order / segment overlap | Chronological / none | Chronological / none |
| Word timestamp anomalies | One zero-duration punctuation token (`-`) at 119.96s | Two zero-duration tokens at 232.64s and 233.34s |

The measured Tamil inference was **8.42×** the English inference time on this pair. The previous ten-minute Tamil run measured RTF 2.814; this matched 120-second Tamil crop measured RTF 2.556. The English video title and recognized output suggest dense, slow narration, while the Tamil file is Minecraft gameplay and the selected crop produced only four short ASR segments near its end. Overall audio levels were similar: English peak/RMS −3.02/−23.69 dBFS; Tamil −3.13/−25.31 dBFS. Similar loudness and VAD-retained duration do not imply similar speech density or signal-to-game-noise ratio.

## Complete recognized text

Text below is verbatim Faster Whisper segment output. Word timings and raw model metrics are in the JSON result artifacts. No transliteration, correction, or translation was applied.

### English — detected `en`, forced `en`

| Absolute timestamp | Recognized text |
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
| 93.86–107.62 | ` gonna get out of my car here. I turned off my car. Ooh, I have some files. In Outlast,` |
| 108.10–114.14 | ` I'm going to be collecting a bunch of these papers. I'm not going to read all of these` |
| 114.14–119.96 | ` notes. I'll just close it. Ooh, I picked up-` |

### Tamil — detected `ta`, forced `ta`

| Absolute timestamp | Recognized text |
|---|---|
| 231.36–233.34 | ` அது உங்களுக்கு என்ன நே தெரிய` |
| 236.06–238.18 | ` விடன் பிக்கிக்கச் செய்வோம் செய்வோம் முதல்லாம்` |
| 238.18–239.48 | ` அப்பொழுது நம்மில் கருக்கும் நினைக்கிறேன்` |
| 239.48–239.98 | ` ஏதாவது டோர்` |

Artifacts, including word timings and raw segment metrics:

- English: `work/benchmarks/language-comparison/VZGKPhHR2GU-first120-720p/results/english.json`
- Tamil: `work/benchmarks/language-comparison/VZGKPhHR2GU-first120-720p/results/tamil.json`
- Audio excerpts: `work/benchmarks/language-comparison/VZGKPhHR2GU-first120-720p/excerpts/`

## Timestamp and quality assessment

Both segment lists are chronological, within their respective source intervals, and have no overlapping segment intervals. The Tamil run's source-absolute times correctly map the excerpt offset: it ends at 239.98s within the 240s crop endpoint. The English run has a zero-duration final punctuation/hyphen word timestamp; the Tamil run has two zero-duration word timestamps. These are timing anomalies, not extra speech. No manually aligned reference timestamps were available, so timestamp accuracy beyond range/order/overlap checks is unverified.

The English text is fluent and internally coherent, while the Tamil text is sparse and several phrases look questionable. This is an output inspection only, not a verified quality score. The requested manual verification cannot be completed by comparing ASR output with itself; no independently verified reference transcript or human audio review was available. Do not infer WER/CER or claim English accuracy from fluency. Word confidence probabilities are not accuracy scores.

## Interpretation and limits

This one pair shows that English inference was much faster than Tamil inference under nominally identical decoding settings. It does **not** prove Tamil is intrinsically slower or that language alone caused the gap:

- The English sample is slow, clear English Outlast narration; the Tamil counterpart is Minecraft gameplay from a different video. Speech rate, speaking pauses, game audio, recording mix, voice activity, and acoustic conditions are confounded with language.
- The model's VAD retained about 99.5 seconds for English and 96.6 for Tamil, but VAD-retained audio is not a human speech-duration measurement; gameplay noise can count as activity.
- The model emitted 199 English timed words and 16 Tamil timed words. Counts describe these outputs and do not prove which speech was missed or hallucinated.
- The Tamil 120-second run did not reproduce the prior short-excerpt outputs around 136–168s, although a byte-identical 136–170s WAV had produced text when transcribed alone. Input context length can therefore affect emitted output, independently of language; the prior short output itself was unverified and may have been erroneous.
- CPU usage stayed near four cores for both. The English run used less peak RSS and substantially less CPU time, but one pair cannot establish a general memory/runtime difference.
- No checkpoint was reused. Each ASR run loaded the cached model in a fresh process and performed inference once. No additional model/dependency download or configuration experiment was performed.

## Verification and status

No application source or production configuration changed. No Git commit was created and Phase 4 was not started. The full 41-test suite was not rerun because this task made no code changes; the latest verified result remains 41 passing tests in `reports/phase-3-optimization-report.md`.

**Readiness: PARTIAL.** The paired speed/resource/transcript measurements are complete, but manually verified English and Tamil speech/reference excerpts are still needed to compare recognition quality and assess speech density, noise, and omissions. Please review the complete text above against the two videos, especially the Tamil crop at 120–240s and the English opening/gameplay narration. No further full-video benchmark or Phase 4 work is pending authorization.

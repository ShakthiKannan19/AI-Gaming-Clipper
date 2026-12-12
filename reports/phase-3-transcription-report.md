# Phase 3 — Tamil speech recognition

**Status: PARTIAL.** The first permitted real-media benchmark completed, the bounded 720p first-ten-minute download and transcription pipeline ran end to end, and all 41 automated tests pass. The ASR output contains apparent errors and awaits the user's manual comparison with the original video. No recognition-accuracy claim is made; Phase 4 remains blocked pending that review and approval.

## 1. Dependencies installed and versions

Installed with `uv` into the approved environment `/home/shakthi/.venvs/ai-gaming-clipper` (Python 3.12.16). The dependency declarations and exact resolver versions are recorded in `pyproject.toml` and `uv.lock`. Runtime dependencies are pinned to `faster-whisper==1.2.1` and `av==18.1.1`; the remaining resolved environment is:

| Package | Installed version | Package | Installed version |
|---|---:|---|---:|
| anyio | 4.16.0 | av | 18.1.1 |
| click | 8.5.1 | ctranslate2 | 4.9.2 |
| faster-whisper | 1.2.1 | filelock | 4.5.0 |
| flatbuffers | 25.12.19 | fsspec | 2026.9.0 |
| h11 | 0.16.0 | hf-xet | 1.8.2 |
| httpcore2 | 2.18.1 | httpx2 | 2.18.1 |
| huggingface-hub | 2.7.0 | idna | 3.22 |
| numpy | 2.5.5 | onnxruntime | 1.32.0 |
| packaging | 26.4 | protobuf | 7.37.0 |
| PyYAML | 6.0.4 | tokenizers | 0.23.3 |
| tqdm | 4.70.1 | truststore | 0.10.5 |
| typing-extensions | 4.16.0 | | |

No NVIDIA/CUDA Python packages were installed. CTranslate2 reports CPU support for `int8`. Python 3.12 is supported by the pinned Faster Whisper release (PyPI metadata requires Python 3.9 or newer). The approximate dependency wheel download was 120 MiB. Before installation, the home filesystem had about 37 GiB free and the host reported about 3.4 GiB available RAM.

The first resolver selected PyAV 19.0.2, which failed at decode because Faster Whisper 1.2.1 still passed the removed `metadata_errors` option to `av.open`. The upstream project documents this incompatibility; PyAV 18.1.1 is the latest non-yanked compatible release. The pinned venv was updated and the real decode smoke test passed afterward. [Faster Whisper compatibility issue](https://github.com/SYSTRAN/faster-whisper/issues/1589), [PyAV 18.1.1 release](https://pypi.org/project/av/18.1.1/)

## 2. Model source, size, license and cache

- Repository: [`Systran/faster-whisper-small`](https://huggingface.co/Systran/faster-whisper-small), a multilingual CTranslate2 conversion of OpenAI Whisper small; the model card lists 99 languages and MIT licensing. [Official model card](https://huggingface.co/Systran/faster-whisper-small)
- Pinned revision: `536b0662742c02347bc0e980a01041f333bce120`.
- Model data downloaded: approximately **486 MB** (model weights 483,546,902 bytes plus tokenizer, vocabulary and config files). The model’s converted repository lists MIT; the underlying OpenAI Whisper model card lists Apache-2.0. [OpenAI Whisper model card](https://huggingface.co/openai/whisper-small)
- Cache: `/home/shakthi/.cache/ai-gaming-clipper/models` on the Linux Btrfs home filesystem. The repository remains outside the project tree and cannot be committed. If a caller chooses a project-local cache instead, the project ignores `.cache/` and `models/` directories.
- The model was downloaded from the official Hugging Face repository at the pinned revision. The runtime uses no API key or paid service.

## 3. Files created and modified

- Added `src/ai_gaming_clipper/transcription/faster_whisper.py` and package initializer: configuration, CPU model loading, verified chunk processing, timestamp validation, JSON transcript writes, checkpoint recovery and streaming deduplication.
- Added `src/ai_gaming_clipper/transcription/benchmark.py`: local-file benchmark workflow and resource measurements.
- Added `schemas/transcript-v1.schema.json` and `docs/tamil-transcription.md`.
- Added 18 mocked tests in `tests/test_transcription.py`; the original 20 tests remain intact.
- Updated `pyproject.toml`, generated `uv.lock`, and added an explicit `uv.lock` Git ignore negation so the lock is visible to Git.
- Updated `docs/development-roadmap.md` to record the Phase 3 implementation and remaining real-sample acceptance.
- Added `docs/tamil-transcription-skill.md` as the project-specific skill source. The sandbox denied creating `.agents/skills/tamil-transcription/`; no permissions were changed. Safe host-terminal copy instructions are in `docs/tamil-transcription.md`.
- No existing ingestion or audio extraction source was rewritten. Source video/audio is read only; generated chunks and transcripts live under the job directory.

## 4. Skills used and verified

The Codex session exposes the four foundation skills in its native skill catalog: `ffmpeg-processing`, `low-memory-processing`, `project-testing`, and `video-ingestion`. I read their `SKILL.md` instructions and followed the applicable rules for sequential processing, bounded resources, source preservation, mocked tests, and reporting actual results. `video-ingestion` applies to job/source identity and was reviewed for the interface. The new `tamil-transcription` skill is prepared in documentation but was not natively installed because writes below `.agents/skills/` are blocked by the sandbox; the report does not claim native discovery for it.

## 5. Transcription architecture

`transcribe_job(job_dir)` consumes completed chunks from the existing job manifest, validates mono 16 kHz PCM16 WAV metadata and SHA-256, sorts chunks by index, and creates one Faster Whisper model for the call. It uses multilingual small, CPU, INT8, four CPU threads, one worker, language `ta`, task `transcribe`, word timestamps enabled, and configurable VAD (default on with a 500 ms minimum silence interval). Translation is rejected by configuration validation. The model is loaded lazily, so ingestion and unit tests do not need to load it.

Chunk transcript JSON is written atomically beneath `job_dir/transcripts/`. Only one chunk is transcribed at a time. `iter_transcript_segments()` reads one chunk document at a time, avoiding construction of a job-wide transcript list. Faster Whisper decodes the current audio chunk in memory; the workload is bounded by the configured audio chunk duration (30 minutes by default), not by the full source video duration.

## 6. Transcript JSON and timestamp verification

Each JSON document follows schema version `1.0` and the published JSON Schema. It records job ID, source fingerprint and duration, model repository/revision and package version, full transcription/VAD configuration, chunk ID/absolute range/audio SHA-256, processing status and language metadata, and source-absolute segment and word timestamps. It keeps the ASR text verbatim. Raw `avg_logprob`, `no_speech_prob`, `compression_ratio`, and word `probability` are stored only when returned by Faster Whisper; no confidence scores are invented. Missing word timestamps are JSON `null`.

Segment and word ranges are checked for finite, chronological, chunk-relative and source-duration bounds before an artifact is committed. Relative timestamps are converted by adding the audio chunk’s `start_seconds`. Empty/silent chunks produce a valid completed document with an empty `segments` array. Adjacent chunk transcripts with identical text within one second are marked with `duplicate_of` by the streaming iterator; raw ASR checkpoint files are not edited, and consumers omit marked duplicates by default.

Audio chunks have disjoint boundaries and no overlap audio. Speech crossing a cut may be clipped or recognized incompletely at that edge; missing acoustic context cannot be reconstructed. The seam deduper can suppress repeated complete text but cannot repair truncated words. This limitation requires review on the permitted sample.

## 7. Checkpoint and recovery verification

Each completed transcript is atomically replaced and flushed before its SHA-256 is added to the atomically written job manifest. Checkpoint reuse requires matching manifest source identity, model name/revision, Faster Whisper version, serialized configuration hash, audio chunk checksum and transcript document checksum/schema. Interrupted, missing, malformed or checksum-mismatched chunks are rerun. A changed model/configuration/source identity invalidates reuse. Completed silent chunks are reusable. A process interruption preserves completed chunks and leaves the in-flight chunk to be rerun; ordinary transcription failures are recorded as failed.

Mocked tests cover two-chunk absolute offsets, interrupted/resumed processing, corrupted checkpoint replacement, source/model/configuration changes, checksum validation, and seam duplicate marking while preserving raw JSON.

## 8. Automated test results

Command:

```bash
PYTHONPATH=src "$HOME/.venvs/ai-gaming-clipper/bin/python" -m unittest discover -s tests -v
```

**41 tests passed, 0 failed** in the final run (23 ingestion/audio tests plus 18 transcription tests; 9.806 seconds). This includes three downloader regressions for first-ten-minute/720p arguments, oversized partial output rejection, and no full-download retry after partial failure. Transcription tests cover configuration, model initialization failure, missing/invalid audio, silent/empty results, Tamil/mixed-English text preservation, timestamp mapping and invalid ranges, missing words, chunk seams, interruption, recovery, corrupted checkpoints, source/model/configuration invalidation, duplicate prevention, and schema-contract validation. Routine tests mock ASR and do not download/load models.

The actual-model smoke test used a locally generated three-second silent WAV, not gameplay. The pinned model loaded and decoded it successfully, wrote a valid transcript with zero segments, and completed ASR in about 0.20 seconds after model initialization (about 2.49 seconds end-to-end for this short process). Peak process RSS was 631,940 KiB (about 617 MiB). This is an integration smoke check, not a throughput or recognition benchmark.

## 9. Real-media benchmark

The user authorized `https://youtu.be/m5GBe7_CcQ0`. `yt-dlp` metadata identified **“FINDING BEN 10 IN MINECRAFT | Minecraft tamil | Mr IG”**, duration 835 seconds, source metadata resolution 2560×1440. The existing ingestion adapter requested only `00:00:00–00:10:00` with a maximum height of 720. The result was independently probed as 1280×720, 600.014 seconds, with audio, and 88,637,317 bytes (84.5 MiB). No full-video fallback occurred. ASR ran with `HF_HUB_OFFLINE=1`, reusing the cached pinned model; no model download took place.

Benchmark artifact: `work/jobs/20261211T151933Z-e5b07a5802/benchmark.json`. Transcript: `work/jobs/20261211T151933Z-e5b07a5802/transcripts/chunk-00000.json`.

| Measurement | Result |
|---|---:|
| Metadata lookup | 3.189 s |
| Partial video download | 336.315 s (5m36.3s) |
| Download size | 88,637,317 bytes (84.5 MiB) |
| Audio extraction | 3.428 s; one 600-second chunk |
| Transcription | 1,688.228 s (28m8.2s) |
| Total measured workflow | 2,031.652 s (33m51.7s), including metadata, download, extraction, ASR and checkpoint-resume check |
| ASR real-time factor | 2.814 (about 2.81 seconds processing per audio second) |
| Peak process/child RSS high-water mark | 1,444,610,048 bytes (1.345 GiB); maximum of benchmark process and completed child high-water marks |
| Available system RAM before / after ASR | 3,308,679,168 / 4,647,915,520 bytes (3.08 / 4.33 GiB) |
| Swap used before / after ASR | 2,152,271,872 / 1,600,880,640 bytes (2.00 / 1.49 GiB) |
| Process CPU during ASR | 6,584.88 CPU seconds; 390.05% of one core averaged over elapsed ASR time |
| Sampled whole-system CPU during ASR | 46.52% |
| Benchmark working data written | 107,864,064 bytes (102.8 MiB) |
| Unique recognized segments / words / timed words | 11 / 49 / 49 |
| Timestamp checks | Chronological and within the 600-second source duration: pass |
| Checkpoint resume | 0.035 s; processed 0 chunks, reused 1 valid chunk: pass |

Resource readings are `/proc` snapshots/interval samples; peak RSS is process/child high-water mark. The host had 8 GiB physical RAM. The run began with about 2 GiB swap used; this does not establish that no swapping occurred elsewhere on the host. The benchmark runner also re-opened the existing completed chunk and reused its checkpoint successfully.

Linear ASR-only estimates from measured RTF (not end-to-end estimates):

| Source audio duration | Estimated ASR time |
|---|---:|
| 1 hour | 2h48m49s |
| 5 hours | 14h04m07s |
| 8 hours | 22h30m35s |

These estimates assume constant throughput. They exclude variable download time and do not model longer-run thermal throttling, chunk scaling effects, or host load.

## 10. Transcript excerpts for manual review

The following are verbatim ASR outputs with source-absolute timestamps. They are review candidates, not asserted transcripts of the audio:

| Time | Review purpose | Verbatim model output |
|---|---|---|
| 138.82–142.20 | Tamil speech candidate | `பெண்ணுக்குத்தான் அமீட்டிரிக்சை வந்து எப்படியே இடுக்கவும் என்று தெரியோமும்` |
| 143.78–149.95 | Mixed-language candidate; possible reaction cue | `ஓ o twitchதுத மரல் பிறகு` |
| 517.83–520.51 | Gaming vocabulary candidate (`pickaxe` appears fused into an ASR token) | `குற்றி சந்ந்துக்கொண்டாointpickaxe` |
| 591.36–595.00 | Tamil speech candidate with game terms | `அதற்குப் பிறகு நெதரிட் சுவாடு சீல்ட்டு எதற்கு ஏதாவது சண்டைக்குத்தான் போகிறோமா?` |
| 0.00–138.82 and 168.00–517.83 | Long no-segment spans; inspect for background gameplay noise, omitted speech, and silence | No transcript segment emitted; this does not establish silence |

An FFmpeg `silencedetect` check at −50 dB for runs of at least 3 seconds found no confirmed silent interval in the extracted 10-minute audio. A silent excerpt therefore cannot be selected responsibly from this run. Excitement, background noise and gaming-term correctness require listening against the source. The output appears garbled/fused in several places, indicating weak recognition in those excerpts. Manual reference comparison is pending; no accuracy rate is reported. Raw text and timestamps remain unchanged in JSON. Faster Whisper word probabilities/log-probabilities are model metrics, not accuracy measurements.

## 11. Memory and performance observations

The measured process/child RSS high-water mark was 1.345 GiB. ASR used CPU INT8, four configured CPU threads, one worker, Tamil transcription and word timestamps. Throughput was 2.81× audio duration; the linear eight-hour ASR estimate is about 22.5 hours before download and extraction. This single run does not establish long-duration thermal or memory behavior. Processing is sequential, and configured 30-minute audio chunks bound each ASR call.

## 12. Remaining risks

- This is Minecraft gameplay, not GTA; it was the explicitly user-authorized benchmark URL. Manual comparison of Tamil, code-switching, slang, reactions, noise and omissions is still required.
- Apparent recognition quality is weak in several outputs. Do not use this transcript for captions or downstream decisions until reviewed and improved as needed.
- No confirmed silent passage was detected; no-segment spans have not been manually audited.
- Disjoint chunks may clip speech at boundaries; no overlap extraction was added. This benchmark had one chunk, so real-media cross-chunk behavior was not exercised.
- Real checkpoint reuse passed (one valid chunk skipped). Interruption and corrupted-checkpoint recovery were verified by mocked automated tests, not by killing the real ASR process.
- Thirty-minute chunks still decode a chunk at a time; peak RAM for such a chunk and multi-hour thermal behavior remain unmeasured.
- Faster Whisper 1.2.1 needs the PyAV compatibility pin until a released upstream version supports PyAV 19.
- The new skill requires the documented host-side copy because this session cannot create `.agents/skills/` entries.

## 13. Phase 4 readiness

**Not ready to start Phase 4.** The permitted 10-minute benchmark, timestamp/resource measurements, checkpoint reuse, and 41-test suite are complete. Phase 3 remains **PARTIAL** until the user reviews verbatim excerpts against the original audio and approves the transcription quality and limitations. Phase 4 highlight detection was not started.

## Sources checked

- [Faster Whisper on PyPI](https://pypi.org/project/faster-whisper/) — release, Python requirement and MIT license.
- [Systran multilingual small model card](https://huggingface.co/Systran/faster-whisper-small) — model conversion, language support and MIT license.
- [OpenAI Whisper small model card](https://huggingface.co/openai/whisper-small) — upstream multilingual model and Apache-2.0 license.
- [Faster Whisper upstream PyAV compatibility issue](https://github.com/SYSTRAN/faster-whisper/issues/1589) and [PyAV 18.1.1 on PyPI](https://pypi.org/project/av/18.1.1/).

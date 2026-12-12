# Historical multilingual transcription notes

This document records the reusable multilingual transcription implementation and the earlier Tamil benchmark workflow. Version 1 now defaults to English; Tamil/Tanglish use is deferred. See `english-transcription-skill.md` and the Phase 3 English stabilization report for the active scope.

The `ai_gaming_clipper.transcription` package provides reusable multilingual transcription. `transcribe_job(job_dir)` consumes only completed audio chunks from the existing job manifest. It processes them in ascending index order, loads Faster Whisper once for that call, uses the configured language with CPU INT8 and one worker, and atomically writes one JSON document per audio chunk under `job_dir/transcripts/`.

The active configuration defaults to `Systran/faster-whisper-small`, multilingual model revision `536b0662742c02347bc0e980a01041f333bce120`, language `en`, task `transcribe`, four CPU threads, word timestamps, and VAD with a 500 ms minimum silence interval. Callers can provide `TranscriptionConfig` to use another supported language or VAD configuration. Translation is rejected.

The model cache is `/home/<user>/.cache/ai-gaming-clipper/models` on Linux. It is outside the repository, so Git cannot include its model files. If an operator changes `model_cache` to a project path, `.cache/` and `models/` are already ignored by the project rules.

## Transcript schema and recovery

Each chunk transcript follows [`../schemas/transcript-v1.schema.json`](../schemas/transcript-v1.schema.json). It records job and source identity, model and library versions, full configuration, audio chunk offsets and SHA-256, processing state/language metadata, source-absolute segments, optional word timings, and only the log-probability/no-speech/compression metrics exposed by Faster Whisper. Missing word timings are `null`. The ASR string and returned timestamps remain unchanged; no translation, transliteration, timestamp repair, or generated confidence score is added.

The transcript document is written to a temporary file, flushed, and atomically replaced. The job manifest records the audio checksum and document checksum. Resume requires the same source fingerprint, model and revision, Faster Whisper version, configuration hash, and valid chunk/transcript checksums. Missing, malformed, or modified chunks are transcribed again. A completed silent chunk is a valid empty segment list. Interruptions retain completed chunk files and reprocess only the in-flight chunk.

Audio chunks have disjoint intervals. A word that crosses a cut can therefore be truncated at either edge; the ASR cannot recover acoustic samples that are absent from that chunk. No overlap audio is synthesized. `iter_transcript_segments()` streams raw chunk documents in time order, marks same-text near-seam repeats with a `duplicate_of` reference, and filters marked repeats by default. The raw per-chunk ASR JSON is never edited.

## Ten-minute permitted sample benchmark

After providing a local video the user owns or is permitted to reuse, run from the repository root:

```bash
PYTHONPATH=src "$HOME/.venvs/ai-gaming-clipper/bin/python" -m ai_gaming_clipper.transcription.benchmark /path/to/permitted-10-minute-sample.mp4
```

The command creates/reuses the ingestion job, extracts sequential mono 16 kHz PCM chunks, transcribes them, runs a second checkpoint-only resume pass, and writes `benchmark.json` in the job directory. It records audio duration, wall time, real-time factor, peak process RSS, available RAM and swap before/after, process CPU time/utilization, sampled system CPU utilization, disk-space change, recognized segment count, and whether all chunks were reused. Check reference excerpts manually before reporting Tamil/Tanglish quality or timestamp accuracy. Do not use an arbitrary video URL or download footage for this benchmark.

## Deferred Tamil skill source (future version only)

The Tamil skill is retained for future use and is not active in Version 1. If Tamil support is re-approved later, install its source from the Fedora terminal without changing sandbox permissions:

```bash
mkdir -p .agents/skills/tamil-transcription
cp docs/tamil-transcription-skill.md .agents/skills/tamil-transcription/SKILL.md
```

The source content is kept at `docs/tamil-transcription-skill.md` for that safe copy operation.

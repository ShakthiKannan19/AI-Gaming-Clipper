---
name: english-transcription
description: Use for local English gameplay transcription with Faster Whisper, chunk timestamp alignment, checkpoint recovery and transcript verification.
---

# English Transcription

- Follow `AGENTS.md`, the architecture, technical design and active phase report. Version 1 transcription is English-only; the multilingual model is retained, and Tamil/Tanglish are deferred.
- Use the existing cached Faster Whisper multilingual small model, CPU INT8, four threads and one worker. Default to `language="en"` and `task="transcribe"`; do not translate recognized dialogue.
- Process verified mono 16 kHz PCM chunks sequentially. Preserve ASR text and word timestamps exactly, convert chunk-relative timestamps using recorded offsets, and do not fabricate missing timings.
- Treat zero-duration word timestamps as model output: record/report them without silently stretching, deleting or shifting timestamps. Verify against audio before making editorial corrections in a separate layer.
- Reuse checkpoints only when source identity, audio checksum, model revision, configuration and transcript checksum/schema validate. Write complete chunk checkpoints atomically and reprocess missing/corrupted chunks.
- Keep source media unchanged and generated transcripts in the job output. Avoid loading whole long videos or transcripts into memory.
- Measure fresh inference separately from checkpoint-only resume. Report real-time factor, process RSS, available RAM/swap and CPU utilization where measurable.
- Evaluate English against manually checked reference speech when available. Segment/word counts and model probability metrics are not accuracy scores; do not claim quality without a reference review.

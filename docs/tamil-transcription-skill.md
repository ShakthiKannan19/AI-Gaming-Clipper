---
name: tamil-transcription
description: Use for local Tamil or mixed Tamil-English Faster Whisper transcription, chunk timestamp alignment, checkpoint recovery and recognition-quality review.
---

> Deferred future-version skill source. Version 1 uses the English transcription skill; do not activate this workflow for current product tasks.

# Tamil Transcription

- Read `AGENTS.md`, architecture, technical design and current phase report before changing the transcription pipeline.
- Preserve the original Tamil script, English words, recognized text and ASR timestamps. Transcribe only; never translate or transliterate.
- Use the configured local multilingual Faster Whisper model with CPU INT8, bounded threads and one worker.
- Process verified mono 16 kHz audio chunks sequentially; map chunk-relative times with the recorded source offset.
- Validate source identity, audio checksums, configuration and model revision before reusing per-chunk transcript checkpoints.
- Write versioned JSON checkpoints atomically and reprocess missing or corrupt chunks.
- Keep missing word timestamps explicitly null. Store only confidence metrics actually supplied by Faster Whisper.
- Keep source videos and extracted audio unchanged. Never fetch gameplay without permission.
- Evaluate Tamil and mixed Tamil-English quality against manually reviewed excerpts; do not claim quality from mocked tests.
- Report real-time factor, RSS, available RAM, swap, CPU use where measurable, and checkpoint/resume behavior.

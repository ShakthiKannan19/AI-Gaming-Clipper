---
name: low-memory-processing
description: Use when optimizing transcription, video analysis and rendering for CPU-only systems with limited RAM.
---

# Low Memory Processing

Target hardware:
- Intel Core i5-1235U.
- 8 GB RAM.
- Intel UHD integrated graphics.
- Fedora Linux.

Rules:
- Process one major workload at a time.
- Never load entire long videos into RAM.
- Use streaming and sequential chunks.
- Use Faster Whisper multilingual small with CPU INT8.
- Start with four CPU threads and one worker.
- Use sparse visual frame sampling.
- Avoid large local language models.
- Monitor RAM, swap and disk usage.
- Maintain resumable checkpoints.
- Benchmark short samples before long videos.
- Report measured performance.

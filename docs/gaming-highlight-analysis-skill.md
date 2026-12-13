---
name: gaming-highlight-analysis
description: Use when designing or implementing deterministic local gaming highlight analysis from timestamped English transcripts, audio activity and sparse video samples.
---

# Gaming Highlight Analysis

- Follow `AGENTS.md`, `docs/highlight-detection-design.md`, `docs/highlight-scoring-rules.md`, and the approved active phase report.
- Version 1 is English-only. Preserve raw ASR text and timestamps; do not translate dialogue or generate captions in this workflow.
- Analyze only owned/permitted media. Never download footage or models without explicit approval. Never use paid APIs, API keys, GPU-only code, or a large local language/vision model.
- Reuse validated source manifests, audio chunk metadata/checksums, and versioned transcript JSON. Validate source identity, duration, chunk ranges and hashes before analysis.
- Process sequentially with bounded memory. Stream audio and FFmpeg output, analyze sparse downscaled frames, and avoid retaining full media, full transcripts, or dense frame arrays.
- Use deterministic, versioned features and configuration. Record provenance, normalized signal scores, evidence, missing signals, warnings, and reasons. Scores are rankings, not probabilities or proof of entertainment.
- Treat loudness and motion as contextual signals only. Do not label laughter, screaming, emotion, or gameplay semantics from peaks/movement alone. Do not rely only on keywords.
- Preserve absolute source timestamps. Never fabricate missing words/timings. Reconcile chunk seams and validate candidate bounds before export.
- Candidate windows must be 20–60 seconds, preserve useful dialogue context where possible, remain inside source duration, and be deduplicated/non-overlapping. Never force a clip quota; no qualifying highlight is a valid result.
- Write versioned checkpoints atomically. Validate source, chunk/transcript checksums and configuration before resume; reprocess missing/corrupt/mismatched artifacts without appending duplicates.
- Keep candidate packages compact and local. A future Codex review is optional and interactive; validate candidate IDs and all returned timestamps. Never build an unofficial API wrapper or publish automatically.
- Test with synthetic media and mocked features. Include silence, loud music/gameplay, quiet dialogue, false spikes, missing/corrupt inputs, chunk seams, short/long sources, duplicates, interruption and recovery. Manually review permitted gameplay before claiming quality.
- Monitor RSS, available RAM, swap, disk, CPU, and stage timings on target hardware. Do not claim long-video throughput before measuring it.

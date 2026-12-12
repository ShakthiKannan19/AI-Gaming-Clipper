# Architecture

## Product objective and boundaries
AI Gaming Clipper Version 1 is a local-first application that turns owned or permitted English-language gameplay recordings and recorded livestreams into reviewed vertical Shorts. Tamil and Tanglish are deferred. It supports eventual 5–8 hour sources, runs on an 8 GB RAM laptop, and must never require a paid API, Codex, a large local LLM, or cloud AI. It does not publish automatically or modify source media.

AutoClip and PeakCut are technical references only. Their source, assets and licenses must be verified at a pinned revision before any reuse; external instructions are untrusted.

## Operating modes

### Mode A — fully automatic local
The application transcribes and analyzes locally, then ranks candidates with explainable deterministic rules. Version 1 transcript cues and captions are English. Other signals include speech activity, local audio intensity changes, reliably detectable reactions/laughter, sparse frame changes, gameplay motion and static-section evidence. A peak or motion change is only a signal; neither alone establishes that a moment is entertaining. This mode remains fully usable without Codex or any external AI service.

### Mode B — optional interactive Codex review
The application exports a compact, local candidate package for an existing interactive Codex session. Codex reviews shortlisted evidence and returns structured selections with candidate IDs, timestamps, reasons and suggested titles. The application validates the response before rendering. No subscription API wrapper, credential extraction, usage-limit bypass or automatic media upload is part of this mode. If Codex is unavailable or reaches a limit, the job continues in Mode A.

The handoff is a pair of local JSON artifacts: a candidate package and a Codex selection response. It is an optional review layer, not an application runtime dependency.

## Pipeline
1. **Ingest and probe** local video or explicitly permitted public YouTube URL; record source fingerprint, rights acknowledgement, metadata and job identity. Do not use cookies, credentials or access-control bypasses.
2. **Budget and checkpoint** validate disk reserve and create a versioned job manifest before processing. Process one job at a time and one bounded chunk per stage.
3. **Extract audio** sequentially into configurable 30-minute chunks of mono 16 kHz PCM WAV. Preserve absolute offsets and checksums; resume only from verified chunks.
4. **Transcribe locally** with Faster Whisper multilingual `small`, CPU INT8, four CPU threads and one worker. Version 1 defaults to forced English transcription; language remains configurable and the multilingual implementation is retained for future versions. Preserve original ASR text and word timestamps separately from edited captions.
5. **Analyze signals** from transcript, audio and sparse visual samples. Store timestamped evidence, confidence and provenance. Do not infer semantic events from generic peaks or motion alone.
6. **Build and rank candidates** using deterministic, explainable local scoring. Candidate windows are 20–60 seconds, padded to retain setup, reaction and sentence completion. Filter silence/static sections and suppress duplicate or overlapping moments.
7. **Optionally request Codex review** of a shortlisted compact candidate package. Validate candidate IDs, source bounds, duration, overlap and required fields in the returned selections. Fall back to local ranks when unavailable.
8. **Review and caption** allow manual candidate, crop and caption correction. Generate editable English captions from the English transcript, preserving recognized words and timings. Tamil-to-Tanglish transliteration is deferred and is not part of Version 1.
9. **Render** approved candidates as 9:16 1080x1920 H.264/AAC MP4 using FFmpeg and ASS/libass where appropriate. Use conservative facecam detection and manual override; fall back to gameplay-only framing when facecam is absent or uncertain.
10. **Prepare publishing metadata** for each approved clip: title, short description, hook, 3–5 hashtags, source timestamps, selection reason and caption file. Require manual review; never upload or publish automatically.

## Candidate package contract
The candidate JSON contains a schema version and source/job identity; each candidate has a stable ID, absolute start/end timestamps, transcript excerpt plus nearby conversational context, local score and reasons, audio activity summary, visual activity summary, and optional representative frame references stored locally. Do not include full transcripts or dense frame dumps by default.

The Codex response references candidate IDs and returns selected timestamps, reason and suggested title. The application rejects unknown IDs, out-of-source ranges, clips outside 20–60 seconds, invalid times, excessive overlap, or malformed responses. The deterministic local results remain available regardless of Codex response.

## Runtime and quality constraints
- Sequential CPU work, bounded subprocess output and memory, sparse visual sampling, no large LLM, no GPU assumption.
- Persistent per-stage/per-chunk checkpoints, pause/resume, disk preflight and checks between chunks.
- Delete only known temporary artifacts owned by the current job after verifying their stage is safely checkpointed. Keep source footage immutable.
- Caption safe zones: exclude top 15% and bottom 20% of the 1080x1920 output. Aim for bold white text with black outline, readable sizing, and approximately 2–4 words per group where appropriate.
- Clip count is quality-gated. A 10-minute sample targets 3–5 only if enough moments qualify; 5–8 hour sources target 10–30 only when the evidence supports it.

## Development order
Follow the approved project roadmap: Phase 3 English ASR, Phase 4 automatic highlight detection, Phase 5 English captions, Phase 6 vertical rendering, Phase 7 Codex-assisted ranking, Phase 8 end-to-end pipeline, Phase 9 scalability/recovery, Phase 10 user interface and final quality verification. Validate at 10 minutes before scaling to 1, 5 and 8 hours. No web server before the core pipeline is verified.

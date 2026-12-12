# Technical design

## Goal
Convert owned or permitted English-language gameplay recordings or recorded livestreams into engaging, reviewed, captioned 20–60 second vertical Shorts. Version 1 supports English; Tamil and Tanglish are deferred. Support 5–8 hour media through sequential bounded processing and recovery. No paid APIs, cloud AI requirement, large local language model, automatic publishing, or source modification.

## Data flow

### Ingestion and job setup
Accept local paths or permitted public YouTube URLs. For URL ingestion, require rights acknowledgement and use yt-dlp without cookies, credentials or access-control bypass. Probe video/audio streams, duration, dimensions, frame rate and size. Estimate disk needs, enforce a reserve, and write a versioned manifest with source fingerprint and tool/config provenance. Originals are read-only inputs.

### Audio and transcription
Extract mono 16 kHz PCM WAV in configurable sequential chunks, default 30 minutes. Save absolute start/end offsets, checksums and completion state. Use the existing Faster Whisper multilingual `small`, CPU `int8`, four CPU threads and one worker. Set task to transcription and default language to English; keep language configurable for future versions. Enable word timestamps where supported. Preserve raw English transcript and timings in a separate artifact; resume only after validating chunk identity and checksum. Model quality and runtime must be benchmarked before any model-size change.

### Local signal extraction and Mode A ranking
Generate timestamped evidence for English transcript cues, speech activity, audio loudness/intensity change and reaction/laughter signals only where reliably detectable, plus sparse visual scene changes, motion novelty and static periods. Keep confidence and evidence origin. Score candidates deterministically with documented weights and tie-break rules. Peaks and motion are weak/contextual signals, not proof of humour or excitement. Generate bounded 20–60 second windows around evidence, retain setup/payoff and sentence boundaries where possible, filter prolonged silence/static periods, then suppress near duplicates and overlaps.

### Mode B candidate review
Export JSON with job/source identity and shortlisted candidate records: stable candidate ID, absolute timestamps, transcript excerpt, nearby conversation, local rank/reasons, audio/visual activity summaries and optional local representative-frame paths. Do not dump full transcripts or thousands of frames. An interactive Codex session may inspect the package and return JSON selections referencing IDs, updated timestamps, reasons and suggested titles. The local application validates schema, candidate identity, source bounds, 20–60 second duration and overlap before accepting. Codex is optional and cannot be called as an unofficial programmatic API; Mode A remains available if Codex cannot be used.

### English caption workflow
Store the original English ASR transcript and word timestamps unchanged. Produce editable English captions from recognized speech, with manual correction for punctuation, casing and gaming names. Do not invent, translate or rewrite dialogue. Group roughly 2–4 words where timing and readability allow; bold white text with black outline; keep text inside safe area excluding top 15% and bottom 20%. Render via FFmpeg/ASS/libass. Tamil-to-Tanglish transliteration is deferred beyond Version 1.

### Review and render
Before final render, allow candidate accept/reject, timestamp, crop and caption edits. Use 9:16 1080x1920 H.264 video and AAC audio. Detect facecam conservatively; allow manual correction. Put facecam above gameplay when appropriate; use gameplay-only layout when absent and safe fallback framing when uncertain. Avoid obscuring HUD/action and avoid cutting spoken sentences unnecessarily. Produce MP4, caption file, original source timestamps, selection reason, hook, suggested title, description and 3–5 hashtags. Require manual approval before any future publish action; publishing is out of scope.

## Reliability and resource limits
Process one video job, one chunk and one CPU-heavy stage at a time. Never load full long media into memory. Monitor RSS and disk between chunks, fail safely when configured guardrails are crossed, persist stage/chunk checkpoints atomically, and resume only from verified outputs. Pause at safe chunk boundaries. Cleanup is limited to known current-job temporary files after validating checkpoints; retain user outputs and all originals. Record wall time, peak RSS, disk high-water mark and throughput.

## Acceptance
At 10 minutes, aim for 3–5 quality clips if they meet a documented threshold. For 5–8 hours, target 10–30 only if sufficient candidates pass; never fill a quota with weak clips. At 10 minutes, 1 hour, 5 hours and 8 hours verify bounded sequential processing, output decodability, source immutability, checkpoint recovery, candidate quality and correct caption bounds. Eight-hour runtime expectation must be based on measured hardware, not assumed.

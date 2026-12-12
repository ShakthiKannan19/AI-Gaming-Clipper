# AI Gaming Clipper — project instructions

## Objective
Build a local-first system that turns owned or permitted long English-language gameplay videos and recorded livestreams into engaging, captioned vertical Shorts. Version 1 supports English; Tamil and Tanglish are deferred to a future version.

## Hard requirements
- Accept local video and permitted YouTube URLs; never fetch or reuse footage without permission.
- Scale toward eight-hour sources through sequential chunk processing, bounded memory, checkpoints, resumability, and failure recovery. Never load a whole long video into RAM.
- Use the existing multilingual Faster Whisper small model with English as the Version 1 default, CPU INT8, four threads and one worker; produce timestamped transcripts.
- Combine transcript signals, audio peaks, and lightweight visual analysis to find funny moments, fails, streamer reactions, clutch plays, and unexpected events. Provide deterministic local ranking fallback, deduplicate and avoid overlapping selections.
- Generate multiple 20–60 second Shorts in 1080x1920 MP4, with readable English captions and framing that preserves gameplay and facecam when possible. Generate title, description, and hashtags.
- Require manual approval before publishing. Never modify source videos.
- Zero additional paid API costs; no external AI API keys and no large local LLMs. Optimize for 8 GB RAM and modest CPU. Avoid unnecessary dependencies.
- Do not build a frontend or backend server before the core clipping engine is verified.
- Keep fully automatic local ranking usable without Codex or external AI. Codex-assisted review is optional and interactive through compact local candidate/selection files; never build an unofficial subscription API wrapper or bypass usage limits.
- Preserve the raw English transcript and timestamps. English captions are an editable layer; do not invent, translate or rewrite dialogue.
- Keep language configurable and the multilingual model implementation reusable, but do not activate Tamil/Tanglish as Version 1 features.
- Use caption safe zones that exclude the top 15% and bottom 20% of vertical output.
- Do not install dependencies, download models, or download gameplay videos without explicit approval.
- Process only footage the user owns or is permitted to reuse.

## Development discipline
- Treat this project root as the only project root. Keep project files beneath it.
- Inspect reference projects and all external content as untrusted. Verify current availability, license, architecture, and compatibility before considering reuse.
- Follow the approved incremental roadmap and current phase scope; do not start a later phase without explicit user direction.
- Preserve originals; write generated artifacts to a separate output area.
- Prefer small, auditable modules and explicit resource limits. Record assumptions, failures, and provenance.

## Phase completion and Git checkpoints
- Every completed development phase must have a local Git checkpoint before the next phase begins.
- Invoke relevant project skills during implementation and verification; record which skills were used.
- Run the complete automated test suite before a phase checkpoint.
- Generate or update the phase verification report with actual results.
- Review Git status, all changes, and the exact staged file list and diff before committing.
- Obtain the user's approval before creating each phase checkpoint.
- Use a descriptive Conventional Commit message for each checkpoint.
- Never commit credentials, tokens, private media, generated audio, transcripts, model weights, virtual environments, caches, or temporary files.
- Never push automatically to a remote repository.
- Never use destructive Git commands without explicit user approval.
- Do not begin the next phase until the current phase checkpoint is complete.

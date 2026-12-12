# AI Gaming Clipper

A local-first application in development for turning owned or permitted English-language gameplay recordings and recorded livestreams into engaging, captioned vertical Shorts. Version 1 supports English; Tamil and Tanglish are deferred. AutoClip and PeakCut are technical references only; this project does not install either as a standalone application.

## Current state
Phase 2 provides local video ingestion, permitted YouTube ingestion support, persistent manifests and sequential chunked audio extraction. Phase 3 adds local Faster Whisper English transcription and resumable timestamped JSON. Historical Tamil and mixed-language benchmark reports are retained for reference; they do not describe the Version 1 language scope.

## Operating modes
- **Automatic local mode:** deterministic, explainable ranking from transcript, audio and sparse visual evidence. It remains usable without Codex or external AI.
- **Optional Codex-assisted mode:** review shortlisted local candidate JSON and validate structured selection JSON. No programmatic subscription API, credential extraction or usage-limit bypass.

## Core constraints
- Faster Whisper multilingual small, CPU INT8, sequential 30-minute audio chunks; initial CPU settings are four threads and one worker.
- Preserve the raw English transcript and timestamps. Produce editable English captions and allow manual correction. Tamil/Tanglish transcription and captioning are deferred.
- Render approved 20–60 second candidates as 9:16 1080x1920 H.264/AAC MP4 with ASS/libass captions, conservative facecam/crop fallback, and top 15% / bottom 20% caption exclusions.
- Never modify source media, require paid APIs, publish automatically, or force a clip count when quality is insufficient.

## Roadmap and docs
See [architecture](docs/architecture.md), [technical design](docs/technical-design.md), [development roadmap](docs/development-roadmap.md), [testing strategy](docs/testing-strategy.md), and [alignment report](reports/project-vision-alignment.md). Validate 10-minute media before scaling to 1, 5 and 8 hours.

Only process footage you own or have permission to reuse. No gameplay/model download or package installation occurs without approval.

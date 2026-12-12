# Project vision alignment

## Approved Version 1 scope update — 2026-12-12

The earlier planning below records the original Tamil-first vision and remains as historical alignment evidence. The active Version 1 scope is now English gameplay transcription and English captions. Tamil and Tanglish are deferred. The multilingual Faster Whisper implementation and existing Tamil benchmark reports are retained for future reference; English is the default runtime language.

Date: 2026-12-11

## Summary
The clarified vision is aligned with the local-first architecture and current Phase 2 ingestion/audio foundation. Documentation now defines two operating modes: explainable deterministic local ranking as the always-available baseline, and optional interactive Codex review through local JSON candidate/selection artifacts. Codex is not an API dependency and is never assumed unlimited.

## Requirements already covered
- Permitted local/YouTube ingestion, source preservation, sequential chunking, manifests, resumability, disk/RAM constraints.
- Faster Whisper multilingual small/CPU INT8, transcript/audio/sparse-visual ranking, overlap prevention, facecam fallback, vertical rendering, manual review and no automatic publishing.
- Ten-minute validation followed by one-, five- and eight-hour scalability targets.

## Gaps corrected in planning docs
- Added concrete candidate handoff contents and validation of returned IDs, timestamps, duration and overlap.
- Fixed initial ASR settings at four CPU threads, one worker, Tamil transcription (not translation), word timestamps where supported and raw transcript preservation.
- Defined an editable local Tanglish transliteration layer, preserving spoken English and using a customizable gaming dictionary; method remains subject to human quality benchmarks.
- Set caption styling/grouping and safe zones to exclude top 15% and bottom 20%.
- Aligned quality-gated clip-count targets, per-clip metadata and the requested Phase 3–10 roadmap.
- Updated README and AGENTS.md to reflect implemented Phase 2 work and current operating rules.

## Architecture fit and risks
Mode A and Mode B share one candidate pipeline. Codex only reviews a compact shortlist and supplies structured selections; the application validates them, and Mode A remains independent. Local JSON handoff avoids API integration and excessive context, while allowing representative-frame references without bulk frame transfer.

Main technical risks remain Tamil ASR quality, consistent natural Tanglish spelling, punctuation/word timing, distinguishing entertaining moments from generic audio/motion changes, preserving GTA gameplay action and facecam in a vertical crop, and 5–8-hour CPU/RAM/disk throughput. Eight-hour performance, ASR and transliteration quality have not been benchmarked. Codex availability/usage limits can affect Mode B only.

## Existing implementation
No source-code changes are needed for this clarification. Existing local ingestion, URL adapter, manifests and audio chunking remain compatible. Candidate analysis, ASR, transliteration, selection handoff, rendering and metadata generation are still future work. Existing tests were left unchanged and not rerun for this documentation-only alignment.

## Skills and sandbox status
Four foundation skills remain pending from the Phase 2 report. This alignment did not attempt to write under `.agents/skills/`; earlier session evidence records that path as read-only to Codex. If still blocked, create the skill files through a normal Fedora host terminal/editor under the four repo-local paths, without changing permissions or sandbox configuration. Verify native discovery in a fresh Codex session before claiming the skills are available or invoked. Custom-agent configuration remains deferred; no plugin, MCP server or third-party skill is required.

## Next development step
Complete and verify the four foundation skills if the host-side files are not already present, then begin Phase 3 only after explicit approval for Faster Whisper dependency installation and model download. Phase 3 should start with the ten-minute Tamil benchmark and preserve the Phase 2 ingestion/audio code.

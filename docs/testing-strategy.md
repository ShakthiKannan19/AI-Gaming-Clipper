# Testing strategy

## Principles
Use synthetic fixtures or user-owned/permitted footage only. Never download gameplay or models in tests. Keep tests dependency-light, isolate temporary files, mock network-bound yt-dlp behavior, and never alter source footage. Report actual tool versions, elapsed time, peak RSS, disk use and all skipped/unavailable checks.

## Test layers
- **Unit:** timestamps, chunk boundaries and global offsets, deterministic scoring, overlap/duplicate suppression, manifests/checksums, disk checks, URL/path validation and source identity.
- **Media fixtures:** synthetic video/audio with silence, intensity changes, static scenes, scene changes, missing audio, facecam-like regions, rotation, corrupt/truncated input and paths with spaces.
- **ASR/captions:** Version 1 uses human-verified English speech. Measure WER/CER and timestamp error when references exist; test English word/timestamp preservation and zero-duration word timestamp handling. Keep raw transcript and timestamps unchanged through caption edits. Tamil/mixed-language and Tanglish evaluation is deferred.
- **Codex handoff:** compact package generation; valid selection import; malformed JSON, unknown IDs, out-of-source times, invalid durations and overlapping selections are rejected. Verify Mode A continues without Codex.
- **Rendering/captions:** check H.264/AAC MP4 metadata and decode; caption synchronization/readability; bold white with black outline; 2–4-word grouping where appropriate; no caption pixels/boxes inside top 15% or bottom 20%; crop/facecam fallback and manual overrides.
- **Reliability:** forced stop and resume, checksum mismatch, missing intermediates, disk preflight, low-memory stop, source hash immutability, duplicate job concurrency and safe cleanup.

## Duration acceptance
Every duration: sequential bounded processing; complete and monotonic timestamps; no invalid overlap/duplicates; playable 1080x1920 output for accepted candidates; correct caption safe zones; source unchanged; checkpoints and metrics recorded; human review before publishing. Clip counts are targets subject to a quality threshold, never quotas.

| Source | Acceptance |
|---|---|
| 10 minutes | End-to-end first milestone on permitted English gameplay. Target 3–5 qualified Shorts, or fewer with low candidate reasons. Human review confirms context, English captions, crop and audio. Demonstrate resume and report resource use. |
| 1 hour | Process full source with chunk-seam integrity; force restart after completed chunks and verify reuse; report RSS, disk and throughput. |
| 5 hours | Process sequentially with interruption and disk-pressure tests; report quality review and measured throughput; target 10–30 clips only when enough qualify. |
| 8 hours | Complete all chunks and recover from interruption without full-video RAM loading; verify source unchanged, disk guardrails, outputs and cleanup. Runtime target is set only from observed measurements. |

## Quality evaluation
Review high-ranked and sampled rejected candidates for humour/context, conversational completeness, reaction/event evidence, crop quality, transcript/caption accuracy and duplicate status. Track precision-at-k and misses. Basic signal metrics are ranking clues, not proof of entertaining content.

For real gameplay highlight evaluation, author versioned manual event annotations independently while blind to detector candidates; complete that reference before generating or reviewing detector outputs. Keep calibration and held-out source identities separate. Use the Phase 4.6.1 utility for deterministic one-to-one temporal matching, report the overlap threshold, and keep subjective ratings outside automated metrics. A reviewed source with no meaningful highlights is a valid reference case. Do not claim accuracy until permitted sources have been reviewed and the reference set and matching protocol are reported.

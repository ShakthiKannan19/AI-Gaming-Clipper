# Skills, agents, plugins and MCP plan

## Codex skill conventions
Use repo-local `.agents/skills/<skill-name>/SKILL.md` folders with YAML frontmatter `name` and `description`, concise reusable workflow instructions, and optional supporting references/scripts. Verify native Codex discovery in a fresh session before claiming a skill is available or invoked. Do not use OpenCode configuration formats or unsupported custom-agent configuration. Custom agents remain deferred.

## Foundation skills
- `video-ingestion`: local/permitted URL validation, metadata, disk checks, job manifests and rights/safety rules.
- `ffmpeg-processing`: safe FFmpeg/FFprobe subprocess construction, sequential extraction, output validation and error handling.
- `low-memory-processing`: chunk scheduling, bounded output/RAM, checkpoints, disk reserve and cleanup.
- `project-testing`: standard-library testing, synthetic fixtures, mocked network behavior and evidence-based reports.

The four foundation skills are present and natively discovered in the current Codex catalog. If `.agents/skills/` is not writable in a session, preserve sandbox protections, prepare the skill source under `docs/`, and provide safe host-terminal installation instructions.

## Version 1 transcription skill
- `english-transcription` — local Faster Whisper English configuration, sequential chunk timestamp alignment, zero-duration word timestamp handling, checkpoint recovery, and English transcript review. The Codex-format source is `docs/english-transcription-skill.md`; native discovery must not be claimed until installed and listed by Codex.

## Planned Version 1 feature skills
Add after each associated feature is approved, implemented and tested:
- `english-caption-generation` — editable English captions, timing, punctuation/casing/name correction and transcript fidelity.
- `gaming-highlight-analysis` — evidence-based gaming candidate scoring, explainability and duplicate review.
- `vertical-video-rendering` — 9:16 layout, facecam fallback, ASS captions, safe zones and output verification.
- `clip-quality-verification` — inspect candidate context, clip boundaries, transcript/captions, crop, audio and metadata.

## Deferred future-version skills
Tamil and Tanglish support is deferred. Keep the existing `tamil-transcription` and Tanglish design notes as reusable future-version material; do not activate them for Version 1.

After the whole pipeline works, create `gaming-clipper` as an orchestration skill that invokes the existing application and coordinates its stages. It must not recreate clipping logic in prompt text or make Codex mandatory. The desired invocation is “Use my gaming-clipper skill on this video and generate the best English gaming Shorts.”

## Plugins, MCP and agents
No third-party skill, plugin, MCP server, paid API or custom agent is required for the core local application. Codex-assisted selection is interactive and uses a local candidate/selection file handoff, not an unofficial subscription API. Reconsider integrations only when a measurable bottleneck exists and privacy, cost, permissions and maintenance benefits are clear.

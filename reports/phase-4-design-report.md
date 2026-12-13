# Phase 4.1 — Gaming highlight detection technical design report

**Status: APPROVED DESIGN — Transcript, audio, visual (Phases 4.2–4.4), and combined scoring (Phase 4.5) are user-approved component completions.** The technical design, scoring rules, candidate schema and project skill were prepared and approved. General highlight accuracy remains unverified and will be measured with the Phase 4.6 evaluation framework. Component results are recorded in their phase reports.

## Checkpoint prerequisite

Before design work, read-only Git checks verified the final checkpoint documentation commit `d98d2c9c3c1be09003bb2d8dad0029eda495ef72` (`docs: finalize initial Git checkpoint report`) on `main`; `git status --short --branch` showed a clean worktree. The initial implementation checkpoint is its parent commit `0e311abebfe0d876fb63eef075df76610d0c9b4f`.

## Instructions, existing interfaces, and skills

Read `AGENTS.md`, architecture, technical design, development roadmap, testing strategy, skills plan, transcript schema, and the existing audio extraction, ingestion/job, and Faster Whisper transcription modules. Existing audio extraction creates sequential 30-minute mono 16 kHz PCM16 chunks with offsets and SHA-256; transcription records source/config identity and atomic per-chunk JSON with segment/word timestamps and available ASR metrics. The design consumes and validates these contracts without changing them.

Skills available and applied during this design:

- `low-memory-processing`: sequential stages, sparse frames, bounded resources and measured performance.
- `ffmpeg-processing`: safe bounded subprocess use, source immutability, timestamp offsets, output verification.
- `video-ingestion`: source identity, permissions, metadata and provenance.
- `english-transcription`: preserve raw English ASR text/times and honor chunk/checkpoint metadata.
- `project-testing`: synthetic/mock tests, edge/failure/recovery coverage, and no fabricated performance or quality claims.

The `gaming-highlight-analysis` skill source is `docs/gaming-highlight-analysis-skill.md`; it passed YAML parsing and the Codex `skill-creator` quick validator. It is now installed at `.agents/skills/gaming-highlight-analysis/SKILL.md` and natively discovered. For Phase 4.2 its instructions were invoked and followed.

## Proposed architecture and algorithms

The design has sequential preflight, transcript evidence, streaming audio analysis, sparse visual analysis, evidence fusion/windowing, deterministic dedup/ranking, and atomic export stages. It validates source fingerprints, chunk checksums, transcript schemas and the detector configuration hash before reuse. Corrupt or mismatched chunks are recomputed; events near a seam remain provisional until adjacent evidence has been examined.

Transcript rules combine editable English cue families (excitement, surprise, frustration, celebration, funny-dialogue candidates and gaming terms) with conversational structure, repetition/self-correction and setup/reaction context. No keyword alone establishes a highlight. Existing ASR metrics may trigger quality warnings but are not treated as accuracy or entertainment confidence. Audio uses 100 ms RMS, peaks, robust local level deltas and persistence, normalized for recording level. Loudness does not identify laughter or emotion. Visual analysis samples 160×90 grayscale frames every two seconds and measures coarse differences, sustained motion and scene-change candidates; no heavyweight vision models or per-frame semantic analysis are proposed.

Windows use transcript boundaries and setup/reaction context, remain 20–60 seconds, clamp to source duration, and are merged/deduplicated using versioned time/evidence rules. Overlapping windows are resolved deterministically with score and tie-break ordering. Output count is quality-gated; zero candidates is valid. IDs derive from source/config/evidence so restart order does not change results.

## Weight evaluation

The requested transcript/audio/visual/context weights (40/30/20/10) are retained as the experimental baseline. No manually annotated highlight set exists to justify changing the production weights. Visual movement and scene changes are ambiguous in gameplay, so the design calls for comparing a lower-visual alternative (40/35/15/10) using manually reviewed permitted gameplay before any default change. Missing signals are represented as `null`, listed separately, and omitted from the weighted denominator; an available signal with no event remains a real zero. Combined scores are normalized 0–100 ranking values, not calibrated virality probabilities.

## Candidate contract

`schemas/highlight-candidates-v1.schema.json` specifies the versioned package and JSON field contract: candidate/source IDs, absolute bounds/duration, category, transcript context, nullable signal scores, combined score, structured reasons/evidence, available/missing signals, and quality warnings. JSON parsing, required fields, duration limits, and local `$ref` targets were checked. Full Draft 2020-12 meta-validation was unavailable because no JSON Schema validator is installed; no dependency was installed. Runtime cross-field invariants still require code validation. The package is compact and source-bound for future Phase 7 handoff, contains no full transcript or private path, and requires Phase 7 to validate IDs, identity, bounds, duration, and overlap.

## Dependencies and resource considerations

No new Python dependencies are proposed. Use Python standard library streaming/statistics/checksum/JSON facilities and existing FFmpeg/FFprobe; retain existing PyAV only if profiling later proves beneficial. Avoid OpenCV, librosa, PySceneDetect, GPU libraries, and vision models. Analyze one 30-minute audio/transcript chunk at a time and one FFmpeg workload at a time. At 0.5 fps, an eight-hour input yields about 14,400 downscaled sample frames; retain only the current frame and its predecessor. Sparse analysis bounds memory, but FFmpeg may still decode intervening compressed frames and long-video CPU time has not been measured.

## Testing and validation plan

Phase 4.2 should use mocked features and synthetic media for silent gameplay, continuous loud gameplay/music, quiet but interesting speech, isolated audio spikes, missing transcripts, corrupt checkpoints, duplicates/overlap, source/chunk seams, short sources, long sequential jobs, interruption/resume, and no meaningful highlights. Add manual review on owned/permitted gameplay with annotated true positives, false positives, and misses. Report precision-at-k and resource measurements; do not infer quality from candidate count or synthetic fixtures alone.

## Proposed skill installation

The supported skill format was verified from the project skill examples: YAML frontmatter with `name` and `description`, followed by Markdown instructions. Install later from a Fedora host terminal without changing sandbox permissions. These commands refuse to overwrite an existing skill file:

```bash
cd "/run/media/shakthi/MY LIFE/Project/AI Gaming Clipper"
test ! -e .agents/skills/gaming-highlight-analysis/SKILL.md || { echo "Skill already exists; inspect it before installing."; exit 1; }
mkdir -p .agents/skills/gaming-highlight-analysis
cp docs/gaming-highlight-analysis-skill.md .agents/skills/gaming-highlight-analysis/SKILL.md
```

After a Codex catalog refresh, confirm native discovery separately from checking the file contents.

## Files prepared

- `docs/highlight-detection-design.md`
- `docs/highlight-scoring-rules.md`
- `schemas/highlight-candidates-v1.schema.json` (draft design schema; no production integration)
- `docs/gaming-highlight-analysis-skill.md` (proposed skill source)
- `reports/phase-4-design-report.md`

At design time, no production detection code or behavior was changed and no tests were run. The design is approved. Transcript and audio implementations are documented in their phase reports; visual implementation is recorded separately in `reports/phase-4-visual-analysis-report.md`.

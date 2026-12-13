# Phase 4.5 — Combined highlight scoring and clip selection

**Status: PASS for component-level completion (user-approved).** The user approved Phase 4.5. General highlight accuracy, production scoring weights and long-video performance remain unverified and are reserved for Phase 4.6 evaluation. No production weight profile is selected from the two-minute sample.

## Skills and scope

Invoked and applied the installed `gaming-highlight-analysis`, `english-transcription`, `ffmpeg-processing`, `low-memory-processing`, and `project-testing` skills. Read `AGENTS.md`, the approved highlight design, scoring rules, candidate schema, detector implementations, checkpoint design and Phase 4 reports before implementation.

Implemented cross-modal scoring and source-bounded candidate selection only. Transcript, audio and visual detector outputs, source media, transcription and ingestion behavior were not modified. The real-data smoke test reused the existing Outlast detector checkpoints; no video or model was downloaded and no transcription/audio/video analysis was rerun.

## Implementation and output contract

The combined engine validates each detector package header, job/source identity, duration, component schema and algorithm/configuration version. It validates all expected chunk IDs and each checkpoint's checksum, state hash and source/config metadata. Transcript source-document hashes are checked. Invalid or absent components are explicitly unavailable (`null`) and listed in `missing_signals`; a valid component with zero events remains available and scores `0` for a candidate. Corrupt or incompatible components are reported as unavailable with a warning rather than supplying invented values.

Events are ingested sequentially into a temporary on-disk SQLite index, not retained as one large in-memory list. Event-row, checkpoint-byte, candidate-checkpoint, proposal and rejection limits bound the workload. Candidate proposals are checkpointed atomically per source-time processing window. Checkpoints include source identity/duration, algorithm and schema versions, config hash, and detector input fingerprints. A changed configuration or detector checkpoint invalidates combined checkpoints. Outputs are written atomically; a valid resume skips completed candidate windows.

Correlation uses configurable interval-pair windows (transcript/audio 5 s; transcript/visual 8 s; audio/visual 3 s). Overlapping events may correlate. For disjoint events, proximity alone is insufficient: delayed text/audio matches require moderate/strong text or a qualifying short audio transient for weak text; text/visual requires moderate/strong text and a compatible non-flash visual activity category; nonverbal audio/visual matching requires compatible activity categories and both scores at least 65. At most one best event per other modality is selected per anchor. Same-modality scores are never summed, and duplicate supporting-event sets are removed. Algorithm version `0.1.2` records this correlation refinement and invalidates older combined checkpoints.

The experimental baseline is 40/30/20/10 (transcript/audio/visual/context). The lower-visual comparison is 40/35/15/10. Both are configurable and weights must be finite, nonnegative and sum to 1. A missing signal is omitted and weights renormalized; an available signal with no event remains zero. Single-modality candidates are capped at 45, weak single-modality candidates at 28, and weak evidence cannot pass selection. Context remains included. Neither profile is a validated production default; combined scores are deterministic ranking values, not virality probabilities.

Clip windows include configurable lead-in/follow-through, preserve nearby complete transcript segments when they fit, clamp to source bounds and satisfy 20–60 seconds. A source shorter than 20 seconds produces no candidate. Candidate selection sorts by score, start time and ID, then suppresses any overlapping candidate. Rejected explanations are retained under a configurable cap. Candidate JSON Schema 1.0 now requires stable ID, source identity, clip bounds/duration, primary event time, category, support event IDs, transcript context, per-signal scores, combined score, evidence strength, reasons, available/missing signals, warnings, evidence and ranking position. Runtime checks cover source bounds, duration arithmetic, enums, uniqueness, score ranges and bounded fields. Transcript text is treated as data and is copied only from the original ASR context.

The lower-visual candidate example produced in the real smoke run is available in the ignored job output at `work/jobs_english_stabilization/20261212T053920Z-e69abe6cf7/highlights/combined-analysis/highlight-candidates-v1.json`; it is summarized below. No private absolute paths or full transcript are written into the candidate package.

## Files changed

- `src/ai_gaming_clipper/highlights/combined.py` — checkpoint validation, event correlation, scoring, candidate windows/ranking and recovery.
- `src/ai_gaming_clipper/highlights/__init__.py` — public combined-analysis API.
- `schemas/highlight-candidates-v1.schema.json` — complete candidate contract fields and bounds.
- `tests/test_combined_highlights.py` — 26 combined scoring, checkpoint, resource and schema-contract tests.
- `docs/highlight-scoring-rules.md` — missing-signal behavior, experimental profiles, correlation safeguards and candidate contract.
- `docs/development-roadmap.md` — Phase 4.4 approval and Phase 4.5 implementation status.
- `docs/highlight-detection-design.md` — component approval and Phase 4.5 status.
- `reports/phase-4-design-report.md` — current phase status.
- `reports/phase-4-visual-analysis-report.md` — records Phase 4.4 approval and points to the current Phase 4.5 report.
- `reports/phase-4-combined-scoring-report.md` — this report.

No dependencies were installed, no source media or detector checkpoints were changed, and no Git commit was created.

## Automated verification

The full suite ran with:

```bash
PYTHONPATH=src "$HOME/.venvs/ai-gaming-clipper/bin/python" -m unittest discover -s tests -q
```

**155 tests passed, 0 failed** (129 existing tests plus 26 combined-scoring tests). Focused combined tests cover both weight configurations, strong multimodal evidence, weak single-signal gating, nonverbal audio/visual support, quiet transcript candidates, unavailable versus zero signals, flashes, unrelated nearby events, delayed commentary, duplicate evidence, clip overlap, dialogue/context preservation, source boundaries, short sources, chunk seams, corrupted and invalidated checkpoints, deterministic ranking, a long synthetic event stream, no-highlight output and path containment.

The candidate schema parses as JSON and the package output is checked against required fields and runtime invariants. A Draft 2020-12 meta-validator is not installed; no dependency was added.

## Existing Outlast smoke test

Job `20261212T053920Z-e69abe6cf7` has a 120.014-second source and valid transcript, audio and visual detector checkpoints. Counts were 3 transcript, 8 audio and 8 visual events. The combined analyzer was run fresh for each weight profile with a bounded diagnostic rejection retention setting (1,999 instead of 2,000; this does not affect scoring). A separate invocation for each profile reused its one completed combined checkpoint. The detectors themselves were not rerun.

| Profile | Correlated groups | Eligible proposals | Selected candidates | Rejected | Fresh wall time | Resume wall time |
|---|---:|---:|---:|---:|---:|---:|
| Baseline 40/30/20/10 | 16 | 0 | 0 | 16 | 0.0284 s | 0.0155 s |
| Lower visual 40/35/15/10 | 16 | 1 | 1 | 15 | 0.0378 s | 0.0283 s |

Peak Python process RSS during these runs was **25,316 KiB (about 24.7 MiB)**. This is a process high-water mark from the short scoring process, not a system RAM or long-video benchmark. Fresh runs processed one candidate window and reused none; resume runs processed zero and reused one. Component counts, correlation group counts, candidate results and rejection records were reproduced. No detector reprocessing occurred.

### Selected lower-visual candidate

- **Time:** 00:52.645–01:12.645; 20.000 seconds.
- **Primary event:** 01:01.611.
- **Category:** unexpected reaction (inherited from transcript detector).
- **Score/evidence:** transcript 11.4, audio 48.6, visual 0.0, context 93.5; combined **30.9/100**, moderate evidence; rank 1.
- **Supporting events:** transcript `te-94e912c21cede0a3`, audio `ae-1b54e81f164e467d`.
- **Selection reasons:** weak transcript event and moderate audio activity were temporally overlapping; lower-visual available weights yielded a score just over the configured 30-point gate.
- **Warnings:** audio activity is not semantic evidence; visual event not correlated; weak transcript evidence.
- **Original ASR context:** “Oh, I'm driving a car? I'm listening to the radio. I'm listening to FM 107.9. It looks like I'm” (00:53.680–01:08.580; source segment `chunk-00000-s000006`). The truncated final clause is preserved as recognized; the engine does not complete it.

Under the baseline profile, the same transcript/audio support set scored **28.5/100** and was rejected below the 30-point threshold. The lower-visual profile selected it at 30.9. The absolute score difference is small, and this outtake may be routine commentary; this is only a review candidate, not a verified highlight. The previously high-scoring isolated visual flash did not count as corroboration. The baseline produced no selected candidate; this is allowed and no quota was forced.

No independent human reference review was conducted for this combined candidate. No semantic accuracy or entertainment-quality claim is made. Timestamp arithmetic, source-bound clip intervals, selected-candidate non-overlap and transcript context/segment IDs were verified by runtime validation. Semantic event-time accuracy was not established by this smoke test.

## Performance and limitations

The engine performs bounded sequential reads and an on-disk event index. The current 19-event sample completed scoring in under 0.04 seconds. That says little about 5–8-hour jobs. Maximum configured event rows are two million per signal and individual checkpoint byte limits apply; larger real projects may need deliberate limit review. SQLite indexing and writing the final JSON add disk I/O. Rejected detail storage is bounded and can be truncated.

The component detectors provide activity signals, not semantics. Weak transcript evidence can pass only when corroborated by another temporally related signal and the score gate; a candidate can still be a false positive. Event timing windows and the context score are heuristics. Cross-modal correlation reduces obvious proximity-only merges but cannot establish causal relation. The score does not estimate virality. A single short Outlast sample cannot choose production weights or validate quality across games, recording styles or long videos. The 25 MiB memory result does not establish 8-hour resource use.

## Phase state and remaining verification

The transcript, audio, visual and combined scoring/selection components are user-approved as component-level completions. General highlight accuracy, manually reviewed precision/misses, production scoring weights, and 5–8-hour runtime/RAM/disk performance remain unverified for Phase 4.6. Evaluation framework preparation is documented separately in `reports/phase-4-evaluation-preparation-report.md`. No rendering, captions, or commit was started.

# Phase 4.2.1 — Transcript Detection Stabilization

**Status: PASS — component-level completion approved by the user.** The user approved Phase 4.2 and Phase 4.2.1 for component-level completion. General highlight quality remains unverified and is reserved for Phase 4.6. The Outlast transcript is one unannotated sample; lower scores demonstrate the revised rules' behavior on this sample, not a general accuracy improvement. No audio analysis was implemented as part of this report.

## Scope and skills

Read the current transcript analyzer, approved highlight design, scoring rules, transcript event schema, Phase 4.2 report, and the four requested skills. Invoked and followed `gaming-highlight-analysis`, `english-transcription`, `low-memory-processing`, and `project-testing`.

Only the existing transcript JSON was reused. There were no video downloads, transcription/model runs, new dependencies, APIs, or audio/visual analysis.

## Changes

- `src/ai_gaming_clipper/highlights/transcript.py`: versioned scoring changes, explicit evidence strengths, separate trigger/support intervals, punctuation-independent structure, context-sensitive cues and incomplete/ASR warning handling.
- `schemas/transcript-events-v1.schema.json`: schema 1.1 fields for evidence strength and trigger intervals, with supporting ASR segment bounds documented separately.
- `tests/test_highlights.py`: 10 regression tests covering weak ordinary interjections, surprise/panic and celebration cues, sarcasm/ambiguity, repeated fillers, punctuation, truncated speech, independent cue families, quiet dialogue, trigger/support intervals, and rule-version invalidation.
- `docs/highlight-scoring-rules.md`, `docs/highlight-detection-design.md`, and `docs/development-roadmap.md`: documented the updated score behavior, output fields, limitations and Phase 4.2.1 status.
- This report.

No ingestion, transcription, or production configuration behavior was changed. No Git commit was created.

## Why isolated reactions scored too highly

The earlier rule treated question/exclamation punctuation as dialogue structure and contextual support. That is unreliable for generated ASR punctuation. Short `oh`, `ooh` and `what` cues also had comparatively high lexical weights, could receive contextual/density points, and were not consistently penalized when embedded in routine narration. They therefore crossed the transcript-only review threshold despite having no independent support.

The revised scoring preserves punctuation in raw ASR text but does not use it for a cue gate, score, or question/response structure. Isolated short reactions have lower cue weights, routine narration is penalized, and they remain in the event artifact as weak evidence even below the configured transcript review floor. Lexical question openings plus adjacent response structure preserve quiet dialogue candidates without depending on punctuation. Related cues merge only when their trigger times are close and they share supporting ASR evidence; separate reactions in one long ASR segment are not combined solely because the segment overlaps.

The experimental transcript score remains:

```text
100 * clamp(0.55*lexical + 0.20*structure + 0.15*context_support
            + 0.10*speech_density - routine_penalty, 0, 1)
```

The current routine penalty is 0.10 when configured routine narration patterns occur. Repetitions remain capped. Evidence strength is `strong` only at score 55 or above with at least two distinct cue families; `moderate` is used for qualifying non-weak evidence below that combination. Isolated short reactions, truncated utterances, or ASR quality concerns are `weak`. These labels describe the current rule evidence, not calibrated confidence or entertainment quality.

## Timestamp semantics

`trigger_start_seconds` and `trigger_end_seconds` preserve the exact cue word/phrase interval from ASR word times, with valid segment-time fallback where word times are absent. `start_seconds` and `end_seconds` preserve the complete supporting ASR segment or dialogue span. ASR segments can combine multiple sentences, so this broader span can contain unrelated speech; the trigger interval is the precise cue anchor. Neither interval is stretched to invent missing speech. Schema and runtime checks require the trigger to remain within the support span and both to remain source-bounded.

## Outlast before-and-after comparison

Input remained `work/jobs_english_stabilization/20261212T053920Z-e69abe6cf7/transcripts/chunk-00000.json` (120.014 seconds, 12 ASR segments, 200 word entries). The earlier artifact used analyzer 0.1.3 and schema 1.0. The revised fresh run used analyzer 0.2.1 and schema 1.1.

| Previous cue time and score | Revised supporting span | Revised trigger time | Revised score/strength | Revised reasons and warnings |
|---|---|---|---|---|
| 00:53.68–00:54.12, **48.5** | 00:53.68–01:08.58 | 00:53.68–00:54.12 | **11.4 / weak** | `reaction_oh`, `routine_commentary_downweighted`, `asr_quality_concern`; warning: `asr_quality_concern`. ASR text: “Oh, I'm driving a car? I'm listening to the radio. I'm listening to FM 107.9. It looks like I'm…” |
| 01:41.49–01:41.73, **47.0** | 01:33.86–01:47.62 | 01:41.49–01:41.73 | **18.3 / weak** | `reaction_ooh`, `routine_commentary_downweighted`; no quality warning. ASR text: “I'm going to get out of my car here. I turned off my car. Ooh, I have some files. In Outlast, …” |
| 01:59.04–01:59.36, **44.2** | 01:54.12–01:59.98 | 01:59.04–01:59.36 | **15.5 / weak** | `reaction_ooh`, `routine_commentary_downweighted`, `incomplete_utterance`; warning: `truncated_utterance`. ASR text: “notes. I'll just close it. Ooh, I picked up-” |

The original trigger timestamps are preserved exactly. The previous `question_or_reaction_punctuation` support reason is gone. The ordinary “get out of my car” phrase is no longer counted as a panic cue; the broad ASR segment span still contains that text, while only the later “Ooh” is the event trigger. All three signals remain available to later audio/visual corroboration, and none is labeled strong. This single transcript was not manually annotated for highlight quality; no precision, recall, or real-world accuracy claim is made.

## Processing and recovery measurements

Fresh analysis after the analyzer version change processed one chunk and reused zero. It emitted three weak/low-scoring events with no invalid input chunks. Measured wall time was **0.01073 seconds**, process CPU time **0.00830 seconds**, and process maximum RSS **22,288 KiB** (about 21.8 MiB). System `MemAvailable` was **4,347,445,248 bytes** before and **4,347,228,160 bytes** after; `SwapFree` was **7,083,094,016 bytes** at both readings. These are point-in-time system readings, not peak system usage.

A subsequent run took **0.00246 seconds**, processed zero chunks, reused one valid event checkpoint, and returned the same three events. Automated tests separately verify that changing the analyzer/scoring version invalidates the cached event checkpoint and forces reprocessing; configuration changes also invalidate it.

## Automated verification

Focused highlight tests: **30 passed**. Complete suite command:

```bash
PYTHONPATH=src "$HOME/.venvs/ai-gaming-clipper/bin/python" -m unittest discover -s tests -v
```

Complete suite: **74 passed, 0 failed** in 8.222 seconds. This includes the prior 64 tests and 10 stabilization regressions. The tests also retain coverage for corruption recovery, configuration invalidation, deterministic output, long synthetic sequential processing and unavailable audio/visual signals. No external dependencies were added for schema checking; the JSON schema parses, the event test checks required fields against it, and runtime event validation checks field/range invariants.

## Remaining limitations and status

- Rule-based cues cannot reliably infer sarcasm, vocal emotion, laughter, or whether a reaction corresponds to an important gameplay event. Sarcasm tests cover conservative non-promotion, not general sarcasm recognition.
- Weak interjections deliberately remain in the intermediate artifact; Phase 4.2.1 does not promote them into final clips. Later multimodal fusion must corroborate them.
- The support interval follows ASR segment boundaries. A long segment can encompass multiple utterances, as seen at 01:41; exact trigger bounds remain separately available.
- This sample is only two minutes, transcript sparse, and lacks manually labeled event references. No general real-world accuracy or performance conclusion follows from it.
- No audio/visual scores or final 20–60 second candidate windows are produced. The 40/30/20/10 weights remain an experimental future baseline.

Phase 4.2.1 is **PASS** for component-level completion following user approval. Broader annotated gameplay validation remains outstanding for Phase 4.6. Phase 4.3 is a separate audio-analysis component. No Git commit was made for these changes.

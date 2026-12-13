# Phase 4.6.4 — Funny gameplay manual candidate verification

**Status: user review recorded; awaiting review of this report.** This is a post-detection usefulness review of one initial calibration recording, not held-out validation. No detection, scoring, reference annotation or production code was changed.

## Review artifact and verified totals

The 16 ratings are saved separately in `work/evaluation/20261212T110031Z-dac36a219f/manual-candidate-review-v1.json`, following the horror review artifact convention. It preserves the user's ratings and observations exactly; blank observations remain empty strings. Each interval maps to the matching saved baseline and/or lower-visual candidate ID. The artifact is explicitly a post-detection usefulness review, not a set of independent reference events.

Counts and percentages were independently recomputed from the 16 unique interval ratings:

| Scope | Good | Average | Bad | Strict quality (Good only) | Inclusive quality (Good + Average) |
|---|---:|---:|---:|---:|---:|
| Unique intervals | 9/16 (56.25%) | 3/16 (18.75%) | 4/16 (25.00%) | 56.25% | 75.00% |
| Baseline profile | 7/13 (53.85%) | 3/13 (23.08%) | 3/13 (23.08%) | 53.85% | 76.92% |
| Lower-visual profile | 8/14 (57.14%) | 2/14 (14.29%) | 4/14 (28.57%) | 57.14% | 71.43% |

The unique-interval counts are not additive across profile totals: 11 exact intervals are shared between the profiles, with different candidate IDs and scores.

## Candidate mapping and user observations

| # | Interval (seconds) | Rating | User observation | Baseline candidate (score) | Lower-visual candidate (score) | Existing reference match |
|---:|---:|---|---|---|---|---|
| 1 | 65.717–85.717 | Good | Getting the car by helicopter | `cand-4b304dfa64fbfbda` (39.9) | `cand-57983e475a32665a` (43.0) | — |
| 2 | 137.850–157.850 | Good | A person falls from a building and laughter | `cand-88a5475c1e50814a` (47.3) | `cand-516a684c6a859bab` (43.7) | — |
| 3 | 170.850–191.445 | Bad | Playing with helicopter and laughter | — | `cand-b246994d5079d023` (30.7) | — |
| 4 | 175.534–195.534 | Average | Playing with helicopter and laughter | `cand-ae63a0afb165cf42` (33.5) | — | — |
| 5 | 236.993–256.993 | Average | Taking bus from another NPC | `cand-4ddaa21c3a76f504` (35.0) | `cand-b1e1d7b8cde0d116` (36.8) | — |
| 6 | 290.157–310.157 | Good | Blasting the bus using launcher | `cand-022c8f83a5bfe579` (66.8) | `cand-34f3bff6fb03ef3b` (67.0) | F03 |
| 7 | 314.611–334.611 | Average | Shooting a person from the car and taking helicopter | `cand-957894fd88b45909` (35.4) | `cand-bb0d72bbe61bc71c` (36.6) | — |
| 8 | 342.630–362.630 | Good | Chasing with helicopter | `cand-5cfe93a8d096f954` (49.1) | — | — |
| 9 | 346.815–366.815 | Good |  | — | `cand-6f457c6cef8f6b18` (52.2) | — |
| 10 | 388.281–408.281 | Good | Targeting the enemy helicopter and rocket | — | `cand-71875dd1e2331fa4` (30.9) | — |
| 11 | 409.284–429.284 | Good |  | `cand-6a9f00e2436f2369` (41.3) | `cand-12f5a355f70594cc` (44.4) | — |
| 12 | 429.392–449.392 | Good |  | `cand-9a108848b26e384a` (71.7) | `cand-1439e76395438457` (71.1) | — |
| 13 | 457.952–477.952 | Bad |  | `cand-138967efe7454706` (30.1) | `cand-0671e5e745b415e4` (33.8) | — |
| 14 | 480.872–500.872 | Bad |  | `cand-26ea601e07047f26` (57.2) | `cand-f0fff45622da2573` (57.4) | — |
| 15 | 503.303–523.303 | Bad |  | `cand-4bb19a94f780b3c1` (55.1) | `cand-c47c9acf39af73ea` (55.3) | — |
| 16 | 541.951–561.951 | Good |  | `cand-dc57f2b35a069194` (57.6) | `cand-1627596f1ecde743` (56.5) | F05 |

Reference matching is copied from the existing deterministic evaluation outputs; the ratings above do not change it.

## Automated metrics versus subjective usefulness

The saved temporal evaluator results remain:

| Profile | Candidates | TP | FP (unmatched reference) | FN | Precision | Recall | F1 | Mean matched IoU | Mean coverage of all references | Mean boundary quality | Duplicate predictions |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline 40/30/20/10 | 13 | 2 | 11 | 3 | 0.1538 | 0.4000 | 0.2222 | 0.5634 | 0.3008 | 0.5190 | 0 |
| Lower-visual 40/35/15/10 | 14 | 2 | 12 | 3 | 0.1429 | 0.4000 | 0.2105 | 0.5634 | 0.3008 | 0.5190 | 0 |

The evaluator matched F03 to candidate #6 and F05 to candidate #16 in both profiles. The other 14 unique reviewed intervals are evaluator-unmatched. Seven of those unmatched intervals received Good: **#1, #2, #8, #9, #10, #11 and #12**. This includes partial coverage of F02 by #1 and partial coverage of F04 by #9–#12. Temporal FP/FN metrics and manual Good/Average/Bad ratings measure different things; neither set is substituted for the other.

## Missed and partially covered references

### F01 — 1–10 seconds

No selected candidate overlaps F01. The saved transcript and audio event packages contain no events in this interval. Sparse visual analysis did emit short motion/activity events at 0.501–1.502 s (score 57.0), 6.507–7.508 s (33.7), and 8.509–9.009 s (47.9), but these are activity features, not an identified shooting action. There is no transcript/audio corroboration in the artifacts. This is consistent with a short gameplay-only action not being promoted into a candidate, but the files do not isolate a single proven cause. No visual object/action classifier is present to identify that one character shoots another.

### F02 — 45–110 seconds, full 65-second reference retained

Candidate #1 (65.717–85.717) received Good with the user observation “Getting the car by helicopter.” It overlaps 20.000 s of the 65-second reference: **30.77% coverage**, below the unchanged 50% match threshold. Thus the official result remains FN even though the user rated the selected portion Good. Other detector support in the interval includes weak transcript cues and audio activity, with no correlated visual event for this candidate; the stored modalities do not encode the helicopter/car relationship semantically.

### F04 — 365–435 seconds, full 70-second reference retained

| Reviewed candidate | User rating | Overlap with F04 | Full-event coverage |
|---|---|---:|---:|
| #8, 342.630–362.630 | Good | 0 s (ends before F04) | 0% |
| #9, 346.815–366.815 | Good | 1.815 s | 2.59% |
| #10, 388.281–408.281 | Good | 20.000 s | 28.57% |
| #11, 409.284–429.284 | Good | 20.000 s | 28.57% |
| #12, 429.392–449.392 | Good | 5.608 s | 8.01% |

These review results indicate that useful parts of the long sequence were found, but no single clip covers 50% of the full human event. The evaluator is one-to-one and does not union several candidate clips into a match. F04 remains an official FN in both profiles. Candidate #8 may be useful lead-in/context per the user's observation but lies outside the annotated interval; no temporal match is claimed.

## Why Bad candidates #14 and #15 scored relatively high

The combined score rewards correlated signal activity and context completeness. The scores are explainable from the saved feature values, but the underlying audio/visual features do not establish semantic humor or relevance.

| Candidate | Profile | Transcript | Audio | Visual | Context | Combined | Saved evidence and warnings |
|---|---|---:|---:|---:|---:|---:|---|
| #14 `cand-26ea601e07047f26` | Baseline | 28.3 (weak) | 73.1 (strong audio event) | 70.0 (moderate scene-change event) | 100 | 57.2 | Audio sustained high energy 487.6–489.2; visual scene-change candidate 488.522–489.523; weak transcript reaction 488.49–494.99. Warnings say audio activity and visual change are not semantic evidence. |
| #14 `cand-f0fff45622da2573` | Lower-visual | 28.3 (weak) | 73.1 (strong audio event) | 70.0 (moderate scene-change event) | 100 | 57.4 | Same support and warnings as baseline. |
| #15 `cand-4bb19a94f780b3c1` | Baseline | 25.5 (weak) | 71.4 (weak short burst) | 67.3 (moderate visual activity) | 100 | 55.1 | Transcript event 504.31–508.19; audio transient only 512.2–512.3; visual activity 509.51–512.513. Warnings explicitly mark a brief transient and nonsemantic audio/visual signals. |
| #15 `cand-c47c9acf39af73ea` | Lower-visual | 25.5 (weak) | 71.4 (weak short burst) | 67.3 (moderate visual activity) | 100 | 55.3 | Same support and warnings as baseline. |

For #14, both profiles use transcript 28.3, audio 73.1, visual 70.0 and context 100. Their weighted arithmetic yields about 57.2/57.4. For #15, transcript 25.5, audio 71.4, visual 67.3 and context 100 yield about 55.1/55.3. Lower-visual transfers 5 percentage points from visual to audio, so the score rises slightly because audio activity is higher than visual activity. These Bad ratings show that cross-modal timing correlation is not equivalent to semantic corroboration: all three streams can coincide around a moment without the moment being a good funny-gameplay clip. The score calculation did not malfunction; the activity evidence's meaning is limited.

Candidate #13 is another useful control: it was Bad despite lower scores (30.1/33.8), with audio 73.8 as the only nonzero signal, no transcript context, and a single-signal cap. This suggests the score cap limits, but does not eliminate, activity-only selections.

## Candidate #3 versus #4 — boundary comparison

The two intervals overlap for **15.911 seconds**. Candidate #3 is 170.850–191.445 s (lower-visual, Bad); #4 is 175.534–195.534 s (baseline, Average). #3 starts 4.684 seconds earlier and ends 4.089 seconds earlier. Both packages cite the same transcript event (32.2, weak; “Oh, no, he's not on...” including ASR-disfluent text) and same visual event (54.7, moderate scene-change candidate near 184.017–185.018), with audio score 0 and context 96.5. No audio event was correlated.

The review descriptions are identical (“Playing with helicopter and laughter”), but ratings differ. The changed boundaries expose different lead-in and tail context and could affect perceived completeness; available evidence cannot establish that the boundary shift caused the rating difference. The profile score difference (30.7 versus 33.5) is consistent with the changed weights applied to the same signal values, not a demonstrated difference in evidence quality.

## Signal patterns across review outcomes

- Useful candidates have varied support. #6 (Good, matched F03) had transcript/audio/visual scores 63.1/64.9/60.3. #16 (Good, matched F05) had 21.4/69.3/91.5; transcript was weak while audio/visual activity was high. Candidate #10 was Good with only audio activity (65.5), empty transcript context and no visual score. This argues against a blanket rule that rejects single-modality candidates.
- The Good F02 portion #1 had transcript 28.6, audio 62.6, visual 0; the Good F04 clips also varied from transcript-plus-audio with no visual (#8/#9/#11) to audio-only (#10) to strong three-signal celebration (#12). Semantic quality therefore cannot be inferred from one fixed signal pattern on this small sample.
- Average #5 had no strong independent event cue in candidate metadata (baseline transcript 0, audio 66.8, visual 29.7; lower profile produced the same interval). Average #7 was also unmatched and describes a game action. The user review is the only semantic assessment here.
- Scores #14/#15 are high relative to their Bad ratings because strong acoustic activity, scene/motion activity and a complete-context value combine while transcript reaction scores are weak. Warnings in the artifacts explicitly preserve this limitation.

## Comparison with the horror calibration sample

| Benchmark/profile | Manual unique/profile rating | Strict Good | Inclusive Good + Average | Original temporal F1 |
|---|---|---:|---:|---:|
| Horror unique intervals | 8/11 Good | 72.73% | 90.91% | Not pooled across profiles |
| Horror baseline | 7/9 Good | 77.78% | 88.89% | 0.4286 |
| Horror lower-visual | 7/9 Good | 77.78% | 100.00% | 0.2857 |
| Funny unique intervals | 9/16 Good | 56.25% | 75.00% | Not pooled across profiles |
| Funny baseline | 7/13 Good | 53.85% | 76.92% | 0.2222 |
| Funny lower-visual | 8/14 Good | 57.14% | 71.43% | 0.2105 |

The horror and funny samples differ in source, category, event mix, annotation boundaries and candidate counts. The horror review also exposed a temporal match rated Bad, while this funny review found multiple Good unmatched candidates and useful portions of long references below the threshold. These are calibration observations only; do not infer category-wide quality or tune weights from one source per category.

## Recommendations for future optimization (not implemented)

1. Evaluate a separate semantic-relevance or category-fit signal alongside raw audio/visual activity. Candidate #14 and #15 demonstrate that temporal corroboration across activity detectors may still be semantically irrelevant. Keep nonverbal candidates available; #10 and #16 were manually Good with weak or missing transcript evidence.
2. Assess whether the context-completeness value belongs primarily in boundary quality rather than event-interest ranking. Its 100/100 value contributes 10 points to #14/#15 despite the user's Bad judgment. Any change should be tested on a separate calibration set and held-out sources.
3. Keep explicit weak-transcript and nonsemantic-activity warnings visible in candidate review. Do not treat a component's “strong” acoustic event class as strong entertainment evidence.
4. Preserve boundary alternatives for adjacent/nearby evidence. #3/#4 differ by several seconds and got different human ratings despite sharing supporting events; assess boundary quality manually before automating cuts.
5. For F01-like visual actions, evaluate whether sparse motion evidence can improve candidate formation without assuming that pixel motion identifies a specific action. Avoid a heavyweight vision model unless separately approved and measured.
6. Continue recording partial coverage for long references without shortening the human event or changing the official 0.50 one-to-one metric. Consider a supplemental multi-clip coverage measure only as a separate metric with clear anti-double-counting rules.
7. Gather more independent funny, horror and calm/ordinary sources before changing weights. Keep these two videos in calibration, not held-out validation.

## Integrity and verification

No transcription, detection, rendering, dependency install or code test rerun was necessary for this review-only task. The previous funny evaluation report records **173 passing tests** for the unchanged implementation. This turn independently verified mapping counts and percentages and ran `git diff --check`.

Pre-review checksums were recorded for the source video, frozen annotations, both evaluation JSON files and both candidate packages. Final checks confirmed those six files are unchanged. The review artifact is the only new private benchmark artifact; it is under ignored `work/`. `git check-ignore -v` confirms the source MP4 and benchmark work artifacts are excluded. No original annotation or automated result was edited; no commit or push was made. The benchmark remains a single calibration sample; the footage's continuous/unedited status remains unverified.

**Manual candidate review recorded. Waiting for user review; the competitive benchmark has not been started.**

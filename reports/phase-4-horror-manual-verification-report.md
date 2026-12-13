# Phase 4.6.3 — Horror candidate manual verification

**Status: manual review recorded; awaiting user review.** This is one initial calibration recording, not held-out validation. No detection was rerun, and no score, threshold, code, or original reference annotation was changed.

## Review artifact and candidate mapping

The user's post-detection ratings are saved separately in `work/evaluation/20261212T095405Z-0f94a2506e/manual-candidate-review-v1.json`. It records all 11 unique reviewed intervals, the review context, and the two source profiles. It is explicitly a *post-detection candidate usefulness review*, not an independent reference annotation. The existing `manual-annotations-v1.json` and both `*-evaluation-v1.json` files were read only and remain unmodified.

| Interval | Rating | Baseline candidate ID | Lower-visual candidate ID |
|---|---|---|---|
| 02:37–02:57 | Good | `cand-0d265ab10c396d80` | `cand-836fa8966a7c17ed` |
| 03:21–03:41 | Average — having fun with a photo on the wall | `cand-3b722934b880d8e1` | `cand-fbc68ffbe0db5900` |
| 04:15–04:35 | Bad — nothing horror, just having fun | `cand-b4cee46e2bca403c` | — |
| 04:26–04:46 | Good | — | `cand-9038fb48d3629f76` |
| 04:41–05:01 | Good | `cand-c5f7b0ba15f06c11` | — |
| 05:18–05:38 | Good | `cand-fc347163b647561e` | `cand-bf55ec2e3cf7e77b` |
| 05:57–06:17 | Average — just having fun with a photo | — | `cand-73879efcc7009305` |
| 06:39–06:59 | Good | `cand-732e0c498e8472cf` | `cand-6254387e8f00c812` |
| 07:35–07:55 | Good | `cand-9ddab12d02448ce1` | `cand-3c3da447fb742186` |
| 08:10–08:30 | Good | `cand-6edb50244722cc6b` | `cand-03bf15012dd5d432` |
| 08:52–09:12 | Good | `cand-b436eead71787bc8` | `cand-3141e34024e59dc6` |

## Usefulness ratings

Counts and percentages were independently calculated from the 11 unique reviewed intervals and profile-specific candidate membership. Strict usefulness counts Good only; inclusive usefulness counts Good plus Average.

| Scope | Good | Average | Bad | Strict usefulness (Good) | Inclusive usefulness (Good + Average) |
|---|---:|---:|---:|---:|---:|
| Unique intervals | 8/11 (72.73%) | 2/11 (18.18%) | 1/11 (9.09%) | 8/11 (72.73%) | 10/11 (90.91%) |
| Baseline profile | 7/9 (77.78%) | 1/9 (11.11%) | 1/9 (11.11%) | 7/9 (77.78%) | 8/9 (88.89%) |
| Lower-visual profile | 7/9 (77.78%) | 2/9 (22.22%) | 0/9 (0.00%) | 7/9 (77.78%) | 9/9 (100.00%) |

These are subjective post-detection usefulness ratings. They do not replace or revise the original reference-matching metrics below.

## Original reference matching, unchanged

The evaluation used deterministic one-to-one temporal matching at 0.50 minimum reference-event coverage. An unmatched prediction is a metric FP relative to the five reference events; that label does not mean a human judged it useless. Conversely, a temporal TP does not prove the candidate is semantically useful.

| Profile | Selected | TP | FP (unmatched reference) | FN | Precision | Recall | F1 | Mean IoU of matches | Mean coverage of all reference events | Mean boundary quality | Duplicate predictions |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline 40/30/20/10 | 9 | 3 | 6 | 2 | 0.3333 | 0.6000 | 0.4286 | 0.3420 | 0.5908 | 0.7307 | 0 |
| Lower-visual 40/35/15/10 | 9 | 2 | 7 | 3 | 0.2222 | 0.4000 | 0.2857 | 0.3918 | 0.3956 | 0.6780 | 0 |

The baseline interval 04:15–04:35 is the matched H03 prediction (`cand-b4cee46e2bca403c`): its 20-second clip overlaps H03's 266–272-second reference interval completely. It was nevertheless rated **Bad** by the user. This is not a calculation error: matching used only temporal overlap and its category match was false. The candidate's transcript trigger was moderate (49.6/100) around 264.44–264.96, with “You know what I mean? Whoa. Shut up. Shut up.”; visual sustained activity scored 57.0 around 255.522–257.524. There was no correlated audio event. The candidate thus received temporal credit despite weak/irrelevant semantic support for the reviewed horror moment. The user's Bad rating also conflicts with the original H03 reference description (“Window suddenly closes, causing fear”) for a moment inside that same clip. Preserve both records: the reference annotation was not altered; this inconsistency should be clarified during future annotation adjudication rather than hidden by the metric.

The lower-visual H03 clip (`cand-9038fb48d3629f76`, 04:26–04:46) was rated Good. It overlaps H03 fully and includes “Shut up. Shut up. Oh my god, that was amazing. What the fuck? That was amazing.” The transcript cue is strong (80.2/100), but audio and visual scores are zero and the detector appropriately warns `single_signal_only` and caps the combined score at 41.1. The user's useful rating is semantic/manual evidence unavailable to the current signals.

## Review of unmatched candidates

The following evaluator-unmatched proposals received favorable ratings and should not be treated as false highlights in the human sense:

- **Good, 02:37–02:57:** both profiles' candidate (`cand-0d265ab10c396d80`, `cand-836fa8966a7c17ed`) was unmatched to H01–H05 but rated Good. It has strong transcript evidence (71.7) and strong visual activity (69.4), around “Oh, my God. Fucking bottles just jumped out at me, man. What the fuck?” The report warned visual activity is not semantic evidence; manual review confirms this candidate is useful, but only for this sample.
- **Average, 03:21–03:41:** both profiles' candidate was unmatched, rated Average, and described as having fun with a wall photo. Its transcript score is 61.1 with moderate frustration cueing, while visual activity is weak (33.0). This suggests detector category/evidence strength can overstate horror relevance when dialogue is playful or directed at an in-game object.
- **Average, 05:57–06:17:** lower-visual candidate `cand-73879efcc7009305` was unmatched and rated Average (“just having fun with a photo”). It is audio-only: audio activity 66.6/100, no transcript context, no correlated visual event, and warnings for single-signal evidence and unavailable transcript context. This is a clear example of activity being detectable without semantic category confidence.

Other Good candidates have different evidence patterns: 04:41–05:01 combines strong transcript (64.1) with weak visual (31.0); 05:18–05:38 combines strong transcript (68.6) with weak visual (28.9); 06:39–06:59 and 08:52–09:12 combine strong/moderate transcript cues with visual activity; 07:35–07:55 has strong audio activity (65.2) but only weak transcript evidence (28.6). Human review indicates these varied cues can still surface useful moments, while signals alone do not determine usefulness.

## Why H01 and H02 were missed

Both remain false negatives in both original profile evaluations; their references and metrics are unchanged.

- **H01, 85–93:** the nearest transcript reaction was weak (25.1) at 93.09–94.39, just beyond the reference end. The human description emphasizes sudden music and a door failing to open, a visual/audio event that may have little spoken reaction. No related audio or visual event was detected/correlated. Sparse 2 FPS visual samples, activity-oriented features, adaptive audio thresholds, event correlation windows, and candidate selection can all miss a short, low-motion or nonverbal cue. The stored evidence does not isolate which one caused this miss.
- **H02, 133–142:** transcript events around 136.04–143.20 (29.0) and 144.44–148.76 (30.9) were weak; a visual burst at 132.03–132.53 (46.5) was also weak and did not temporally correlate with transcript evidence into a selected candidate; no audio event supported it. A quiet piano scene interrupted by a visual ghost action may not create strong RMS or frame-difference features. These existing artifacts support a multimodal correlation/threshold miss as plausible, but do not identify a single proven root cause.

## Processing and resource measurements

No processing was repeated for this review. Measurements below are from the original benchmark report:

- Fresh extraction: 0.777 s; peak process RSS 19,968 KiB.
- Fresh transcription: 235.597 s external wall / 233.662 s pipeline inference; peak process RSS 1,015,288 KiB (~991.5 MiB).
- Transcript analysis: 0.055 s; peak RSS 26,260 KiB.
- Audio analysis: 2.300 s; peak RSS 26,080 KiB.
- Sparse visual analysis: 38.073 s; peak RSS 65,700 KiB.
- Baseline combined scoring: 0.052 s; peak RSS 26,653 KiB.
- Lower-visual combined scoring: 0.043 s; peak RSS 26,423 KiB.
- Total fresh pipeline work across both profiles: 276.897 s (4m36.9s). Resume checks were separate and excluded from this total.

These stage-local peaks are not additive; child-process memory was not included where unavailable. The manual review artifact contains no new performance measurement.

## Recommendations (not implemented)

1. During reference adjudication, explicitly confirm H03's human description against the video, since the later Bad candidate rating conflicts with its reference semantics. Keep reference labels and post-detection ratings in separate artifacts.
2. Evaluate semantic relevance by recording category in addition to event overlap. A scene can be useful while not matching the annotated event, and a temporal match can be semantically poor.
3. Examine short, nonverbal events with denser or event-triggered sampling on a future benchmark, especially H01/H02. Do not infer that global sensitivity should simply be raised from these two misses.
4. Treat music/energy, motion, transcript emotion, and category as separate evidence. Consider whether a confidence gate on single weak or nonsemantic cues helps, while retaining manually confirmed audio-only candidates for other genres.
5. Collect more independently annotated recordings, including calm/ordinary footage, before changing weights or thresholds. Keep this horror clip in calibration only and reserve separate clips for held-out validation.

## Scope and verification

Verified and invoked `gaming-highlight-analysis`, `low-memory-processing`, and `project-testing`; read the existing evaluation report and source candidate/evaluation artifacts. Arithmetic was independently checked: unique 8 Good / 2 Average / 1 Bad; baseline 7/1/1; lower-visual 7/2/0. No tests or detector runs were needed because no code changed. Existing source report records 173 tests passed and `git diff --check` passed. No dependencies, models, or media were downloaded; no commits were made; Phase 4.7 was not started.

**Phase 4.6.3 review artifact and report are prepared. Waiting for user review.**

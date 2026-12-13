# Phase 4.6.2 — Horror benchmark detection and evaluation

**Status: evaluation run complete; awaiting user review.** This 10-minute horror recording is an initial calibration sample, not held-out validation data. No scoring profile was changed, and automated matching does not establish whether unmatched proposals are genuinely interesting or uninteresting.

## Skills and procedure

Native Codex discovery was verified for and the skill instructions invoked: `english-transcription`, `gaming-highlight-analysis`, `ffmpeg-processing`, `low-memory-processing`, and `project-testing`. The detection pipeline was run sequentially. Human annotations were saved and validated before detector outputs were read; they were never provided to transcription or detectors.

Job: `20261212T095405Z-0f94a2506e`  
Source fingerprint: `2a3fdf11f8b7d2ac22d2b972dde4205c311c26c7e9810369e7cfbae884ba1251`  
Source: `raw footage/horror_benchmark_01.mp4`, duration 600.066133 s.

The manual reference file is `work/evaluation/20261212T095405Z-0f94a2506e/manual-annotations-v1.json`. It contains the five user-provided timestamps and descriptions. Required categories and 5-second context fields are explicitly labeled provisional in reviewer notes, rather than user judgments. No importance ratings were added. Annotation validation passed. Its pre-detection and final SHA-256 match: `4f2b2e00d776357e64f072cf447c4c71ccb9b36d7e3af17471c0d063c187cc01`; the file was not changed after detection.

## Transcription and detection execution

| Stage | Fresh processing | Separate resume check |
|---|---:|---:|
| Audio extraction | 0.777 s; peak RSS 19,968 KiB | 0.016 s; reused 1 chunk |
| English transcription | 235.597 s wall (pipeline inference 233.662 s); peak RSS 1,015,288 KiB | 0.032 s; reused 1, processed 0 |
| Transcript analysis | 0.055 s; peak RSS 26,260 KiB | 0.010 s; reused 1 |
| Audio analysis | 2.300 s; peak RSS 26,080 KiB | 0.027 s; reused 1 |
| Sparse visual analysis | 38.073 s; peak RSS 65,700 KiB | 0.105 s; reused 3 chunks |
| Combined baseline | 0.052 s; peak RSS 26,653 KiB | 0.032 s; reused 3 chunks |
| Combined lower-visual | 0.043 s; peak RSS 26,423 KiB | 0.041 s; reused 3 chunks |

Total fresh processing across extraction, transcription, all component analysis and both scoring profiles was **276.897 s (4m36.9s)**. Resume time is excluded. It is a sum of stage wall times, not the evaluator/test/report time. Transcription was Faster Whisper multilingual small, cached revision `536b0662742c02347bc0e980a01041f333bce120`, faster-whisper 1.2.1 / CTranslate2 4.9.2, CPU INT8, English, transcribe, 4 CPU threads, 1 worker, word timestamps and existing VAD settings. No translation was requested. The model was already cached; no model download occurred.

Transcript contained **267 segments and 1,144 words**. Timestamp validation found no invalid ranges and no missing word timestamps. **34 zero-duration word timestamps** were retained as produced by ASR; this is a data-quality limitation, not repaired or expanded. Audio extraction produced one 600.066133-second mono 16 kHz PCM chunk. Visual analysis sampled 1,200 frames, 1.99978 FPS actual. Stage-local peak RSS values are process measurements; they are not additive, and FFmpeg child RSS is not included where the stage did not expose it. System RAM available before/after transcription was 4,244,922,368 / 3,470,045,184 bytes. Swap free changed from 6,991,204,352 to 6,966,374,400 bytes (about 23.7 MiB consumed).

Component event counts: transcript 35, audio 7, visual 46. Both profiles correlated 77 event groups and began from the same detector checkpoints. Baseline produced 17 proposals, selected 9 and retained 68 rejected explanations. Lower-visual produced 16 proposals, selected 9 and retained 68 rejected explanations. These intermediate/rejected counts are not reference-match metrics.

## Profile evaluation

The deterministic evaluator used one-to-one maximum-cardinality matching with reference-event coverage threshold 0.50 and duplicate overlap threshold 0.80. Category agreement and boundary/context measures are reported separately. Automated FP means a selected candidate was unmatched to these five references under that rule; it is not a human verdict that the moment lacks value.

| Profile | Selected | TP | FP* | FN | Precision | Recall | F1 | Mean matched IoU | Mean reference event coverage | Mean clip boundary quality | Duplicate / overlapping selected |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline 40/30/20/10 | 9 | 3 | 6 | 2 | 0.3333 | 0.6000 | 0.4286 | 0.3420 | 0.5908 | 0.7307 | 0 / 0 |
| Lower visual 40/35/15/10 | 9 | 2 | 7 | 3 | 0.2222 | 0.4000 | 0.2857 | 0.3918 | 0.3956 | 0.6780 | 0 / 0 |

The lower-visual profile’s mean matched IoU is higher on its two matches, while its recall and F1 are lower. With five references on one calibration video, this is not evidence to select or tune production weights.

### Reference-by-reference comparison

Candidate scores are ranking values, not probabilities. Signal tuple order is transcript/audio/visual/context, each on the component’s 0–100 scale.

| Reference | Baseline result | Lower-visual result | Notes |
|---|---|---|---|
| H01 85–93: sudden music; door fails to open | Miss; no selected clip overlaps | Miss; no selected clip overlaps | Nearest transcript event was weak unexpected reaction at 93.09–94.39 (25.1); outside the annotated interval. No associated audio/visual event. |
| H02 133–142: piano interrupted by ghost closing it | Miss; no selected clip overlaps | Miss; no selected clip overlaps | Weak transcript events 136.04–143.20 (29.0) and 144.44–148.76 (30.9); weak visual burst 132.03–132.53 (46.5); no audio event. They did not correlate into a selected candidate. |
| H03 266–272: window closes; fear | Detected: 255.111–275.111 (20.0 s), score 40.9, signals 49.6/0/57.0/96.5; transcript + visual support, moderate evidence | Detected: 265.550–285.550 (20.0 s), score 41.1, signals 80.2/0/0/90.0; transcript-only support, strong transcript event, capped single-signal score | Both cover the reference event fully. Baseline boundary quality .8741; lower-visual .6967. Lower-visual clip also overlaps H04, described below. |
| H04 281–286: second window closure; laughter | Detected: 281.120–301.120 (20.0 s), score 41.5, signals 64.1/0/31.0/96.5; transcript + weak visual support | Unmatched under one-to-one matching | Baseline event coverage .976, boundary quality .6587; clip begins 0.12 s after the reference start and has no requested pre-context coverage. The lower-visual H03 clip spans H04 and covers 91% of it, but the deterministic one-to-one assignment gives that single prediction to H03, so H04 remains FN. This exposes a limitation of strict one-reference/one-candidate counting when one clip contains adjacent annotated moments. |
| H05 399–409: sudden horror activity | Detected: 399.221–419.221 (20.0 s), score 46.7, signals 69.7/0/45.7/96.5; transcript + visual support | Detected: 399.221–419.221 (20.0 s), score 44.4, signals 69.7/0/45.7/96.5; transcript + visual support | Both provide .9779 event coverage and .6593 boundary quality. Transcript event was strong and visual activity moderate; audio provided no correlated evidence. |

### Unmatched selected candidates for human review

These six/seven candidates are evaluator-unmatched only. Review them against the video; do not treat them as confirmed false highlights.

**Baseline, six unmatched:**

| Candidate | Clip | Score | Supporting evidence | Transcript context |
|---|---:|---:|---|---|
| `cand-0d265ab10c396d80` | 157.130–177.130 | 52.2 | Transcript strong 71.7 + visual strong 69.4 | “I did it. Mike, I think we should... Oh, my God. Fucking bottles just jumped out at me, man. What the fuck?” |
| `cand-fc347163b647561e` | 317.770–337.770 | 42.9 | Transcript strong 68.6 + visual weak 28.9 | “Oh! Did you just have some fucking... Oh my god. What? I'm waiting. I'm waiting.” |
| `cand-b436eead71787bc8` | 531.630–551.630 | 42.0 | Transcript moderate 63.8 + visual weak 34.1 | “It just kicked him, mate. Yeah, same. Whoa, whoa, whoa, whoa. There's shit moving everywhere. There's someone trying to get through doors.” |
| `cand-3b722934b880d8e1` | 201.170–221.170 | 40.7 | Transcript moderate 61.1 + visual weak 33.0 | “Fuck off, man. Such a dick. Fuck off, I hate you guys, man. I'm not playing this number. I'm coming off.” |
| `cand-9ddab12d02448ce1` | 455.126–475.126 | 40.6 | Audio strong 65.2 + transcript weak 28.6 | “What? What? Nothing, mate. You have to tell me.” |
| `cand-6edb50244722cc6b` | 490.460–510.460 | 38.8 | Transcript moderate 53.2 + visual weak 39.4 | “They know what's coming. Crazy little bastards. Whoa! God damn it. God damn it, boys.” |

**Lower-visual, seven unmatched:**

| Candidate | Clip | Score | Supporting evidence | Transcript context |
|---|---:|---:|---|---|
| `cand-836fa8966a7c17ed` | 157.130–177.130 | 48.7 | Transcript strong 71.7 + visual strong 69.4 | Same bottles-jumped reaction quoted above. |
| `cand-3c3da447fb742186` | 455.126–475.126 | 43.9 | Audio strong 65.2 + transcript weak 28.6 | Same “What? What? Nothing, mate...” passage above. |
| `cand-bf55ec2e3cf7e77b` | 317.770–337.770 | 41.4 | Transcript strong 68.6 + visual weak 28.9 | Same “Oh! Did you just...” passage above. |
| `cand-3141e34024e59dc6` | 531.630–551.630 | 40.3 | Transcript moderate 63.8 + visual weak 34.1 | Same “Whoa ... shit moving everywhere” passage above. |
| `cand-fbc68ffbe0db5900` | 201.170–221.170 | 39.0 | Transcript moderate 61.1 + visual weak 33.0 | Same “Fuck off ... I'm coming off” passage above. |
| `cand-03bf15012dd5d432` | 490.460–510.460 | 36.8 | Transcript moderate 53.2 + visual weak 39.4 | Same “They know what's coming ... God damn it” passage above. |
| `cand-73879efcc7009305` | 357.240–377.240 | 31.3 | Audio only, strong 66.6; single-signal cap applied | No transcript context was available in this candidate window. |

## Integrity, tests, and changed files

After processing, source file SHA-256 remained `35802f098040b7e24120654a0e9495c1ef1bfb8ff03050706f79808ba1558c8c`, unchanged from its pre-processing file hash. The supplied source fingerprint is the separate manifest identity `2a3fdf11f8b7d2ac22d2b972dde4205c311c26c7e9810369e7cfbae884ba1251`. The downloaded source was not modified. `.gitignore` excludes the MP4, `work/` artifacts, extracted WAVs, transcript and manual annotation; `git check-ignore -v` confirmed the rules. No private benchmark files are tracked.

Complete automated test suite: **173 passed, 0 failed** in 14.238 s. `git diff --check` passed. Current branch is `main`; no commit was created. The working tree includes existing uncommitted Phase 4 implementation/documentation changes and this report is new; these are reported rather than staged or committed.

Files created/updated for this evaluation:

- `reports/phase-4-horror-benchmark-evaluation-report.md` — this report.
- `work/evaluation/20261212T095405Z-0f94a2506e/manual-annotations-v1.json` — completed, validated independent reference annotations.
- `work/evaluation/20261212T095405Z-0f94a2506e/baseline_40_30_20_10-evaluation-v1.json` — baseline metrics.
- `work/evaluation/20261212T095405Z-0f94a2506e/lower_visual_40_35_15_10-evaluation-v1.json` — lower-visual metrics.
- Ignored per-job checkpoints/results beneath `work/jobs_horror_benchmark/20261212T095405Z-0f94a2506e/` for transcription, transcript/audio/visual analysis and both combined profiles.

## Limitations and recommendation

This is one horror recording, one annotator, five references and one benchmark source used for initial calibration. Do not generalize these precision/recall values to other gameplay. Adjacent reference moments expose a one-to-one assignment limitation; 34 ASR word timestamps have zero duration; audio activity and visual motion are not semantic labels; and profile results differ on a small sample. Manually review all unmatched candidates and missed moments, especially H01/H02 and the lower-visual H04 assignment, before drawing quality conclusions. Keep both scoring profiles unchanged until a separate tuning set and held-out recordings are evaluated. No accuracy or generalization claim is made here.

**Phase 4.6.2 remains pending manual review of the candidate comparison and unmatched proposals. No Phase 4.7 work was started.**

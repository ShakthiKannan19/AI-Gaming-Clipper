# Reference projects analysis

Research performed 2026-12-11 using public GitHub repository pages and READMEs. No repositories were cloned and no code was run. GitHub pages showed both projects available at the supplied URLs.

## AutoClip — zhouxiaoka/autoclip
- **Availability/license:** Public GitHub repository; README states MIT. Verify the exact upstream license file/revision before reusing any code. Current project offers local rendering and multiple source/model routes, with cloud APIs and local-model options. Linux guidance includes Docker/CLI; desktop binaries are not offered for Linux in the researched release page.
- **Observed techniques:** source ingestion via links/local video; transcript-first clip selection; optional local Whisper/SenseVoice or provider transcription; sampled visual analysis; speaker framing; captions and title/description packaging; local FFmpeg render. Repository materials describe a gaming highlight route and sampled frame/OCR budgets.
- **Useful ideas:** keep source adapters distinct from processing; permit existing subtitles; use sparse sampling; separate candidate generation from clip rendering; review/choose candidates before expensive renders; package metadata with each result; track stage and timing behavior.
- **Poor fit:** default cloud model and publishing paths violate no-key/no-paid constraints. Ollama/LM Studio alternatives involve downloading/running models and are excluded. Desktop/service architecture and broad platform/template support add unnecessary scope. Published timing benchmarks are on Apple Silicon and do not establish i5-1235U performance.

## PeakCut — haziqahmedqasmi/PeakCut
- **Availability/license:** Public GitHub repo; GitHub page identifies MIT license. README distinguishes code from project name/logo; inspect LICENSE and TRADEMARKS at a pinned revision before reuse. Caption fonts are separately reported as SIL Open Font License.
- **Observed techniques:** transcript-centered selection and review; gaming guidance says speech is insufficient for gameplay-only events. Facecam detection uses sparse small frames, stable straight borders and temporal stillness checks, with confidence fallback. Gameplay layout fills vertical canvas with cropped gameplay and overlays facecam; absent uncertain facecam falls back to gameplay fill. Static stretches/ad sections can be filtered. Gaming guidance explicitly documents limitations around unsaid visual events.
- **Useful ideas:** conservative facecam confidence threshold, deterministic fallback layout, sparse low-resolution frame sampling, static-screen rejection, combine transcript and nonverbal signals, avoid claiming visual semantic understanding from basic motion/geometry.
- **Poor fit:** the project is a web application with accounts, database/service/deployment surfaces and optional AI provider key. Default speech models may be downloaded and are not the required Faster Whisper Tamil setup. Server concurrency and web/API features are unnecessary. Do not port without checking implementation and dependencies.

## Cross-project guidance
Use the repositories as design references only. Build an auditable deterministic baseline: timed transcript cues + windowed loudness/peak novelty + sparse scene/motion-change evidence; produce explainable scores and let the user review. A stable-border heuristic may suggest webcam geometry, but should require confidence and permit manual layout override. Center crop is a fallback, not an assumption of preserving important gameplay; use safe crop bounds and letterbox/stacked alternatives. Render captions through ASS/libass only after testing Tamil font coverage and shaping. Neither project provides evidence that Tamil/Tanglish ASR or eight-hour processing will meet this machine's quality or time targets.

## Sources
- [AutoClip repository](https://github.com/zhouxiaoka/autoclip)
- [AutoClip README](https://github.com/zhouxiaoka/autoclip/blob/main/README.md)
- [AutoClip FAQ](https://github.com/zhouxiaoka/autoclip/blob/main/docs/FAQ.en.md)
- [PeakCut repository](https://github.com/haziqahmedqasmi/PeakCut)
- [PeakCut gaming design](https://github.com/haziqahmedqasmi/PeakCut/blob/main/GAMING.md)
- [PeakCut transcript/ranking prompts](https://github.com/haziqahmedqasmi/PeakCut/blob/main/studio/brain.py)

Repository pages are mutable. Treat this as a dated design survey, not a code audit or authorization to copy code/assets.

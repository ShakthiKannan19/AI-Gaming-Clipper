---
name: ffmpeg-processing
description: Use for audio extraction, video cropping, subtitle rendering, encoding and media verification.
---

# FFmpeg Processing

- Follow AGENTS.md and technical design.
- Use safe subprocess arguments.
- Preserve original media.
- Extract mono 16 kHz PCM WAV audio.
- Process long videos in sequential chunks.
- Preserve absolute timestamps.
- Validate outputs using FFprobe.
- Export 1080x1920 H.264/AAC MP4 clips.
- Preserve important gameplay and facecam regions.
- Keep captions outside the top 15% and bottom 20%.
- Bound subprocess output and enforce timeouts.
- Clean up only job-owned temporary files.

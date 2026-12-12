# Environment verification report

Verified 2026-12-11 in the project root. Read-only checks only; no installation, model download or media download occurred.

| Check | Observed result |
|---|---|
| Working directory | `/run/media/shakthi/MY LIFE/Project/AI Gaming Clipper` |
| OS | Fedora Linux 45 KDE Plasma Edition (`/etc/os-release`) |
| CPU | Intel Core i5-1235U, 12 logical CPUs (`lscpu`) |
| RAM/swap | 7.4 GiB RAM, 7.4 GiB swap (`free -h`); available RAM varied around 3.8 GiB during check |
| Disk | Project mount reports 149G total, 20G used, 129G available (`df -h .`) |
| Filesystem | `stat -f` reports `fuse`; mount source `/dev/nvme0n1p4` and user reports fuseblk. Exact FUSE subtype was not exposed by this check. Directory mode `drwxrwxrwx`, owner/group `shakthi`; actual writes inside project succeeded for planning docs. |
| Python/venv | Python 3.12.16; interpreter `$HOME/.venvs/ai-gaming-clipper/bin/python`; `sys.prefix != sys.base_prefix` confirms venv; base interpreter `/usr`. No pip module, which is expected for this uv-created environment. |
| Installed Python packages | `uv pip list --python ...` succeeded after setting `UV_CACHE_DIR=/tmp/ai-gaming-clipper-uv-cache`; output showed no third-party packages. Initial default-cache attempt failed because `$HOME/.cache/uv` was read-only. |
| FFmpeg | 9.0.3; build configuration includes `--enable-libass` and `--enable-libx264`. Filter list includes `subtitles`, `ass`, `crop`, `cropdetect`, `astats`, `silencedetect`, and `volumedetect`. |
| yt-dlp | `/usr/bin/yt-dlp`, version 2026.10.21 |
| JavaScript runtime | `/usr/bin/node` available. Deno and Bun were not separately verified; Node is sufficient for runtime availability. |
| Git | `git --version` reports 2.56.1, but project `.git` is an empty read-only directory and Git reports this is not a repository. No branch/status available. |
| Codex CLI | `/home/shakthi/.local/bin/codex`, version `codex-cli 0.177.1`; shell emitted a warning that PATH aliases could not be created because filesystem is read-only. |

## Compatibility summary
The OS, CPU, Python, FFmpeg subtitle/render capabilities, yt-dlp, Node, disk and venv are adequate for planning and a CPU-first prototype. Hardware is suitable for sequential processing, but 8-hour performance and Faster Whisper Tamil/Tanglish quality remain unmeasured. Current venv is empty, so runtime Python dependencies (including Faster Whisper and its model) are missing. GPU acceleration is not assumed. `.git` needs to be initialized/repaired separately if version control is expected; preserve the existing directory until diagnosed.

## Evidence limits
No source media was present to test codecs, fonts, ASR quality, runtime, RSS or disk peak. FUSE mount subtype and permission behavior outside this directory were not checked. No credentials or secrets were read.

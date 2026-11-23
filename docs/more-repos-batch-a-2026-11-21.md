# More repos, batch A (2026-11-21)

Candidates only. **Nothing here is installed, cloned or run.** Checked 2026-11-21 via the GitHub API (stars, license, pushed, archived), README/doc fetches, and the PyPI JSON API (wheel platforms). Scope: Pi performance/reliability, Python backend, monitoring/ops/backups, dev efficiency. Voice, study, research flows and UI fun are covered elsewhere. Nothing already in `useful-repos-2026-11-20.md` or the exclusion list is repeated.

Verdicts: USE NOW = low risk, clear win. TRY = worth a short trial. LATER = needs hardware or a bigger change.

Caveat on evidence: the GitHub API hit its anonymous rate limit mid-run, so a few "Runs on" cells cite a doc page or PyPI wheel list instead of a README line. Where the README itself does not say Pi/ARM64, the cell says so.

Stars are from 2026-11-21 (approximate).

## 1. Pi performance and reliability

| Repo | What it does | Plugs into Pi Hub | Runs on + evidence | Install effort | Stars | License | Verdict |
|---|---|---|---|---|---|---|---|
| [azlux/log2ram](https://github.com/azlux/log2ram) | Mounts `/var/log` in RAM and syncs to disk daily and on shutdown, so logs stop hammering the SD card. | Pi OS itself: covers `journald`, `pi/app.py` and `brain-llm.service` logs. Add a line to `pi/install.sh`; `pi/doctor.sh` can check `systemctl is-active log2ram`. | **Pi.** README: "Useful for Raspberry Pi... extend [SD card] life". Has a Debian 13 Trixie pin step (README, Installation). pushed 2026-02-24 (9 months, inside the window). Logs are lost on power cut, which is the tradeoff. | apt repo: add key + source list, then `sudo apt install log2ram` (3 commands) | 3.2k | MIT | **USE NOW** |
| [ecdye/zram-config](https://github.com/ecdye/zram-config) | zram swap plus zram/OverlayFS-backed directories (e.g. `/var/log`), to reduce SD wear. Config in `/etc/ztab`. | Pi OS; gives `llama-server` (3B model, about 2 GB) compressed swap headroom on a 4 GB Pi. Pick this OR log2ram for logs, not both on `/var/log`. | **Pi.** README: "primarily developed and tested against Raspberry Pi OS." Does not name Bookworm/Trixie or ARM. pushed 2026-06-24. | `gh` release download, then `sudo ./zram-config/install.bash` | 561 | MIT | LATER (only if memory gets tight; 8 GB Pi probably does not need it) |
| [ikawrakow/ik_llama.cpp](https://github.com/ikawrakow/ik_llama.cpp) | llama.cpp fork focused on CPU speed (IQK quants, repacking). Still ships `llama-server` with an OpenAI-style API. | Drop-in for `brain-llm.service` (`llama-server` on 127.0.0.1:8080). Try on a copy of the service, same Qwen2.5 GGUF. | **Pi (untested) / PC.** README: CPU backends "`AVX2` or better, `ARM_NEON` or better"; Windows build guide `docs/build.md`. Raspberry Pi is **not** mentioned. pushed 2026-11-21. Must be compiled from source. | `cmake -B build && cmake --build build -j4` (about 20 min on a Pi 5) | 3.4k | MIT | TRY (benchmark tokens/s vs mainline before adopting) |
| [mostlygeek/llama-swap](https://github.com/mostlygeek/llama-swap) | Go proxy in front of `llama-server`: loads models on demand, unloads after idle `ttl`, one OpenAI endpoint. | Pi: one endpoint serving both Qwen 1.5B (fast replies) and 3B (tool use), freeing RAM when idle. PC: same for LearnHarness / Coding realm local models. | **PC for sure; Pi probable.** README: "Binaries are available... for Linux, Mac, Windows and FreeBSD"; source build lists "Linux (arm64 + amd64)". Does not name Pi. pushed 2026-11-20. | Download release binary + one YAML file | 6.3k | MIT | TRY |
| [hailo-ai/hailo-apps](https://github.com/hailo-ai/hailo-apps) | Hailo's maintained example apps, incl. "LLM, VLM, and speech applications on Hailo-10H". | Future offload of `brain-llm` to an AI HAT on the Pi. | **Pi 5**, README lists "Raspberry Pi 5, Ubuntu (x86_64), and Windows 10/11"; accelerators Hailo-8/8L/10H. Needs a Hailo-10H board (extra hardware, not free); Pi OS version not stated. | Hardware purchase plus Hailo's install guide (several steps) | n/a (not fetched; API was rate-limited) | MIT | LATER (hardware-gated) |

## 2. Python backend efficiency

| Repo | What it does | Plugs into Pi Hub | Runs on + evidence | Install effort | Stars | License | Verdict |
|---|---|---|---|---|---|---|---|
| [benbjohnson/litestream](https://github.com/benbjohnson/litestream) | Streams SQLite WAL changes to a local path or cloud, point-in-time restore. Runs as a sidecar service. | `memory.db` (WAL mode already on). Replicate to a USB stick path (`file://`) and/or the PC over Tailscale; adds to `backups/` daily copy. | **Pi.** litestream.io release/issue evidence: `litestream-v0.5.5-linux-arm64.tar.gz` on Debian Bookworm, `rpt-rpi-2712` (Pi 5 kernel). Docs show "Replicating to a Local File Path". Windows binary exists but "NOT an officially supported platform" (release notes), so run it on the Pi only. pushed 2026-11-20. | Download arm64 tarball, write `/etc/litestream.yml`, enable systemd unit | 14.7k | Apache-2.0 | **USE NOW** |
| [ijl/orjson](https://github.com/ijl/orjson) | Fast JSON dumps/loads (Rust). `json_dumps=` hook in aiohttp `json_response`. | `pi/app.py` and `hub/` JSON endpoints, `hub/code_runs.jsonl` and `task_runs.jsonl` writers. | **Pi and PC.** README: "aarch64/arm64... wheels for Linux" and "aarch64 wheels for Windows"; PyPI 3.13.0 has Linux aarch64 and Windows wheels. pushed 2026-10-07. Note: returns bytes, not str. | `pip install orjson` | 8.3k | Apache-2.0 / MIT | USE NOW (small win; measure first) |
| [MagicStack/uvloop](https://github.com/MagicStack/uvloop) | Drop-in asyncio event loop, README claims "2-4x faster". | Pi only: call `uvloop.install()` before `web.run_app` in `pi/app.py`. | **Pi only.** PyPI 0.23.0 has Linux aarch64 wheels and **no Windows wheel**; README does not mention Windows, so guard with a try/except import so the PC `hub/` keeps working. pushed 2026-11-20. | `pip install uvloop` | 11.9k | Apache-2.0 / MIT | TRY |
| [aio-libs/aiojobs](https://github.com/aio-libs/aiojobs) | In-process background job scheduler for asyncio, with an aiohttp integration (`from aiojobs.aiohttp import setup, spawn`). No Redis. | Fire-and-forget work in `pi/app.py` (backups, connector polls, brain warm-up) with limits and clean shutdown. | **Pi and PC** (pure Python wheel on PyPI, 1.4.0). README: "Integration with aiohttp.web". pushed 2026-11-16. | `pip install aiojobs` | 0.9k | Apache-2.0 | TRY |
| [simonw/sqlite-utils](https://github.com/simonw/sqlite-utils) | Python library and CLI for SQLite: enable FTS5, create indexes, bulk-insert, transform tables, inspect. | `memory.db` search and maintenance scripts; CLI for poking the DB during debugging (`sqlite-utils tables memory.db --counts`). | **Pi and PC** (pure Python wheel, PyPI 4.2.1). README: `pip install sqlite-utils`. pushed 2026-11-12. | `pip install sqlite-utils` | 2.2k | Apache-2.0 | USE NOW (dev tool; add FTS only where needed) |
| [benfred/py-spy](https://github.com/benfred/py-spy) | Sampling profiler: attach to a running Python process, no code change, flame graph output. | Find why `pi/app.py` is slow on the Pi without restarting it; profile `hub/hub.py` on the PC. | **Pi and PC.** README: "works on Linux, OSX, Windows and FreeBSD"; PyPI 0.4.4 has aarch64 Linux and Windows wheels. May need `sudo`/ptrace permission on the Pi. pushed 2026-11-20. | `pip install py-spy` | 15.7k | MIT | **USE NOW** |

## 3. Monitoring, ops and backups

| Repo | What it does | Plugs into Pi Hub | Runs on + evidence | Install effort | Stars | License | Verdict |
|---|---|---|---|---|---|---|---|
| [henrygd/beszel](https://github.com/henrygd/beszel) | Lightweight hub (PocketBase dashboard) plus tiny Go agent per machine: CPU, RAM, disk, temp, docker, alerts, history. | The 2-machine setup: Pi agent and PC agent report to one dashboard over Tailscale; alerts on temperature, disk, memory. Complements the header temp/under-voltage warnings. | **Pi and PC.** beszel.dev Agent Installation: single binary, maps `aarch64` to `arm64`; Windows via Scoop/WinGet. Raspberry Pi is not named. README is thin on OS list. pushed 2026-11-20 (v0.21.2). | Docker or one install script per agent (`curl ... \| sh`; read it first) | 27.5k | MIT | **USE NOW** |
| [louislam/uptime-kuma](https://github.com/louislam/uptime-kuma) | Self-hosted uptime monitor with notifications (HTTP/TCP/ping/push). | Watch `pi:8800`, the PC hub `:8794`, LearnHarness `:3000`, Tailscale reachability, and `llama-server`. Push monitor can be hit from `pi/doctor.sh` or a flow. | **PC (best) / Pi (via Docker).** README: Windows 10 x64 and Debian/Ubuntu/etc listed, Node >= 20.4; ARM/Pi not named in README, but Docker Hub shows `linux/arm64` images (louislam/uptime-kuma 2.x). Heavy for a Pi (about 560 MB image), so run it on the PC and have it watch the Pi. pushed 2026-11-21. | `docker run` or `npm run setup` + pm2 | 94.7k | MIT | TRY (Beszel may cover most of it; this is for "is it up" checks and phone alerts) |
| [restic/restic](https://github.com/restic/restic) | Encrypted, deduplicated backups to local disk, SFTP, S3 and more. | Nightly backup of `memory.db` snapshots, `pi/brain/`, config and `backups/` from the Pi to the PC (SFTP over Tailscale) or USB. Pair with litestream for the live DB. | **Pi and PC.** README: "Linux, macOS, Windows" and installation docs; Go binary, arm64 builds are standard releases (not stated in README). pushed 2026-11-21. | `apt install restic` or release binary | 37.3k | BSD-2-Clause | TRY |

## 4. Dev efficiency and Coding realm

| Repo | What it does | Plugs into Pi Hub | Runs on + evidence | Install effort | Stars | License | Verdict |
|---|---|---|---|---|---|---|---|
| [astral-sh/ruff](https://github.com/astral-sh/ruff) | Very fast Python linter and formatter. | Whole repo (`pi/`, `hub/`, `tests/`); catches unused imports and unawaited coroutines in aiohttp handlers. | **PC (Windows) and Pi.** README: `pip install ruff`; docs give a Windows installer; PyPI 0.17.6 has Windows and Linux aarch64 wheels. pushed 2026-11-21. | `pip install ruff` then `ruff check` | 51.3k | MIT | **USE NOW** |
| [pre-commit/pre-commit](https://github.com/pre-commit/pre-commit) | Git hook runner (ruff, trailing whitespace, secrets check, run unit tests). | Repo root: `.pre-commit-config.yaml` running ruff plus `unittest`. Only helps if the project is a git repo. | **PC.** Pure Python wheel (PyPI 4.7.0). pushed 2026-11-09. | `pip install pre-commit && pre-commit install` | 15.7k | MIT | USE NOW |
| [microsoft/playwright-python](https://github.com/microsoft/playwright-python) | Browser automation with a Python API; screenshots, DOM assertions. | Screenshot-test the 1280x720 kiosk UI against an aiohttp `TestServer` (same as existing tests): catch layout breaks in `hub.js`, `hub-realms.js`, `hub-x.js`. (playwright-mcp is on the do-not list; this is the plain Python library.) | **PC (Windows) for tests; Linux arm64 wheel also exists.** README table: Chromium on Linux, macOS, Windows; PyPI 1.65.2 has Windows and Linux aarch64 wheels. Downloads its own Chromium. Keep it off the Pi. pushed 2026-11-20. | `pip install playwright && playwright install chromium` | 15.1k | Apache-2.0 | **USE NOW** |
| [aio-libs/aiohttp-devtools](https://github.com/aio-libs/aiohttp-devtools) | `adev runserver`: auto-restart on file change plus browser livereload for aiohttp apps. | Edit-and-refresh loop for `pi/app.py` and `pi/ui/*.js` on the PC. | **PC.** Pure Python wheel (PyPI 1.1.2). README: `adev runserver <app-path>`; the app needs `if __name__ == '__main__': web.run_app(app)` guard (it imports the file). pushed 2026-11-21. | `pip install aiohttp-devtools` | 0.3k | MIT | TRY |
| [ccusage/ccusage](https://github.com/ccusage/ccusage) | Reads local Claude Code and Codex CLI usage data into daily/weekly/session cost and token reports. (Old URL `ryoppippi/ccusage` redirects.) | Coding realm: show token spend per repo/run next to `hub/code_runs.jsonl`; helps with the Codex free-plan limit noted in README. | **PC.** README: "ccusage claude daily", "ccusage codex daily"; run with `npx ccusage@latest` (needs Node). Windows not mentioned in README; Node tool, so expected to work. pushed 2026-11-21. | `npx ccusage@latest claude daily` | 19.5k | MIT | TRY |

## Dropped

| Repo | Reason |
|---|---|
| [billw2/rpi-clone](https://github.com/billw2/rpi-clone) | Last push 2024-03-21, outside the 12-month window. |
| [hailo-ai/hailo-rpi5-examples](https://github.com/hailo-ai/hailo-rpi5-examples) | README says it is outdated and points to hailo-apps; vision examples only, no LLM, and Hailo-10H is not mentioned. Replaced by hailo-apps (LATER). |
| [TwiN/gatus](https://github.com/TwiN/gatus) | Healthy (12.9k stars, Apache-2.0, pushed 2026-11-19) but redundant with Uptime Kuma and Beszel; README text I could fetch did not state Pi/Windows support. |
| [plasma-umass/scalene](https://github.com/plasma-umass/scalene) | Redundant with py-spy for this project; heavier install and an in-process profiler. Fine (Apache-2.0, pushed 2026-11-16) if memory profiling is needed later. |
| [aio-libs/aiocache](https://github.com/aio-libs/aiocache) | Works (BSD-3-Clause, pushed 2026-06-28), but the README gives no aiohttp integration; a plain dict with a TTL in `pi/app.py` is enough. |
| [coleifer/huey](https://github.com/coleifer/huey) | Has SQLite storage and no Redis, but it needs a separate consumer process, which does not fit a single-process aiohttp app; aiojobs fits better. |

## Short list if you only do five things

1. litestream (live DB replication), 2. log2ram (SD wear), 3. Beszel (monitor both machines), 4. playwright-python + ruff (UI screenshot tests and linting), 5. py-spy (profile before optimising).

## Licensing notes

No GPL or AGPL repos in this batch. All are MIT, BSD or Apache-2.0. Uptime Kuma, Beszel, litestream, restic and llama-swap are run as separate services, not copied.

## Known gaps

- Pi 5 support is documented for litestream (issue report on Bookworm, Pi 5 kernel), log2ram, zram-config and hailo-apps. For Beszel, restic, llama-swap, ik_llama.cpp and Uptime Kuma, arm64 evidence is a release/doc/PyPI/Docker mention, not a Pi-specific README line.
- Star counts for hailo-apps and Uptime Kuma Docker size were not re-fetched after the API rate limit.

## Adopted 2026-11-21

Nothing from this file yet: these install on the Pi's system or are developer tools. See the same heading in `more-repos-batch-b-2026-11-21.md` for what was added and why the rest waits.

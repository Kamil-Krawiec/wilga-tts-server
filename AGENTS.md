# AGENTS.md

Instructions for anyone (human or AI agent) working on this repo.

## Project

`wilga-tts-server`: self-hosted TTS server with Wilga voices (PL/EN, CPU, offline after first model download). One engine, two protocols: OpenAI Speech API (`/v1/audio/speech`) and MCP (`/mcp`, Streamable HTTP). Unofficial community project; never call it "official".

## Commands

```sh
uv sync                          # install deps (incl. dev); mp3/opus and their tests need ffmpeg on PATH
uv run pytest                    # tests (all layers)
uv run pytest -m "not integration"  # unit and stubbed tests only
uv run pytest -m integration     # real Wilga (downloads models on first run)
docker build -t wilga-tts-server:smoke . && WILGA_IMAGE=wilga-tts-server:smoke uv run pytest -m image  # image smoke test
uv run --no-project --python 3.14 --with pytest pytest tests/test_wilga_*.py  # plugin tests on another Python (CI: 3.13, 3.14, 3.15)
uv run ruff check .              # lint
uv run ruff format .             # format (CI uses --check)
uv run python -m wilga_tts_server  # run the HTTP server on HOST:PORT (default 127.0.0.1:8000; no key needed there without API_KEY)
uv run wilga-tts-server --stdio  # MCP over stdio
uv run scripts/bench.py --quick  # benchmark, by hand only (see docs/benchmarks.md)
```

## Scope

In: `POST /v1/audio/speech`, `GET /v1/audio/voices`, `GET /v1/models`, public `GET /healthz` and `GET /playground` (one static page, no external resources), MCP over Streamable HTTP and stdio (`--stdio`), the PyPI package (`uvx wilga-tts-server`), MCP tools `speak`, `speak_dialogue` (several voices into one file with `.srt` subtitles) and `list_voices`, and the MCP prompt `podcast`; the voice narrator for coding agents (`wilga-say` and the Claude Code plugin in `plugin/`), including Live Voice (beta): the `wilga_say` MCP tool switched on per conversation, one local receiver on a private Unix socket, started in the background by `/wilga:test` or `/wilga:on`, with a private server and stopped when idle (no login item), `wilga-setup` (also `wilga uninstall`) and `wilga-ssh`, which carries text (never audio models) from a remote machine over an OpenSSH Unix socket forward, in a terminal or, with two lines the user accepts in `~/.ssh/config`, for as long as their ssh connection; sound tags such as `[śmiech]` that insert recorded sounds for the voice `nela`; optional `VOICE_ALIASES` (OpenAI voice name to Wilga voice); formats `wav`, `pcm` (native), `mp3`, `opus` (ffmpeg pipe); Polish and English Wilga voices; weights downloaded on first start, offline afterwards.

Out (do not add without an issue and agreement): STT, Realtime API, WebSocket, Wyoming / Home Assistant, other TTS backends, `aac`/`flac`, per-client rate limiting, voice mapping beyond `VOICE_ALIASES`, file download links for MCP output.

Design constraints: only `synthesis.py` touches Wilga; the synthesis semaphore covers a single sentence so requests interleave; the queue is bounded (overflow returns 503 with `Retry-After`); input is capped by `MAX_INPUT_CHARS`; auth is a single `API_KEY` (Bearer) and fails closed, except with no key on a loopback address (then a loopback `Host` is required); the container runs as a non-root user.

## Layout (src/wilga_tts_server/)

| Module | Role |
|---|---|
| `config.py` | Environment variables and validation |
| `synthesis.py` | The only module touching Wilga: model loading, sentence split, silence trimming, semaphore, queue, wav/pcm encoding, ffmpeg pipe, dialogue assembly and subtitles |
| `sounds.py` | Sound tags and the clips in `sounds/` they insert |
| `api.py` | FastAPI app, auth middleware (keyless on loopback), OpenAI endpoints (voice selection from `voice`, `model` and `VOICE_ALIASES`), `/playground` |
| `playground.html` | The playground page: one self-contained file, no CDN |
| `mcp_server.py` | MCP tools `speak`, `speak_dialogue` and `list_voices` and the prompt `podcast`, mounted at `/mcp`, calls `synthesis.py` |
| `__main__.py` | The `wilga-tts-server` command: HTTP start, `--sd-activate` and `--stdio` |

Outside `src/`: `plugin/` (Claude Code plugin; `wilga-say`, `wilga-setup` and `wilga-ssh` are stdlib-only scripts that must keep working on Python 3.9; `wilga-say` never blocks the agent, and its receiver listens only on a private Unix socket, never TCP), `scripts/bench.py`, `docs/`, `tests/`.

Create modules only when a change needs them.

## Rules

- KISS and YAGNI. Check "Scope" above before adding a feature.
- Python 3.12, `uv`, ruff clean. Add dependencies only when the step needs them.
- Never log request text. Never write outside `OUTPUT_DIR`. Auth is fail-closed.
- **Every PR passes all three test layers**: unit with stubbed Wilga, API/MCP with stub, integration with real Wilga. Put the result in the PR description. Layers not built yet are skipped; say so.
- **A PR touching synthesis, concurrency, encoding or dependencies also runs `scripts/bench.py --quick`** and pastes the result together with the hardware (CPU, cores, RAM, OS, arch).
- **Never present claimed performance as measured.** Keep creator-claimed and our-measured numbers separate.
- Do not use the word "official" for this project. Image and model are non-commercial only (see [NOTICE.md](NOTICE.md)).
- Keep personal or machine-specific config out of git: use `CLAUDE.local.md`, `AGENTS.local.md`, `.claude/settings.local.json` (all git-ignored).
- Work in small PRs from a branch; open as Draft, mark Ready when CI is green.

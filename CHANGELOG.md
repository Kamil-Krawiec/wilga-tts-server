# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-17

First release.

### Added

- OpenAI-compatible speech API: `POST /v1/audio/speech` (alias `/audio/speech`), `GET /v1/audio/voices`, `GET /v1/models` and `GET /v1/audio/models`, with audio streamed sentence by sentence as `wav`, `pcm`, `mp3` or `opus`.
- MCP server `wilga-tts` at `/mcp` (Streamable HTTP) with the tools `speak` and `list_voices`; audio saved to `OUTPUT_DIR`, returned inline, or both (`MCP_AUDIO_MODE`), with optional retention.
- All Polish and English Wilga voices (`wilga` 0.3), on CPU, offline after the first model download.
- Single Bearer key (`API_KEY`), fail-closed; `Origin` check on `/mcp`; public `GET /healthz`.
- Bounded load: one sentence synthesized at a time by default, a bounded queue answering 503 with `Retry-After`, and `MAX_INPUT_CHARS`.
- Docker image for amd64 and arm64, running as uid 1000, published to Docker Hub (`kamilkrawiec/wilga-tts-server`) and GHCR (`ghcr.io/kamil-krawiec/wilga-tts-server`); compose file bound to `127.0.0.1`; Podman Quadlet and systemd socket units.
- Benchmark script `scripts/bench.py` and measured results on two machines in `docs/benchmarks.md`.
- Voice samples in `docs/samples/`.

[0.1.0]: https://github.com/Kamil-Krawiec/wilga-tts-server/releases/tag/v0.1.0

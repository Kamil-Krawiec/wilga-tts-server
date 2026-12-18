# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.1] - 2026-12-18

### Added

- `VOICE_ALIASES` (off by default): `openai_name=wilga_voice` pairs such as `alloy=marta,onyx=tomasz`, so that clients which only offer OpenAI's voice names can choose a Wilga voice. HTTP API only. The server refuses to start when a name is not an OpenAI voice name, a voice is not one of the loaded languages, or the syntax is wrong.
- Docs site at <https://kamil-krawiec.github.io/wilga-tts-server/>, built from `docs/` with MkDocs Material and deployed from `master`. Its Listen page has players for every voice, a Polish technical text (the pronunciation audit) and Wilga next to Piper on the same paragraph.
- A release now also fills the Docker Hub page: a short description and an overview from `docs/dockerhub.md`.

### Changed

- `POST /v1/audio/speech` with `"model": "wilga"` and no `voice` speaks `DEFAULT_VOICE` instead of answering 404. A voice name as `model` without `voice` (what Open WebUI sends) and an OpenAI name as `voice` work as before; any other unknown voice is still 404.
- Behaviour change: the default Polish voice is `marta` instead of `dorota`. A request that names no voice (`"model": "wilga"` only, MCP `speak` without `voice`) or an OpenAI voice such as `alloy` without an alias now gets `marta`; `list_voices` reports it as the default. The English default stays `emma`. Set `DEFAULT_VOICE=dorota` to keep the old voice.
- The `podcast` prompt makes `marta` the Polish host (with `tomasz`). The Polish podcast sample is re-rendered with `marta` and `tomasz`; its intro now says "Tu Marta i Tomasz".
- The `podcast` prompt asks for a script of a range of characters (minutes × rate, from 5% below to 10% above, never past `MAX_DIALOGUE_CHARS`) instead of only an upper bound, because agents wrote episodes 12 to 17% shorter than asked. Polish is calibrated for `marta` and `tomasz` at 1030 characters per minute (the earlier 950 was measured with `dorota`); English stays at 1050.
- Faster default tempo. Each sentence is cut down to 0.02 s of silence before and after its sound (Wilga pads it with up to about 0.25 s; only audio below -60 dBFS is cut, so quiet word endings stay), in every path: the HTTP stream, MCP `speak`, `speak_dialogue` and so `wilga-say`. Subtitle cues follow the trimmed audio.
- Sentences are 0.15 s apart: `sentence_gap` defaults to 0.15 instead of 0, and the sentences of a `speak_dialogue` line are joined the same way.
- New `DEFAULT_SPEED` (default 1.1): the speed of every request that does not send one (HTTP `speed` missing or `null`, MCP `speak` and `speak_dialogue` without `speed`). An explicit `speed` is used as given.
- `speak_dialogue` pauses 300 ms between lines by default instead of 500 ms.
- The `podcast` prompt sizes scripts for the faster tempo.
- Voice samples and podcast samples re-rendered with the new defaults.
- The README is a landing page: features, a three-command quick start, the voices and links to the docs site.

## [0.3.0] - 2026-12-18

### Added

- MCP tool `speak_dialogue`: a script in several voices (Polish and English may mix) as one `wav`, `mp3` or `opus` file with `.srt` subtitles, one cue per sentence. Progress is reported after each line. `MAX_DIALOGUE_CHARS` (default 20000) limits the whole script, and its audio is limited to one hour.
- MCP prompt `podcast`: how an agent writes a two-voice podcast script for a narrator from a source, then renders it.
- `docs/podcast.md`, `docs/mcp.md` and `docs/narrator.md`; Polish and English podcast samples.

### Changed

- `mp3` is encoded at a constant 64 kbit/s instead of a variable bitrate, so players show its real length and seek correctly.
- Retention also removes old `wilga-*.srt` files.
- The README is shorter: the full `compose.yaml` and the client setups moved to `docs/`.

## [0.2.0] - 2026-12-17

### Added

- `wilga-say`, a script that speaks a coding agent's summary aloud on your computer, in Polish or English, and a Claude Code plugin (`wilga`) that runs it when Claude Code stops or asks for permission, with `/wilga:mute`. Codex runs it through `notify`.
- `OUTPUT_HOST_DIR`: MCP `speak` answers with the file's path on the host.
- MCP `speak` returns warnings: text cut at `MAX_INPUT_CHARS`, and characters the voice could not read.
- MCP `list_voices` returns a description and a sample link for each voice.

### Changed

- MCP `speak` cuts text over `MAX_INPUT_CHARS` and speaks it, with a warning, instead of failing. The HTTP API still answers 400.
- MCP `speak` returns the absolute path of the saved file, not only its name.
- The compose file mounts `./output` for saved files instead of the `output` volume.
- Shorter, Docker-first README; details moved to `docs/`.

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

[Unreleased]: https://github.com/Kamil-Krawiec/wilga-tts-server/compare/v0.3.1...HEAD
[0.3.1]: https://github.com/Kamil-Krawiec/wilga-tts-server/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/Kamil-Krawiec/wilga-tts-server/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Kamil-Krawiec/wilga-tts-server/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Kamil-Krawiec/wilga-tts-server/releases/tag/v0.1.0

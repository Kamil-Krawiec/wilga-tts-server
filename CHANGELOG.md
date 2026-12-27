# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Beta: sound tags for the voice `nela` ([samples and how they were made](docs/sounds.md)): `[śmiech]`, `[chichot]`, `[westchnienie]` (or `[westchnięcie]`) and `[ulga]` insert short AI-generated sounds (non-commercial) into the speech, each with its own pauses; other voices leave these tags out instead of reading them. `sound_seed` in the speech API and the MCP tools repeats the choice of takes.
- Live Voice beta in the Claude Code plugin, for Claude Desktop, VS Code and the terminal: short spoken answers, discoveries and permission requests in the conversations you choose. [How to install and use it](docs/live-voice.md).
- Voice per conversation: `/wilga:on`, `/wilga:quiet` (only what needs you) and `/wilga:off`. The agent speaks through one MCP tool, `wilga_say`, which stays silent unless the voice is on in that conversation. A command typed inside a longer message does not run and gets a hint.
- Polish or English, as you write, also when you switch in the middle of a conversation. Only `WILGA_LANGUAGE` (`auto`, `pl`, `en`) fixes the language. `WILGA_VOICE` takes one voice, used for its own language, or one for each (`tomasz,james`); Codex and manual `wilga-say` still read everything with a single voice.
- Wilga starts in the background with `/wilga:test`, `/wilga:on` or `/wilga:quiet`, without a terminal or a login item, and stops after 10 minutes without speech. `/wilga:shutdown` stops it at once. `wilga start` runs it in a terminal, and `wilga start --existing` uses your own server.
- Remote SSH: the voice of an agent on a VPS comes to your computer while your SSH connection to it is open. That takes two lines in `~/.ssh/config`, added only with your yes, or `wilga ssh HOST` in a terminal. Only text travels, over a private Unix socket; the VPS needs no model, server or player.
- Installation by prompt: the agent follows `plugin/INSTALL.md`, shows a plan and waits for your yes, on your computer and, over SSH, on your VPS. The same guide updates and uninstalls; `/wilga:setup` follows it too. Everything about SSH is in a second guide, `plugin/INSTALL-SSH.md`, which the agent reads only if you work on a remote machine.
- `/wilga:status` and `/wilga:stop`. `/wilga:test` now also makes one test call of the voice tool, so you can approve it before you turn the voice on, and names more reasons for silence.

### Changed

- Behaviour change: the voice `nela` now speaks faster, at `speed` 1.35 instead of 1.1, also in text without sound tags, when neither the request nor `DEFAULT_SPEED` sets a speed. The other voices stay at 1.1. `DEFAULT_SPEED` is now unset by default; setting it, also to `1.1`, applies it to every voice. `/playground` sends a speed only once you move its slider.
- Behaviour change in the plugin: Claude Code is silent until `/wilga:on`, also in new, resumed and cleared conversations. At the end of a turn it says only the `🔊` line, never a summary of the reply. After an update from v0.4.1 it therefore stops speaking, and tells you so once, until you [install Live Voice](docs/live-voice.md), or [go back to v0.4.1](docs/narrator.md#claude-code). Codex and manual `wilga-say` work as in v0.4.1.
- `/wilga:mute` also cuts a clip that is already playing.
- The server package is version `0.5.0b3` from `v0.5.0-beta.3` on, so such a server no longer calls itself 0.4.1. A beta has no PyPI package or Docker image; 0.4.1 stays the latest stable version.
- Plugin commands may run only their own exact script command instead of any `python3` command.
- The marketplace is `wilga-tts-server` for everybody; `v0.5.0-beta.1` called it `wilga-live-beta`. The installation prompt replaces either. The plugin now has a version, `0.5.0-beta.2`, so Claude Code updates it when that changes and no longer with every commit.

### Fixed

- `wilga-say` no longer reads aloud a `🔊` line from a code block. It speaks the last `🔊` line outside code.
- `/wilga:off` and the end of a conversation also drop the sentences the receiver already had from it, during the first download too, and cut the one that plays. In `v0.5.0-beta.1` they were still spoken ([#26](https://github.com/Kamil-Krawiec/wilga-tts-server/issues/26)). Other conversations keep their queue.

## [0.4.1] - 2026-12-18

### Added

- `/wilga:test` in the Claude Code plugin (`wilga-say --check`): says a test sentence and waits for it, then prints `OK` or why the voice is silent: no server at `WILGA_URL`, a missing or wrong key (401), a refused `Host` (403), a server without `API_KEY` off loopback, busy or loading (503), another program on that port (404), a `WILGA_SPEED` that is not a number, muted, no audio player, a player that fails or hangs, another session speaking (it does not wait for it), or Python older than 3.9.

### Changed

- The Claude Code plugin needs no setup after install. It gives Claude Code the instruction for the `🔊` summary line itself, through a `SessionStart` hook (`wilga-say --context`), in English when `WILGA_VOICE` is an English voice and not while muted, so `CLAUDE.md` needs no snippet; Codex still takes it from `AGENTS.md`. `WILGA_API_KEY` is only needed for a server with an `API_KEY`, such as the Docker image.
- Docs: absolute links in README for PyPI, PyPI badge.

### Fixed

- `wilga-say` sends no `Authorization` header when `WILGA_API_KEY` is not set, instead of an empty `Bearer `.

## [0.4.0] - 2026-12-18

### Added

- `/playground`: a page to try the voices in a browser. Type text, choose a voice and the speed, play the audio, download it as `wilga.wav`, and copy the same request as a `curl` command. `/` redirects to it. It is one self-contained file served by the server, loads nothing from the internet (so it works offline and in Docker) and may connect only to this server. Opening it needs no key; the API key is typed into the page, kept only there and sent only to this server.
- PyPI package `wilga-tts-server` with the command of the same name: `uvx wilga-tts-server` runs the server without Docker. The release workflow publishes it on the same tag as the images, through PyPI trusted publishing.
- `wilga-tts-server --stdio`: the same MCP server (tools `speak`, `speak_dialogue`, `list_voices`, prompt `podcast`) over stdin and stdout, for clients that start the server themselves, such as Claude Desktop and Claude Code. No key, no port; logs go to stderr.
- `HOST`: the address to listen on.

### Changed

- Behaviour change: started directly (`python -m wilga_tts_server`, `wilga-tts-server`, `uvx`), the server listens on `127.0.0.1` instead of `0.0.0.0`. Set `HOST=0.0.0.0` to listen on all interfaces as before. The Docker image sets `HOST=0.0.0.0` itself, so containers are unchanged.
- Without `API_KEY`, a server started by its own command that listens on a loopback address (`127.0.0.1`, `::1`, `localhost`, or a systemd socket on one) needs no key and logs a warning at startup. The app served by another ASGI server always needs the key. It then answers 403 to requests whose `Host` is not `localhost` or a loopback address, so a web page cannot reach it through DNS rebinding. On any other address, the Docker image included, a missing key still means 503.
- Docs: Claude Desktop starts the server with `uvx wilga-tts-server --stdio` instead of going through `mcp-remote`; Claude Code can add it over stdio. `docs/podcast.md` explains timeouts on the first call and in custom clients, and why phonetic spellings end up in the subtitles. One sentence in `docs/api.md` about `DEFAULT_VOICE` no longer contradicts `VOICE_ALIASES`.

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

[Unreleased]: https://github.com/Kamil-Krawiec/wilga-tts-server/compare/v0.4.1...HEAD
[0.4.1]: https://github.com/Kamil-Krawiec/wilga-tts-server/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/Kamil-Krawiec/wilga-tts-server/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/Kamil-Krawiec/wilga-tts-server/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/Kamil-Krawiec/wilga-tts-server/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Kamil-Krawiec/wilga-tts-server/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Kamil-Krawiec/wilga-tts-server/releases/tag/v0.1.0

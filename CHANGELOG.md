# Changelog

All notable changes to this project are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Live Voice beta (v0.5.0-beta.1) in the Claude Code plugin, see `docs/live-voice.md`. `/wilga:on` turns the voice on for one conversation (`/wilga:quiet` for fewer interruptions, `/wilga:off` to stop it); Claude Code can then answer aloud in 1 to 3 short sentences and mention a discovery in one, through the plugin's MCP tool `wilga_say`. A `PreToolUse` hook refuses the tool in conversations that are off. `/wilga:status` and `/wilga:stop` join `/wilga:mute` and `/wilga:test`; `/wilga:test` explains how to remember the approval for this one tool and how to undo it in `/permissions`.
- `wilga-say --listen`: one receiver per computer on a private Unix socket (`~/.wilga/play.sock`, mode 0600, peer UID checked, no TCP). It holds the only copy of the server key, plays one clip at a time from one bounded queue (frames up to 2048 bytes, at most four waiting, priorities, newest update wins, duplicates and bursts dropped, stale clips skipped) and writes only counts to `~/.wilga/status.json`.
- `wilga-setup` (`/wilga:setup local|both|remote`, a plan first, `--apply` after consent) and `wilga start` (the receiver plus a private `uvx wilga-tts-server==0.4.1` or, with `--existing`, a running loopback server). `wilga ssh HOST` forwards a fresh `~/.wilga/sock/live-<8hex>.sock` on the remote account to the receiver with system OpenSSH, without editing `~/.ssh/config`; the remote machine needs no model, server or player.
- Wilga runs in the background when it is needed: `/wilga:on` and `/wilga:quiet` start one shared receiver and a private server, without an open terminal and without a login item. After 15 minutes without speech it stops and frees its memory (while `wilga ssh` is open, only the server stops), and the next sentence of a conversation with the voice on starts it again without being lost. A download or a failed start is explained in the conversation and in `/wilga:status`. `/wilga:shutdown` (`wilga shutdown`) stops it until the user turns a voice on again. `wilga start` in a terminal takes over from the background and runs until Ctrl+C, which now also keeps Wilga off. Nothing starts on a remote machine.
- `wilga uninstall` (`/wilga:setup uninstall` on a VPS): a plan first, changes only with `--apply`. It stops only the receiver and the server of `wilga start`, removes only files it recognises as Wilga's, follows no links, lists what it keeps, and can be repeated after an interruption. Voice models go only with `--models`, through Hugging Face's own `hf cache rm`. It prints the steps left to you: the plugin and its marketplace, the saved approval, Codex or Antigravity and uv's cache.
- `plugin/NOTICE.md`.
- `docs/live-voice.md` describes the installation in the Code tab of Claude Desktop, without a `claude` command in the terminal.
- `wilga_say` fails closed: in Claude Code it speaks only with a one-time grant that the `PreToolUse` hook leaves for that very call (its `tool_use_id`), so with hooks off nothing is said, and after `/clear` the grant follows the new conversation. A client without conversations of its own (Codex, Antigravity) stays silent unless registered with `wilga-say --mcp --every-chat`.
- `/wilga:test` (`wilga-say --test`) can come before `/wilga:on`: besides the test sentence, it lets exactly one `wilga_say` call with a fixed test phrase through in that conversation, so Claude Code can ask for the tool's approval while the voice stays off. `wilga-say --check` (setup, `wilga test`) checks playback only.
- Live Voice speaks the language you write in: Polish with the project's voice, English with `emma`, and it switches in the middle of a conversation. This covers `wilga_say`, the `🔊` line, permission requests and `/wilga:test`. A new `UserPromptSubmit` hook notes only `pl` or `en` for the conversation. `WILGA_LANGUAGE` (`auto`, `pl` or `en`) fixes the language, and `WILGA_VOICE` takes one voice for each language (`tomasz,james`); one voice alone still means its language only. Codex and manual `wilga-say` keep one language, as before.
- A language the server did not load (`LANGUAGES=pl`) is named by `/wilga:test`, `/wilga:status` and the receiver's terminal.
- The receiver names why the server refused (401 key, 403 address, 404 voice, 503 loading), ignores answers that are not WAV audio without stopping its queue, lets `/wilga:test` past the burst limit, and stops its player when it exits.

### Changed

- Behaviour change in the beta plugin: Claude Code stays silent until `/wilga:on`, and new, resumed and cleared conversations start silent. It speaks only through the receiver, not by playing audio itself. At the end of a turn it says only the `🔊` line and no longer falls back to a summary of the reply. Codex and manual `wilga-say` keep the v0.4.1 behaviour.
- Plugin commands are allowed to run only their own exact `wilga-say` command instead of any `python3` command.
- `WILGA_VOICE` set for the receiver picks the voice only for text in that voice's language, so a Polish voice no longer reads English text.
- `/wilga:mute` and `/wilga:stop` also cut a clip that is already playing.
- The beta is installed from the `wilga-live-beta` marketplace at the `v0.5.0-beta.1` tag; the stable plugin stays `wilga@wilga-tts-server`.

### Fixed

- `wilga-say` no longer reads aloud a `🔊` line from a code block (fenced, also when nobody closed it, or indented). It speaks the last `🔊` line outside code.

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

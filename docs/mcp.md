# MCP server

The HTTP examples use `http://127.0.0.1:8000` and assume `API_KEY` is set in your shell. Settings named in `CAPITALS` are environment variables, described in [configuration.md](configuration.md).

The MCP server is called `wilga-tts` and is served over Streamable HTTP at `/mcp`, or over stdio with `wilga-tts-server --stdio`. It shares the engine, the queue and the limits with the HTTP API. Its errors are tool errors, not HTTP status codes: an unknown voice, empty text or a full queue comes back as a tool result with `isError: true` and a message, over a normal HTTP 200. MCP callers should check the tool result.

## Connect

There are two ways. Over **stdio**, the client starts the server itself with `uvx wilga-tts-server --stdio`: no Docker, no port and no key, only [uv](https://docs.astral.sh/uv/) (what else it needs, such as ffmpeg for `mp3`, is in [Without Docker](install.md#without-docker-uvx)). Over **HTTP**, the client connects to a server you run, in Docker or with `uvx wilga-tts-server`. Both serve the same tools and prompt.

Over stdio the server loads the models before it answers the client, which takes a few seconds (3.6 s on our 2-vCPU VPS with the models and uvx's environment already cached). The very first start also downloads the package and the models, which can be longer than a client waits. Run `uvx wilga-tts-server` once in a terminal and stop it with Ctrl+C after `Application startup complete`, so both are cached before you add the server to a client. Files are saved in `output` in the folder the client starts the server from, unless you set `OUTPUT_DIR`.

### Claude Code

Over stdio (Claude Code starts the server; `-e OUTPUT_DIR=…` before the name chooses where files go):

```sh
claude mcp add wilga-tts -- uvx wilga-tts-server --stdio
```

Or to a server you run, over HTTP (leave out `--header` for a `uvx wilga-tts-server` running without a key):

```sh
claude mcp add --transport http wilga-tts http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer $API_KEY"
```

`claude mcp list` should show `wilga-tts … ✔ Connected`. A Claude Code session that was already running does not see a server added later: start a new one (`/mcp` lists the servers it sees). Then ask, for example: *"Use wilga-tts to read this paragraph in Polish with the voice jerzy and save it as intro.mp3."* The tool answers with the path of the saved file: over stdio it is in `output` in your project folder, with the compose file in `output` next to `compose.yaml` (see [Saved files](#saved-files)).

### Claude Desktop

Claude Desktop starts the server over stdio. Add this to `claude_desktop_config.json` (**Settings → Developer → Edit Config**) and restart Claude Desktop:

```json
{
  "mcpServers": {
    "wilga-tts": {
      "command": "uvx",
      "args": ["wilga-tts-server", "--stdio"],
      "env": { "OUTPUT_DIR": "/Users/you/Documents/wilga" }
    }
  }
}
```

Set `OUTPUT_DIR` to a folder of yours (absolute path): Claude Desktop may start the server in a folder you cannot write to (on macOS `/`), where the default `./output` fails. If Claude Desktop reports that it cannot start `uvx`, it does not see your shell's `PATH`: put the full path that `which uvx` prints (on Windows `where uvx`) in `command`.

To use a server you already run (for example in Docker) instead, go through the [`mcp-remote`](https://github.com/punkpeye/mcp-remote) bridge (needs Node.js):

```json
{
  "mcpServers": {
    "wilga-tts": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://127.0.0.1:8000/mcp", "--header", "Authorization:${WILGA_AUTH}"],
      "env": { "WILGA_AUTH": "Bearer <your key>" }
    }
  }
}
```

The header is passed through `env` because spaces inside `args` are mangled on some systems.

### Cursor and other MCP clients

Any client that speaks MCP over Streamable HTTP needs only the URL and a header. For Cursor, in `~/.cursor/mcp.json` (or `.cursor/mcp.json` in a project):

```json
{
  "mcpServers": {
    "wilga-tts": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer <your key>" }
    }
  }
}
```

Clients that run in a web browser need more. Browsers send an `Origin` header, and `/mcp` answers 403 unless that origin is in `ALLOWED_ORIGINS`. That check is not CORS: the server sends no CORS headers, and a browser's preflight request (`OPTIONS` without the key) gets 401. So a browser client on another origin also needs a reverse proxy in front of the server that answers the preflight and adds the CORS headers, or it must be served from the same origin as `/mcp`.

## Tools

- **`speak(text, voice?, speed?, format?, filename?, sound_seed?)`**: speaks `text`. Text over `MAX_INPUT_CHARS` characters is cut there (between words) and spoken, with a warning. `speed` is 0.25 to 4; without it, `DEFAULT_SPEED` if set, else the voice's default: 1.35 for `nela`, 1.1 for the others (see [Speed](configuration.md#speed)). `sound_seed`, an integer, repeats the choice of takes for the [sound tags](../README.md#sounds-polish-voice-nela) of `nela`; without it they are picked at random. `format` is `wav`, `pcm`, `mp3` or `opus`; without it, the extension of `filename` decides, else `wav`. What it returns depends on `MCP_AUDIO_MODE`:
  - `file` (default): saves the audio in `OUTPUT_DIR` and returns JSON with the file's path, duration in seconds, voice, format and warnings, e.g. `{"path": "/home/me/wilga-tts/output/wilga-intro.mp3", "duration_seconds": 4.2, "voice": "jerzy", "format": "mp3", "warnings": []}`. The path is on the host when `OUTPUT_HOST_DIR` is set (as in the compose file), else where the server saved it.
  - `inline`: returns the audio as MCP audio content (base64) and saves nothing. Warnings, if any, come first as JSON text: `{"warnings": [...]}`.
  - `both`: does both.

  Warnings say when the text was cut, and which characters the voice could not read and left out, such as emoji or other scripts (`left out characters the voice cannot read: 🙂 中`). Numbers and the symbols the language's normalizer writes out (`2 + 2`, `50%`, `€`) are read and not reported.
- **`speak_dialogue(lines, pause_ms?, speed?, format?, filename?, sound_seed?)`**: reads a script in several voices, such as a podcast, into one `wav`, `mp3` or `opus` file with `.srt` subtitles next to it. `lines` is `[{"voice", "text", "pause_after_ms"?}]`; the voice sets each line's language. Lines are 300 ms apart unless `pause_ms` or a line's `pause_after_ms` says otherwise, and without `speed` each line is read at the default of its own voice, and `sound_seed` works, as in `speak`. It reports progress after each line and answers with both paths, the duration and the start time of each line. All lines together have at most `MAX_DIALOGUE_CHARS` characters, each at most `MAX_INPUT_CHARS`. Details, limits and render times: [podcast.md](podcast.md).
- **`list_voices()`**: the voices with their language, a short description and a link to a sample, and the default voice.

## Prompts

- **`podcast(source, language?, minutes?)`**: tells the agent how to write a two-voice script about `source` (a file, a folder, a URL or a topic) for a narrator, in `pl` (default) or `en`, about `minutes` long (default 5; it gives the agent a range of 95% to 110% of the characters that take that long to read, never more than `MAX_DIALOGUE_CHARS`), and to render it with `speak_dialogue`. In Claude Code it is the command `/mcp__wilga-tts__podcast` (see [podcast.md](podcast.md#make-one)).

## Saved files

Saved files are named `wilga-<filename>.<format>`, and the subtitles of `speak_dialogue` `wilga-<filename>.srt`. The name is reduced to ASCII letters, digits, `-` and `_`, so it cannot leave `OUTPUT_DIR`, and an existing file is never overwritten (`-2`, `-3`, … is appended, to the audio and its subtitles alike). Without `filename` the name is a timestamp. The compose file mounts `./output` next to it as `OUTPUT_DIR`, so the files appear there. The folder must be writable by the container's uid 1000 (see [Docker Compose](install.md#docker-compose)). With `docker run` and no mount, get a file with `docker cp wilga-tts:/output/wilga-intro.mp3 .`.

Give the server a folder of its own: with `OUTPUT_RETENTION_HOURS` set, cleanup deletes any old file there that matches its naming pattern (such as your own `wilga-family.wav`), not only files the server wrote.

# wilga-tts-server

> Offline Polish and English voices for your apps (OpenAI API) and AI agents (MCP).

A small, self-hosted text-to-speech server with the Polish and English voices of [Wilga](https://huggingface.co/lion-ai/wilga). One engine, two protocols:

- **OpenAI Speech API** (`POST /v1/audio/speech`): works with Open WebUI, n8n, the OpenAI SDK and plain `curl`.
- **MCP** (Streamable HTTP at `/mcp`): tools `speak` and `list_voices` for AI agents such as Claude Code, Claude Desktop and Cursor.

It runs on a CPU, needs no GPU, and works offline once the models (about 50 MB) are downloaded on the first start. Text is synthesized sentence by sentence and the audio is streamed as it is ready, as `wav`, `pcm`, `mp3` or `opus`. Images are built for amd64 and arm64.

> **Non-commercial use only.** Wilga is licensed under CC BY-NC 4.0, so the Docker image, the model weights it downloads and the audio you make with it are for non-commercial use. Our own code is MIT. See [Licenses and attributions](#licenses-and-attributions).

**Status:** no release yet. Until `v0.1.0` is published, build the image yourself (see [Quick start](#quick-start)).

Listen first: [voice samples](docs/samples/README.md).

## Contents

- [Quick start](#quick-start)
- [Connect to…](#connect-to)
- [Voices](#voices)
- [API](#api)
- [MCP tools](#mcp-tools)
- [Configuration](#configuration)
- [Offline and air-gapped use](#offline-and-air-gapped-use)
- [Performance](#performance)
- [Security](#security)
- [Contributing](#contributing)
- [Licenses and attributions](#licenses-and-attributions)

## Quick start

Every request except `GET /healthz` needs the API key as a Bearer token. Create one first, in the shell where you run the commands below (any long random string of letters, digits and `._~+/-` works):

```sh
export API_KEY=$(openssl rand -hex 32)
```

Then start the server in one of three ways.

### Docker Compose

Until the first release is published, build the image under the name the compose file and the examples use:

```sh
docker build -t kamilkrawiec/wilga-tts-server:latest https://github.com/Kamil-Krawiec/wilga-tts-server.git
```

Then, in the same shell:

```sh
mkdir wilga-tts && cd wilga-tts
curl -fsSLO https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/master/compose.yaml
echo "API_KEY=$API_KEY" > .env
docker compose up -d
```

The `.env` file keeps the key for later `docker compose` commands. The compose file publishes the port on `127.0.0.1` only, drops all capabilities and keeps two named volumes: `data` (models) and `output` (files saved by the MCP tool `speak`).

### Docker

With the image built as above, in the same shell:

```sh
docker run -d --name wilga-tts -e API_KEY=$API_KEY -p 127.0.0.1:8000:8000 \
  -v wilga-data:/data -v wilga-output:/output kamilkrawiec/wilga-tts-server
```

The container runs as uid 1000. From the first release on, the image will be published on Docker Hub as `kamilkrawiec/wilga-tts-server` and on GHCR as `ghcr.io/kamil-krawiec/wilga-tts-server`.

### From source with uv

Needs [uv](https://docs.astral.sh/uv/) and, for `mp3` and `opus`, `ffmpeg` on `PATH`. In the same shell:

```sh
git clone https://github.com/Kamil-Krawiec/wilga-tts-server.git
cd wilga-tts-server
uv sync
uv run python -m wilga_tts_server
```

The server runs in the foreground, so send the requests below from a second terminal, after `export API_KEY=` with the same key. Without `DATA_DIR` the models go to the Hugging Face cache (`~/.cache/huggingface/hub`), and MCP files to `./output`.

### First request

The first start downloads the models (about 50 MB). The server accepts connections only once they are loaded, so until then `curl` reports a refused or reset connection. Wait until `/healthz` answers `{"status":"ok"}`, then synthesize:

```sh
until curl -sf http://127.0.0.1:8000/healthz; do sleep 2; done
curl http://127.0.0.1:8000/v1/audio/speech \
  -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \
  -d '{"model": "wilga", "voice": "marta", "input": "Dzień dobry! Spotkanie jest o 14:30."}' \
  -o hello.wav
```

### systemd socket activation

[`systemd/`](systemd/) has a Podman Quadlet unit and a socket unit: systemd listens on `127.0.0.1:8000` and starts the container on the first connection. Installation steps are in the comments at the top of [`wilga-tts.container`](systemd/wilga-tts.container).

## Connect to…

The examples use `http://127.0.0.1:8000` and assume `API_KEY` is set in your shell. Use your server's address if it runs elsewhere.

### Open WebUI

In **Admin Panel → Settings → Audio → Text-to-Speech**:

| Field | Value |
|---|---|
| Text-to-Speech Engine | `OpenAI` |
| API Base URL | `http://127.0.0.1:8000/v1`, or `http://wilga-tts:8000/v1` from another container (below) |
| API Key | your `API_KEY` |
| TTS Voice | a voice from [Voices](#voices), e.g. `dorota` or `marta` |
| TTS Model | `wilga` (any value works) |

Open WebUI asks for the voice list without sending the key, so its voice drop-down offers OpenAI's names. Type a Wilga voice into the field instead. OpenAI names such as `alloy` also work: they all get `DEFAULT_VOICE`.

If Open WebUI runs in Docker, `127.0.0.1` is the container itself. Put both containers on one network and use the service name, for example by adding Open WebUI to the same compose file:

```yaml
  open-webui:
    image: ghcr.io/open-webui/open-webui:main
    ports:
      - "127.0.0.1:3000:8080"
    environment:
      AUDIO_TTS_ENGINE: openai
      AUDIO_TTS_OPENAI_API_BASE_URL: http://wilga-tts:8000/v1
      AUDIO_TTS_OPENAI_API_KEY: ${API_KEY}
      AUDIO_TTS_MODEL: wilga
      AUDIO_TTS_VOICE: dorota
```

These variables only set the initial values; after the first start, change them in the admin panel. Open WebUI splits replies into sentences and sends them one by one, which also covers its voice-call mode.

### OpenAI SDK (Python)

```python
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["API_KEY"])

with client.audio.speech.with_streaming_response.create(
    model="wilga",
    voice="tomasz",
    input="Dzień dobry. To jest test serwera mowy. Każde zdanie przychodzi osobno.",
    response_format="mp3",
) as response:
    response.stream_to_file("speech.mp3")
```

The response is streamed: the first sentence arrives while the rest is still being synthesized. Any OpenAI-compatible client works the same way with base URL `http://127.0.0.1:8000/v1`.

### n8n and other HTTP clients

Use an **HTTP Request** node (or any HTTP client) with:

- Method `POST`, URL `http://127.0.0.1:8000/v1/audio/speech`
- Header `Authorization: Bearer <your key>`
- JSON body `{"model": "wilga", "voice": "dorota", "input": "Dzień dobry.", "response_format": "mp3"}`
- Response format: file (binary)

This is the same request as the `curl` example in [Quick start](#quick-start).

### Claude Code (MCP)

```sh
claude mcp add --transport http wilga-tts http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer $API_KEY"
```

`claude mcp list` should show `wilga-tts … ✔ Connected`. Then ask, for example: *"Use wilga-tts to read this paragraph in Polish with the voice jerzy and save it as intro.mp3."* The file is saved on the server, in `OUTPUT_DIR` (see [MCP tools](#mcp-tools)).

### Claude Desktop (MCP)

Claude Desktop starts local MCP servers from its config file, so it reaches the HTTP endpoint through the [`mcp-remote`](https://github.com/punkpeye/mcp-remote) bridge (needs Node.js). Add this to `claude_desktop_config.json` (**Settings → Developer → Edit Config**) and restart Claude Desktop:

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

### Voice notifications from Claude Code

A [hook](https://code.claude.com/docs/en/hooks) can say something when Claude Code finishes a task. This needs only the HTTP API, not MCP. Put it in `~/.claude/settings.json` and set `WILGA_API_KEY` in the environment Claude Code starts from:

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "curl -sS http://127.0.0.1:8000/v1/audio/speech -H \"Authorization: Bearer $WILGA_API_KEY\" -H 'Content-Type: application/json' -d '{\"model\": \"wilga\", \"voice\": \"zosia\", \"input\": \"Gotowe.\"}' | ffplay -nodisp -autoexit -loglevel quiet -"
          }
        ]
      }
    ]
  }
}
```

`ffplay` comes with ffmpeg. Any player that reads WAV from standard input works too, such as `paplay` or `aplay` on Linux. On macOS without ffmpeg, save an MP3 and play it with `afplay`:

```json
"command": "curl -sS http://127.0.0.1:8000/v1/audio/speech -H \"Authorization: Bearer $WILGA_API_KEY\" -H 'Content-Type: application/json' -d '{\"model\": \"wilga\", \"voice\": \"zosia\", \"input\": \"Gotowe.\", \"response_format\": \"mp3\"}' -o /tmp/wilga-done.mp3 && afplay /tmp/wilga-done.mp3"
```

## Voices

| Voice | Language | Description | Sample |
|---|---|---|---|
| `dorota` (default) | Polish | mature woman | [listen](docs/samples/pl-dorota.mp3) |
| `marta` | Polish | woman, warm | [listen](docs/samples/pl-marta.mp3) |
| `zosia` | Polish | young woman | [listen](docs/samples/pl-zosia.mp3) |
| `nela` | Polish | young woman, melancholic | [listen](docs/samples/pl-nela.mp3) |
| `tomasz` | Polish | man, baritone | [listen](docs/samples/pl-tomasz.mp3) |
| `kuba` | Polish | young man | [listen](docs/samples/pl-kuba.mp3) |
| `jerzy` | Polish | older man | [listen](docs/samples/pl-jerzy.mp3) |
| `emma` (default) | English | woman | [listen](docs/samples/en-emma.mp3) |
| `james` | English | man | [listen](docs/samples/en-james.mp3) |
| `henry` | English | man | [listen](docs/samples/en-henry.mp3) |

Descriptions are from the [Wilga model card](https://huggingface.co/lion-ai/wilga/blob/21dc156d4550354d88b2d47da02da6f18b86a87c/README.md#L124-L137). The language follows from the voice. `DEFAULT_VOICE` (by default `dorota`, the default voice of the first language in `LANGUAGES`) is used when the MCP tool `speak` gets no voice, and for OpenAI voice names such as `alloy` in the HTTP API. An HTTP request without `voice` uses the value of `model` as the voice (see [API](#api)), so always send `voice`. `GET /v1/audio/voices` and the MCP tool `list_voices` list the voices of the loaded languages.

## API

| Endpoint | Description |
|---|---|
| `POST /v1/audio/speech` | Synthesize speech (alias `POST /audio/speech`) |
| `GET /v1/audio/voices` | Voices with their language |
| `GET /v1/models` | One model, `wilga`, in OpenAI's list format |
| `GET /v1/audio/models` | The same model in the format Open WebUI reads |
| `GET /healthz` | `200 {"status":"ok"}` when the server is ready; no key needed. The server accepts connections only after the models are loaded, so retry refused or reset connections until it answers 200 |
| `GET /docs` | Interactive OpenAPI docs (needs the key) |
| `/mcp` | MCP, Streamable HTTP |

Body of `POST /v1/audio/speech`:

| Field | Default | Description |
|---|---|---|
| `model` | required | Ignored, except that it is used as the voice when `voice` is missing |
| `input` | required | Text, at most `MAX_INPUT_CHARS` characters |
| `voice` | the value of `model` | A Wilga voice. OpenAI names (`alloy`, `ash`, `ballad`, `cedar`, `coral`, `echo`, `fable`, `marin`, `nova`, `onyx`, `sage`, `shimmer`, `verse`) get `DEFAULT_VOICE`; other unknown names get 404. Without `voice`, `model` is the voice, so `{"model": "wilga", "input": "Dzień dobry."}` gets 404 and `{"model": "dorota", "input": "Dzień dobry."}` works |
| `response_format` | `wav` | `wav`, `pcm` (16-bit signed little-endian mono), `mp3` or `opus` (in Ogg). `format` is accepted as an alias |
| `speed` | `1.0` | 0.25 to 4; larger is faster |
| `pitch_shift` | `0.0` | -1 to 1, added to the log of the pitch (about 0.058 per semitone) |
| `pitch_range` | `1.0` | 0 to 2, scales pitch movement |
| `sentence_gap` | `0.0` | 0 to 5 seconds of silence between sentences |

Text is synthesized sentence by sentence, and audio is sent as soon as each sentence is ready, so playback can start before the whole text is done. HTTP chunks do not match sentences (an `mp3` or `opus` stream arrives in many small chunks), so play or save the stream as one continuous file. The audio is synthesized as 24 kHz mono; `wav`, `pcm` and `mp3` keep that rate, while Opus decoders usually output 48 kHz. A streamed `wav` has a header with unknown length, which players and ffmpeg accept.

Errors of the HTTP API are JSON `{"detail": "..."}`:

| Status | When |
|---|---|
| 400 | Invalid body, empty or too long `input`, unsupported format (`aac` and `flac` included), value out of range |
| 401 | Missing or wrong key, or more than one `Authorization` header |
| 403 | `/mcp` called with an `Origin` that is not in `ALLOWED_ORIGINS` |
| 404 | Unknown voice |
| 503 | No usable `API_KEY` configured, or the queue is full (then with `Retry-After`) |

## MCP tools

The MCP server is called `wilga-tts`. It shares the engine, the queue and the limits with the HTTP API. Its errors are tool errors, not HTTP status codes: text that is too long, an unknown voice or a full queue comes back as a tool result with `isError: true` and a message, over a normal HTTP 200. MCP callers should check the tool result.

- **`speak(text, voice?, speed?, format?, filename?)`**: speaks `text` (at most `MAX_INPUT_CHARS` characters). `format` is `wav`, `pcm`, `mp3` or `opus`; without it, the extension of `filename` decides, else `wav`. What it returns depends on `MCP_AUDIO_MODE`:
  - `file` (default): saves the audio in `OUTPUT_DIR` and returns JSON with the file name, duration in seconds, voice and format, e.g. `{"path": "wilga-intro.mp3", "duration_seconds": 4.2, "voice": "jerzy", "format": "mp3"}`.
  - `inline`: returns the audio as MCP audio content (base64) and saves nothing.
  - `both`: does both.
- **`list_voices()`**: the voices with their language, and the default voice.

Saved files are named `wilga-<filename>.<format>`. The name is reduced to ASCII letters, digits, `-` and `_`, so it cannot leave `OUTPUT_DIR`, and an existing file is never overwritten (`-2`, `-3`, … is appended). Without `filename` the name is a timestamp. With the compose file the files are in the `output` volume; to get them:

```sh
docker compose cp wilga-tts:/output/wilga-intro.mp3 .
```

To have them in a host folder instead, mount one (writable by uid 1000) in place of the volume, e.g. `./output:/output`. Give the server a folder of its own: with `OUTPUT_RETENTION_HOURS` set, cleanup deletes any old file there that matches its naming pattern (such as your own `wilga-family.wav`), not only files the server wrote.

## Configuration

All settings are environment variables. Invalid values stop the server at startup with a message.

| Variable | Default | Description |
|---|---|---|
| `API_KEY` | none | Bearer key for everything except `GET /healthz`. While it is unset or not a valid token, every protected request gets 503 |
| `PORT` | `8000` | Port to listen on (all interfaces). Not used with `--sd-activate` |
| `DATA_DIR` | Hugging Face cache; `/data` in the image | Where the models are downloaded and cached |
| `LANGUAGES` | `pl,en` | Languages to load, comma-separated: `pl`, `en` or both. Each costs RAM |
| `DEFAULT_VOICE` | default voice of the first language (`dorota`) | Voice for MCP `speak` without a voice and for OpenAI voice names in the HTTP API. Must belong to a loaded language |
| `WILGA_THREADS` | number of CPUs the process may use | ONNX Runtime threads per synthesis |
| `MAX_CONCURRENT_SYNTHESIS` | `1` | Sentences synthesized at the same time. Requests take turns sentence by sentence |
| `MAX_QUEUE` | `8` | Requests in progress at once (API and MCP together). One more gets 503 with `Retry-After` from the speech API, or a tool error from MCP `speak` |
| `MAX_INPUT_CHARS` | `4096` | Longest `input` (speech API) or `text` (MCP `speak`). Longer gets 400 from the speech API, or a tool error from MCP |
| `OUTPUT_DIR` | `output` (relative to the working directory); `/output` in the image | Where MCP `speak` saves files |
| `OUTPUT_RETENTION_HOURS` | `0` | `0` keeps files forever. Otherwise each save deletes every regular file directly in `OUTPUT_DIR` named `wilga-*` with an audio extension (`.wav`, `.pcm`, `.mp3`, `.opus`) and older than this many hours, whoever wrote it. Subdirectories, symlinks and other names are left alone. Use a directory only for this server |
| `MCP_AUDIO_MODE` | `file` | `file`, `inline` or `both` (see [MCP tools](#mcp-tools)) |
| `ALLOWED_ORIGINS` | none | Comma-separated origins (`scheme://host[:port]`) allowed to call `/mcp` from a browser. Requests without an `Origin` header are always allowed. This is not CORS (see [Cursor and other MCP clients](#cursor-and-other-mcp-clients)) |

The Hugging Face variables also apply, e.g. `HF_HUB_OFFLINE=1` (below) or `HF_HOME` when `DATA_DIR` is not set. Tuning advice for the concurrency settings is in [docs/benchmarks.md](docs/benchmarks.md#default-settings).

## Offline and air-gapped use

After the first start the models are in the data volume, and the server starts without network access. To run on a machine that never goes online:

1. Start the server once on a machine with internet, so the `data` volume (or `DATA_DIR`) holds the models.
2. Copy the volume or directory to the offline machine.
3. Set `HF_HUB_OFFLINE=1`, so the server uses the cache without trying the network.

## Performance

Measured results, with the full hardware of each machine, are in [docs/benchmarks.md](docs/benchmarks.md), kept apart from the numbers the model's creators claim. In short: on both measured machines (a 2-vCPU x86_64 VPS and an Apple M1 Pro laptop), Wilga synthesizes many times faster than real time, at a speed close to Piper's and with less peak RAM. The first audio of a request arrives after its first sentence instead of after the whole text. Under concurrent load, requests share the CPU sentence by sentence, so a short request does not wait for a long one to finish.

## Security

- **One key, fail-closed.** `API_KEY` protects the API, `/docs` and `/mcp`, compared in constant time. Without a usable key the server answers 503 to everything except `/healthz`.
- **Local by default.** The compose file and the systemd socket listen on `127.0.0.1`. To reach the server from other machines, put a reverse proxy with TLS in front of it rather than publishing the port on all interfaces.
- **Browsers.** `/mcp` rejects requests whose `Origin` is not in `ALLOWED_ORIGINS`, which stops web pages (including DNS rebinding) from driving it.
- **Least privilege.** The container runs as uid 1000; the compose file drops all capabilities and sets `no-new-privileges`.
- **Privacy.** Request text is never logged. Error messages do not echo it.
- **Files.** MCP output stays in `OUTPUT_DIR` and never overwrites a file. Retention (off by default) deletes old files by name pattern (`wilga-*` with an audio extension), not by who wrote them, so keep `OUTPUT_DIR` for this server only.
- **Load.** Input length and the number of requests in progress are bounded (`MAX_INPUT_CHARS`, `MAX_QUEUE`).

Please report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md) (commands, layout, rules), and the [Code of Conduct](CODE_OF_CONDUCT.md).

## Licenses and attributions

- **Our code** is released under the [MIT License](LICENSE). It covers only the code in this repository.
- **Wilga**: its code, models and front-end data (the `wilga` package and the weights) are licensed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The datasets it was trained on keep their own licenses (Hi-Fi TTS: CC BY 4.0; MC Speech: CC0), and it includes CMUdict and tables derived from PoliMorf (both BSD-2-Clause); see the model card's [licence and attribution section](https://huggingface.co/lion-ai/wilga/blob/21dc156d4550354d88b2d47da02da6f18b86a87c/README.md#L211-L217). The Docker image and the model weights it downloads are therefore for **non-commercial use only**. This project also treats the audio you generate as non-commercial, including the [samples](docs/samples/README.md) in this repository (CC BY-NC 4.0).
- Wilga's architecture [builds on tiny-voca](https://huggingface.co/lion-ai/wilga/blob/21dc156d4550354d88b2d47da02da6f18b86a87c/README.md#L179-L186) (Apache-2.0).
- Parts of the server are adapted from [piper-tts-http-server](https://github.com/Kamil-Krawiec/piper-tts-http-server) (MIT); the list, with links to the exact lines, is in [NOTICE.md](NOTICE.md).

Details are in [NOTICE.md](NOTICE.md). This is an independent, unofficial community project, not affiliated with or endorsed by the Wilga authors. By [Kod Zero](https://github.com/Kamil-Krawiec).

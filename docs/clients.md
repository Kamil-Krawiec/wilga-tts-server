# Connecting clients

The examples use `http://127.0.0.1:8000` and assume `API_KEY` is set in your shell. Use your server's address if it runs elsewhere.

## Open WebUI

In **Admin Panel → Settings → Audio → Text-to-Speech**:

| Field | Value |
|---|---|
| Text-to-Speech Engine | `OpenAI` |
| API Base URL | `http://127.0.0.1:8000/v1`, or `http://wilga-tts:8000/v1` from another container (below) |
| API Key | your `API_KEY` |
| TTS Voice | a voice from [Voices](../README.md#voices), e.g. `dorota` or `marta` |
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

## OpenAI SDK (Python)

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

## n8n and other HTTP clients

Use an **HTTP Request** node (or any HTTP client) with:

- Method `POST`, URL `http://127.0.0.1:8000/v1/audio/speech`
- Header `Authorization: Bearer <your key>`
- JSON body `{"model": "wilga", "voice": "dorota", "input": "Dzień dobry.", "response_format": "mp3"}`
- Response format: file (binary)

This is the same request as the `curl` example in [First request](install.md#first-request).

## Claude Code (MCP)

```sh
claude mcp add --transport http wilga-tts http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer $API_KEY"
```

`claude mcp list` should show `wilga-tts … ✔ Connected`. Then ask, for example: *"Use wilga-tts to read this paragraph in Polish with the voice jerzy and save it as intro.mp3."* The file is saved on the server, in `OUTPUT_DIR` (see [Saved files](api.md#saved-files)).

## Claude Desktop (MCP)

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

## Cursor and other MCP clients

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

## Voice notifications from Claude Code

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


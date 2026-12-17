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

`claude mcp list` should show `wilga-tts … ✔ Connected`. Then ask, for example: *"Use wilga-tts to read this paragraph in Polish with the voice jerzy and save it as intro.mp3."* The tool answers with the path of the saved file: with the compose file it is in `output` next to `compose.yaml` (see [Saved files](api.md#saved-files)).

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

## Voice summaries from Claude Code and Codex

When a coding agent finishes a task, it can say aloud, in Polish or English, what it did, and Claude Code can also tell you when it needs your permission (*"Potrzebuję Twojej zgody w projekcie shop-api."*, or with an English voice *"I need your permission in the shop-api project."*). This uses the HTTP API, not MCP. The script [`wilga-say`](../plugin/scripts/wilga-say) asks the server for the audio and plays it on your computer, so the server never needs speakers. It needs only Python 3.9 or newer and a player: `afplay` (macOS), `paplay` or `aplay` (Linux), or `ffplay` (comes with ffmpeg). It works on macOS and Linux. Python 3.9 is the floor only for this client script, so it runs on the system `python3` (such as the one macOS ships); the server itself needs Python 3.12.

The script never gets in the agent's way: it returns at once, speaks in the background and stays silent when anything fails, such as the server being down (it gives up after 15 seconds). When several sessions finish at once, they speak one after another. Without `WILGA_VOICE`, each project folder gets its own Polish voice, picked from its name, so parallel agents are easy to tell apart. For English, set `WILGA_VOICE` to `emma`, `james` or `henry`.

### Claude Code

Install the plugin from this repository:

```sh
claude plugin marketplace add Kamil-Krawiec/wilga-tts-server
claude plugin install wilga@wilga-tts-server
```

Give it your key in `~/.claude/settings.json`, next to any other settings there:

```json
{
  "env": { "WILGA_API_KEY": "<your key>" }
}
```

Start a new session. Claude Code then speaks when it stops, and when it asks for a permission. `/wilga:mute` turns the voice off for every session, and on again.

### Codex

Codex calls a `notify` program when a turn ends; it has no event for permission requests, so it only speaks the summary. Download the script:

```sh
mkdir -p ~/.local/bin
curl -fsSL https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/master/plugin/scripts/wilga-say -o ~/.local/bin/wilga-say
```

Then add this line to `~/.codex/config.toml`, at the top, before any `[section]` (a line below a section header belongs to that section). Codex does not expand `~`, so give the full path:

```toml
notify = ["python3", "/home/you/.local/bin/wilga-say"]
```

`wilga-say` reads its settings from the environment Codex runs in, so export `WILGA_API_KEY` in your shell profile. To mute, set `WILGA_MUTE=1` or run `python3 ~/.local/bin/wilga-say --mute` (the same switch as `/wilga:mute`).

### The summary line

The agent writes its own summary: add this to your `CLAUDE.md` (Claude Code) or `AGENTS.md` (Codex), in a project or for all projects (`~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`):

```markdown
## Voice summary

End every final reply with one last line that starts with `🔊 ` and says in Polish, in one or two short sentences, what you did or what you need from me. It is read aloud, so write it for the ear: no code, file paths, links or Markdown.
```

With an English voice, write "in English" instead of "in Polish": the voice reads the line in its own language.

`wilga-say` speaks the last `🔊` line of the reply. A reply without one gets its first sentence read, cut to about 200 characters.

### Settings

All optional, as environment variables:

| Variable | Default | Description |
|---|---|---|
| `WILGA_URL` | `http://127.0.0.1:8000` | The server |
| `WILGA_API_KEY` | none | The server's `API_KEY` |
| `WILGA_VOICE` | one per project | A [voice](../README.md#voices), Polish or English. Without it, one of the seven Polish voices, the same every time for a project folder name |
| `WILGA_SPEED` | the server's | Speech speed, as `speed` in the [speech request](api.md#speech-request) |
| `WILGA_EVENTS` | `stop,notification` | What to speak: `stop` (the summary), `notification` (permission requests, Claude Code only) |
| `WILGA_MUTE` | none | `1` keeps it silent |

To try it by hand: `WILGA_API_KEY=<your key> python3 wilga-say "Dzień dobry."`, or in English `WILGA_VOICE=emma WILGA_API_KEY=<your key> python3 wilga-say "Good morning."`.

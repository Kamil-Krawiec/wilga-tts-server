# Connecting clients

Apps that speak the OpenAI Speech API. The examples use `http://127.0.0.1:8000` and assume `API_KEY` is set in your shell. Use your server's address if it runs elsewhere. MCP clients (Claude Code, Claude Desktop, Cursor) are in [mcp.md](mcp.md), voice summaries from coding agents in [narrator.md](narrator.md).

## Open WebUI

In **Admin Panel → Settings → Audio → Text-to-Speech**:

| Field | Value |
|---|---|
| Text-to-Speech Engine | `OpenAI` |
| API Base URL | `http://127.0.0.1:8000/v1`, or `http://wilga-tts:8000/v1` from another container (below) |
| API Key | your `API_KEY` |
| TTS Voice | a voice from [Voices](../README.md#voices), e.g. `marta` or `dorota` |
| TTS Model | `wilga` (with a voice set, any value works) |

Open WebUI asks for the voice list without sending the key, so its voice drop-down offers OpenAI's names. Type a Wilga voice into the field instead. OpenAI names such as `alloy` also work: they all get `DEFAULT_VOICE`, unless you map them to Wilga voices with [`VOICE_ALIASES`](configuration.md), e.g. `alloy=marta,onyx=tomasz`.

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
      AUDIO_TTS_VOICE: marta
```

These variables only set the initial values; after the first start, change them in the admin panel. Open WebUI splits replies into sentences and sends them one by one, which also covers its voice-call mode. It sends no `speed`, so the server's default applies (`DEFAULT_SPEED` if set, else 1.1, and 1.35 for `nela`); its own playback speed setting speeds the audio up further in the browser.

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
- JSON body `{"model": "wilga", "voice": "marta", "input": "Dzień dobry.", "response_format": "mp3"}`
- Response format: file (binary)

This is the same request as the `curl` example in [First request](install.md#first-request).

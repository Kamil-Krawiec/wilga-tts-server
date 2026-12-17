# wilga-tts-server

> Offline Polish and English voices for your apps (OpenAI API) and AI agents (MCP).

A small, self-hosted text-to-speech server with the Polish and English voices of [Wilga](https://huggingface.co/lion-ai/wilga). One engine, two protocols:

- **OpenAI Speech API** (`POST /v1/audio/speech`) for Open WebUI, n8n, the OpenAI SDK and `curl`.
- **MCP** (Streamable HTTP at `/mcp`) with the tools `speak` and `list_voices`, for agents such as Claude Code, Claude Desktop and Cursor.

It runs on a CPU (amd64 or arm64), works offline once the models (about 50 MB) are downloaded, and streams `wav`, `pcm`, `mp3` or `opus` sentence by sentence.

**Who it is for:** self-hosters who want a Polish voice in Open WebUI, developers who need a local `tts-1` replacement, and anyone whose AI agent should speak or record a voice-over.

> **Non-commercial use only.** Wilga is CC BY-NC 4.0, so the Docker image, the model weights and the audio you make are for non-commercial use. Our code is MIT. See [Licenses](#licenses).

Listen first: [voice samples](docs/samples/README.md).

## Quick start

You need Docker with Compose. Create an API key, fetch the compose file and start:

```sh
export API_KEY=$(openssl rand -hex 32)
mkdir wilga-tts && cd wilga-tts
curl -fsSLO https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/master/compose.yaml
echo "API_KEY=$API_KEY" > .env
docker compose up -d
```

The server listens on `127.0.0.1:8000` only; `.env` keeps the key for later. Wait for the model download, then make your first request:

```sh
until curl -sf http://127.0.0.1:8000/healthz; do sleep 2; done
curl http://127.0.0.1:8000/v1/audio/speech \
  -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \
  -d '{"model": "wilga", "voice": "marta", "input": "Dzień dobry! Spotkanie jest o 14:30."}' \
  -o hello.wav
```

The image is `kamilkrawiec/wilga-tts-server` on Docker Hub and `ghcr.io/kamil-krawiec/wilga-tts-server` on GHCR. For `docker run`, uv, systemd and offline use, see [docs/install.md](docs/install.md).

## Connect to…

The examples use `http://127.0.0.1:8000` and assume `API_KEY` is set in your shell.

**Open WebUI.** In **Admin Panel → Settings → Audio → Text-to-Speech**: engine `OpenAI`, base URL `http://127.0.0.1:8000/v1`, your key, model `wilga`, and type a voice such as `dorota` (the drop-down lists only OpenAI's names). In Docker, see [docs/clients.md](docs/clients.md#open-webui).

**OpenAI SDK (Python)** or any OpenAI-compatible client:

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

**n8n and other HTTP clients:** send the `curl` request above and save the response as a file.

**Claude Code (MCP):**

```sh
claude mcp add --transport http wilga-tts http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer $API_KEY"
```

Then ask: *"Use wilga-tts to read this paragraph in Polish with the voice jerzy and save it as intro.mp3."* The file is saved [on the server](docs/api.md#saved-files).

More in [docs/clients.md](docs/clients.md): [Claude Desktop](docs/clients.md#claude-desktop-mcp), [Cursor and other MCP clients](docs/clients.md#cursor-and-other-mcp-clients), [n8n](docs/clients.md#n8n-and-other-http-clients), [voice notifications from Claude Code](docs/clients.md#voice-notifications-from-claude-code).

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

Descriptions are from the [Wilga model card](https://huggingface.co/lion-ai/wilga/blob/21dc156d4550354d88b2d47da02da6f18b86a87c/README.md#L124-L137). The voice sets the language; OpenAI names such as `alloy` get `DEFAULT_VOICE`. Always send `voice` ([why](docs/api.md#voices)).

## Documentation

- [Installation](docs/install.md): image tags, `docker run`, building, uv, systemd, offline use.
- [Configuration](docs/configuration.md): environment variables.
- [API and MCP reference](docs/api.md).
- [Connecting clients](docs/clients.md).
- [Benchmarks](docs/benchmarks.md): many times faster than real time on a 2-vCPU VPS and an Apple M1 Pro, close to Piper's speed with less RAM.
- [Changelog](CHANGELOG.md).

## Security

One `API_KEY` protects everything except `/healthz` and fails closed (503 without a key). The port is bound to `127.0.0.1`; put a TLS reverse proxy in front for remote access. The container runs without root, and request text is never logged. The full list is in [SECURITY.md](SECURITY.md#how-the-server-is-protected), which also explains how to report a vulnerability privately.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

## Licenses

Our code is [MIT](LICENSE) and covers only this repository. Wilga (the `wilga` package and its weights) is [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), so the Docker image, the weights and the audio you generate, including the [samples](docs/samples/README.md), are for **non-commercial use only**. Training data, tiny-voca and the code adapted from piper-tts-http-server are credited in [NOTICE.md](NOTICE.md).

This is an independent, unofficial community project, not affiliated with or endorsed by the Wilga authors. By [Kod Zero](https://github.com/Kamil-Krawiec).

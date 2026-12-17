# wilga-tts-server

> Offline Polish and English voices for your apps (OpenAI API) and AI agents (MCP).

A small, self-hosted text-to-speech server with the Polish and English voices of [Wilga](https://huggingface.co/lion-ai/wilga). One engine, two protocols:

- **OpenAI Speech API** (`POST /v1/audio/speech`): works with Open WebUI, n8n, the OpenAI SDK and plain `curl`.
- **MCP** (Streamable HTTP at `/mcp`): tools `speak` and `list_voices` for AI agents such as Claude Code, Claude Desktop and Cursor.

It runs on a CPU, needs no GPU, and works offline once the models (about 50 MB) are downloaded on the first start. Text is synthesized sentence by sentence and the audio is streamed as it is ready, as `wav`, `pcm`, `mp3` or `opus`. Images are built for amd64 and arm64.

**Who it is for:** self-hosters who want a Polish voice in Open WebUI, developers who need a local replacement for OpenAI's `tts-1` in scripts and automations, and anyone who wants their AI agent to speak or record a voice-over.

> **Non-commercial use only.** Wilga is licensed under CC BY-NC 4.0, so the Docker image, the model weights it downloads and the audio you make with it are for non-commercial use. Our own code is MIT. See [Licenses and attributions](#licenses-and-attributions).

Listen first: [voice samples](docs/samples/README.md).

## Quick start

You need Docker with Compose. Create an API key, fetch the compose file and start the server:

```sh
export API_KEY=$(openssl rand -hex 32)
mkdir wilga-tts && cd wilga-tts
curl -fsSLO https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/master/compose.yaml
echo "API_KEY=$API_KEY" > .env
docker compose up -d
```

The server listens on `127.0.0.1:8000` only, and `.env` keeps the key for later `docker compose` commands. The first start downloads the models; wait until `/healthz` answers, then make your first request:

```sh
until curl -sf http://127.0.0.1:8000/healthz; do sleep 2; done
curl http://127.0.0.1:8000/v1/audio/speech \
  -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \
  -d '{"model": "wilga", "voice": "marta", "input": "Dzień dobry! Spotkanie jest o 14:30."}' \
  -o hello.wav
```

The image is `kamilkrawiec/wilga-tts-server` on Docker Hub and `ghcr.io/kamil-krawiec/wilga-tts-server` on GHCR. Plain `docker run`, building the image yourself, running from source with uv, systemd socket activation and offline use are in [docs/install.md](docs/install.md).

## Connect to…

The examples use `http://127.0.0.1:8000` and assume `API_KEY` is set in your shell.

**Open WebUI.** In **Admin Panel → Settings → Audio → Text-to-Speech**, choose engine `OpenAI`, API base URL `http://127.0.0.1:8000/v1`, your key, model `wilga`, and type a voice such as `dorota` into the voice field (its drop-down lists only OpenAI's names). Running Open WebUI in Docker needs a shared network: see [docs/clients.md](docs/clients.md#open-webui).

**OpenAI SDK (Python)**, or any OpenAI-compatible client with base URL `http://127.0.0.1:8000/v1`:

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

**n8n and other HTTP clients.** Send the same request as the `curl` above: `POST` to `/v1/audio/speech` with the `Authorization: Bearer` header and a JSON body, and save the response as a file.

**Claude Code (MCP):**

```sh
claude mcp add --transport http wilga-tts http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer $API_KEY"
```

Then ask, for example: *"Use wilga-tts to read this paragraph in Polish with the voice jerzy and save it as intro.mp3."* The file is saved on the server (see [Saved files](docs/api.md#saved-files)).

More in [docs/clients.md](docs/clients.md): [Claude Desktop](docs/clients.md#claude-desktop-mcp), [Cursor and other MCP clients](docs/clients.md#cursor-and-other-mcp-clients), [n8n](docs/clients.md#n8n-and-other-http-clients) and [voice notifications from Claude Code](docs/clients.md#voice-notifications-from-claude-code).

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

Descriptions are from the [Wilga model card](https://huggingface.co/lion-ai/wilga/blob/21dc156d4550354d88b2d47da02da6f18b86a87c/README.md#L124-L137). The language follows from the voice. OpenAI voice names such as `alloy` get `DEFAULT_VOICE` (`dorota` unless you change it). Always send `voice`: without it, the value of `model` is used as the voice (see [docs/api.md](docs/api.md#voices)).

## Documentation

- [Installation](docs/install.md): Docker, image tags, building from source, uv, systemd and Quadlet, offline and air-gapped use.
- [Configuration](docs/configuration.md): every environment variable.
- [HTTP API and MCP reference](docs/api.md): endpoints, request fields, streaming, errors, MCP tools and saved files.
- [Connecting clients](docs/clients.md): Open WebUI, OpenAI SDK, n8n, Claude Code, Claude Desktop, Cursor, voice notifications.
- [Benchmarks](docs/benchmarks.md): measured speed and RAM, with the full hardware of each machine.
- [Changelog](CHANGELOG.md).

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

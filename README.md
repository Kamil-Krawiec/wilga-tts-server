# wilga-tts-server

> Offline Polish and English voices for your apps (OpenAI API) and AI agents (MCP).

A small, self-hosted text-to-speech server with the Polish and English voices of [Wilga](https://huggingface.co/lion-ai/wilga). It speaks two protocols: the **OpenAI Speech API** (`POST /v1/audio/speech`) for Open WebUI, n8n and the OpenAI SDK, and **MCP** (`/mcp`) with the tools `speak`, `speak_dialogue` and `list_voices` for agents such as Claude Code, Codex and Cursor. It runs on a CPU (amd64 or arm64) and works offline once the models (about 50 MB) are downloaded.

> **Non-commercial use only.** Wilga is CC BY-NC 4.0, so the Docker image, the model weights and the audio you make are for non-commercial use. Our code is MIT. See [Licenses](#licenses).

Listen first: [voice samples](docs/samples/README.md).

## Quick start

```sh
export API_KEY=$(openssl rand -hex 32)
docker run -d --name wilga-tts -p 127.0.0.1:8000:8000 -e API_KEY -v wilga-data:/data kamilkrawiec/wilga-tts-server
```

The first start downloads the models. When it is ready, make your first request:

```sh
until curl -sf http://127.0.0.1:8000/healthz; do sleep 2; done
curl http://127.0.0.1:8000/v1/audio/speech \
  -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \
  -d '{"model": "wilga", "voice": "marta", "input": "Dzień dobry! Spotkanie jest o 14:30."}' \
  -o hello.wav
```

## Install

Docker Compose, which also keeps the files MCP `speak` saves in `./output` and tells your agent their path, is in [docs/install.md](docs/install.md#docker-compose), with the full `compose.yaml` to paste. More ways to run it (GHCR, uv, systemd, offline use) are there too.

## Your agent speaks

Claude Code and Codex can say aloud, in Polish or English, what they did when they finish a task, and Claude Code also tells you when it needs your permission. For Claude Code, install the plugin:

```sh
claude plugin marketplace add Kamil-Krawiec/wilga-tts-server
claude plugin install wilga@wilga-tts-server
```

The key, [the summary instruction](docs/narrator.md#the-summary-line) for your `CLAUDE.md`, Codex and all settings: [docs/narrator.md](docs/narrator.md).

## Podcasts

Your agent writes a script from a PDF, a README or your code, and the server reads it with two or more voices into one file with subtitles. In Claude Code, after adding the [MCP tools](#mcp), run `/mcp__wilga-tts__podcast README.md pl 5`. Samples, limits and render times: [docs/podcast.md](docs/podcast.md).

## MCP

To give Claude Code the MCP tools:

```sh
claude mcp add --transport http wilga-tts http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer $API_KEY"
```

Claude Desktop, Cursor, the tools and where the files go: [docs/mcp.md](docs/mcp.md).

## OpenAI API

Use the base URL `http://127.0.0.1:8000/v1` and your `API_KEY` in any OpenAI-compatible client, with the model `wilga` and a [voice](#voices) such as `dorota`. Setups for [Open WebUI](docs/clients.md#open-webui), the [OpenAI SDK](docs/clients.md#openai-sdk-python) and [n8n](docs/clients.md#n8n-and-other-http-clients) are in [docs/clients.md](docs/clients.md); the reference is [docs/api.md](docs/api.md).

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

## Configuration

All settings are environment variables, listed in [docs/configuration.md](docs/configuration.md). [Benchmarks](docs/benchmarks.md): many times faster than real time on a 2-vCPU VPS and an Apple M1 Pro, close to Piper's speed with less RAM. Changes are in the [changelog](CHANGELOG.md).

## Security

One `API_KEY` protects everything except `/healthz` and fails closed (503 without a key). The port is bound to `127.0.0.1`; put a TLS reverse proxy in front for remote access. The container runs without root, and request text is never logged. The full list is in [SECURITY.md](SECURITY.md#how-the-server-is-protected), which also explains how to report a vulnerability privately.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

## Licenses

Our code is [MIT](LICENSE) and covers only this repository. Wilga (the `wilga` package and its weights) is [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), so the Docker image, the weights and the audio you generate, including the [samples](docs/samples/README.md), are for **non-commercial use only**. Training data, tiny-voca and the code adapted from piper-tts-http-server are credited in [NOTICE.md](NOTICE.md).

This is an independent, unofficial community project, not affiliated with or endorsed by the Wilga authors. By [Kod Zero](https://github.com/Kamil-Krawiec).

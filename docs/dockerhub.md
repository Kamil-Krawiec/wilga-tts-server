# wilga-tts-server

**Polish power, fast local TTS (PL+EN).**

A self-hosted text-to-speech server with the Polish and English voices of [Wilga](https://huggingface.co/lion-ai/wilga). Apps talk to it over the **OpenAI Speech API** (Open WebUI, n8n, the OpenAI SDK), AI agents over **MCP** (Claude Code, Codex, Cursor). It runs on a plain CPU (amd64 or arm64), and after the first start has downloaded the models (about 50 MB) it works offline.

> **Non-commercial use only.** Wilga is CC BY-NC 4.0, so this image, the model weights and the audio you make are for non-commercial use. The server code is MIT. Details in [NOTICE.md](https://github.com/Kamil-Krawiec/wilga-tts-server/blob/master/NOTICE.md).

This is an independent, unofficial community project, not affiliated with or endorsed by the Wilga authors.

## Quick start

```sh
export API_KEY=$(openssl rand -hex 32)
docker run -d --name wilga-tts -p 127.0.0.1:8000:8000 -e API_KEY \
  -v wilga-data:/data kamilkrawiec/wilga-tts-server
curl -sSf --retry 60 --retry-all-errors --retry-delay 2 http://127.0.0.1:8000/v1/audio/speech \
  -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \
  -d '{"model": "wilga", "voice": "marta", "input": "Dzień dobry! Spotkanie jest o 14:30."}' \
  -o hello.wav
```

The first start downloads the models into the volume; until they are loaded, `curl` prints an error and tries again every 2 seconds. This publishes the port on `127.0.0.1` only. To try voices in a browser, open <http://127.0.0.1:8000/playground> and paste the key. Docker Compose, which also keeps the files MCP tools save, is in [Install](https://kamil-krawiec.github.io/wilga-tts-server/install/).

## Tags

| Tag | Points to |
|---|---|
| `latest` | the newest release |
| `X.Y` | the newest `X.Y.*` release |
| `X.Y.Z` | one release; it never moves |

Every tag holds `linux/amd64` and `linux/arm64`. The same images are on GHCR as `ghcr.io/kamil-krawiec/wilga-tts-server`. Changes per version are in the [changelog](https://kamil-krawiec.github.io/wilga-tts-server/changelog/).

## The image

- Listens on port `8000` on all interfaces of the container (`HOST=0.0.0.0`): `POST /v1/audio/speech` (OpenAI Speech API), `/mcp` (MCP, Streamable HTTP), the `/playground` page and a public `/healthz`.
- `API_KEY` is required and protects everything except `/healthz` and `/playground`; without it the server answers 503.
- Without Docker, the same server is on PyPI: `uvx wilga-tts-server` ([Install](https://kamil-krawiec.github.io/wilga-tts-server/install/#without-docker-uvx)).
- Keeps the models in `/data`; mount a volume there so they are downloaded only once.
- Runs as a non-root user (uid 1000) and never logs request text.
- All settings are environment variables: [Configuration](https://kamil-krawiec.github.io/wilga-tts-server/configuration/).

## Links

- Docs: [kamil-krawiec.github.io/wilga-tts-server](https://kamil-krawiec.github.io/wilga-tts-server/)
- Listen to the voices: [Listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/)
- Your agent speaks: [Claude Code plugin and Codex](https://kamil-krawiec.github.io/wilga-tts-server/narrator/)
- Source, issues and releases: [GitHub](https://github.com/Kamil-Krawiec/wilga-tts-server)
- Security: [how the server is protected and how to report a vulnerability](https://kamil-krawiec.github.io/wilga-tts-server/security/)

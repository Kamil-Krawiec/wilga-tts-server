# wilga-tts-server

> Polski głos offline dla Twoich aplikacji (OpenAI API) i agentów AI (MCP).
> *Offline Polish/English voice for your apps (OpenAI API) and AI agents (MCP).*

**Status: work in progress.** Nothing is released yet; the server is not usable at the moment.

**Po polsku (krótko):** lekki, samodzielnie hostowany serwer TTS z polskimi i angielskimi głosami [Wilgi](https://huggingface.co/lion-ai/wilga). Działa na CPU, offline po pierwszym pobraniu modelu, ma być uruchamiany jednym `docker run`. Mówi dwoma protokołami nad wspólnym silnikiem: OpenAI Speech API (Open WebUI, n8n, skrypty) i MCP (Claude, Cursor). Projekt jest niezależny i nieoficjalny, tworzony przez Kod Zero.

## What it will be

A small, self-hosted TTS server with the Polish and English voices of Wilga:

- **OpenAI Speech API** (`/v1/audio/speech`) for Open WebUI, n8n, the OpenAI SDK and scripts.
- **MCP** (Streamable HTTP at `/mcp`) for AI agents.
- CPU only, offline after the first model download, one container.

See the full specification in [docs/spec.md](docs/spec.md) (Polish) and the decision log in [docs/architecture.md](docs/architecture.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). Security issues: [SECURITY.md](SECURITY.md).

## License

Our code is released under the [MIT License](LICENSE).

> **Non-commercial only.** The Wilga model, its data and the `wilga` package are licensed under **CC BY-NC 4.0**. The Docker image and the model weights it downloads are therefore for **non-commercial use only**. Audio samples generated with Wilga are treated as non-commercial too. See [NOTICE.md](NOTICE.md) for details and attributions.

This is an independent, unofficial community project. It is not affiliated with or endorsed by the Wilga authors. By [Kod Zero](https://github.com/Kamil-Krawiec).

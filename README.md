# wilga-tts-server

> Offline Polish and English voices for your apps (OpenAI API) and AI agents (MCP).

**Status: work in progress.** Nothing is released yet; the server is not usable at the moment.

## What it will be

A small, self-hosted TTS server with the Polish and English voices of [Wilga](https://huggingface.co/lion-ai/wilga):

- **OpenAI Speech API** (`/v1/audio/speech`) for Open WebUI, n8n, the OpenAI SDK and scripts.
- **MCP** (Streamable HTTP at `/mcp`) for AI agents.
- CPU only, offline after the first model download, one container.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). Security issues: [SECURITY.md](SECURITY.md).

## License

Our code is released under the [MIT License](LICENSE).

> **Non-commercial only.** The Wilga model, its data and the `wilga` package are licensed under **CC BY-NC 4.0**. The Docker image and the model weights it downloads are therefore for **non-commercial use only**. Audio samples generated with Wilga are treated as non-commercial too. See [NOTICE.md](NOTICE.md) for details and attributions.

This is an independent, unofficial community project. It is not affiliated with or endorsed by the Wilga authors. By [Kod Zero](https://github.com/Kamil-Krawiec).

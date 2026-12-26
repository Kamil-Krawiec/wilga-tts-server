# wilga-tts-server

**Polish power, fast local TTS (PL+EN).**

Polish and English voices for your AI agents and your apps, running on your own machine. One small Docker container, a plain CPU, no cloud: after the first start it works offline. Agents talk to it over **MCP** (Claude Code, Codex, Cursor), apps over the **OpenAI Speech API** (Open WebUI, n8n, the OpenAI SDK).

[![PyPI](https://img.shields.io/pypi/v/wilga-tts-server)](https://pypi.org/project/wilga-tts-server/)
[![Release](https://img.shields.io/github/v/release/Kamil-Krawiec/wilga-tts-server)](https://github.com/Kamil-Krawiec/wilga-tts-server/releases/latest)
[![CI](https://github.com/Kamil-Krawiec/wilga-tts-server/actions/workflows/ci.yml/badge.svg)](https://github.com/Kamil-Krawiec/wilga-tts-server/actions/workflows/ci.yml)
[![Docker pulls](https://img.shields.io/docker/pulls/kamilkrawiec/wilga-tts-server)](https://hub.docker.com/r/kamilkrawiec/wilga-tts-server)
[![Platforms: amd64, arm64](https://img.shields.io/badge/platforms-amd64%20%7C%20arm64-blue)](https://hub.docker.com/r/kamilkrawiec/wilga-tts-server/tags)
[![Docs](https://img.shields.io/badge/docs-site-blue)](https://kamil-krawiec.github.io/wilga-tts-server/)

> **Non-commercial use only.** The Wilga voices are CC BY-NC 4.0, so the Docker image, the model weights and the audio you make are for non-commercial use. Our code is MIT. See [License](#license).

## Demo

<video controls playsinline preload="none" width="100%" aria-label="Wilga demo in Polish" src="docs/media/wilga-demo.mp4">
  <track kind="captions" src="docs/media/wilga-demo.pl.vtt" srclang="pl" label="Polski" default>
</video>

[Watch the demo](https://kamil-krawiec.github.io/wilga-tts-server/media/wilga-demo.mp4) (Polish, 1:25) · [Polish captions](https://kamil-krawiec.github.io/wilga-tts-server/media/wilga-demo.pl.vtt) · [Walkthrough and podcast](https://kamil-krawiec.github.io/wilga-tts-server/live-voice/#demo-walkthrough)

The video was recorded before Live Voice was merged. To install it, use the prompt under [Live Voice](#live-voice-beta), not the command on screen. The pull request on the last card is already merged.

## Live Voice (beta)

Your coding agent talks to you while you work: short answers, discoveries and permission requests, in Polish or English, as you write. The voice runs on your own machine, also when the agent works on a VPS. Paste this to Claude Code (Desktop, VS Code or terminal):

```text
Set up Wilga Live Voice, so that you can talk to me. Download this guide with curl, read all of it and follow it:
https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/master/plugin/INSTALL.md
```

It shows a plan and waits for your yes. Then type `/wilga:on` in a new Claude Code conversation. **[How to use Live Voice](https://kamil-krawiec.github.io/wilga-tts-server/live-voice/)** · [How it differs from the speaker button](https://kamil-krawiec.github.io/wilga-tts-server/live-voice/#how-it-differs-from-the-speaker-button)

## What it does

| Feature | What you get |
|---|---|
| **Talking agents** | Claude Code and Codex say aloud what they did when they finish a task, and Claude Code tells you when it needs your permission. Each project gets its own voice, so parallel agents are easy to tell apart. [Your agent speaks](https://kamil-krawiec.github.io/wilga-tts-server/narrator/) |
| **Podcasts with subtitles** | Your agent writes a script from a PDF, a README or your code, and the server reads it with two or more voices into one audio file with `.srt` subtitles. The audio is made on your machine; the script is written by your agent, so with a cloud agent your source goes to its provider. [Podcasts](https://kamil-krawiec.github.io/wilga-tts-server/podcast/) |
| **OpenAI-compatible, self-hosted** | `POST /v1/audio/speech` for any OpenAI-compatible app, and the MCP tools `speak`, `speak_dialogue` and `list_voices` for agents. One API key; the Docker and Compose examples publish the port on `127.0.0.1` only. [OpenAI API](https://kamil-krawiec.github.io/wilga-tts-server/clients/) · [MCP](https://kamil-krawiec.github.io/wilga-tts-server/mcp/) |
| **Offline on a CPU** | amd64 or arm64, no GPU. About 50 MB of models are downloaded on the first start; after that no network is needed. Measured by us: about 19× faster than real time on a 2-vCPU VPS and 40× on an Apple M1 Pro. [Benchmarks](https://kamil-krawiec.github.io/wilga-tts-server/benchmarks/) |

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

This publishes the port on `127.0.0.1` only. The first start downloads the models; until they are loaded, `curl` prints an error and tries again every 2 seconds. Then play `hello.wav`, or open <http://127.0.0.1:8000> (it redirects to `/playground`), paste the key and try any text and voice in your browser. Docker Compose, which also keeps the files your agent makes, is in [Install](https://kamil-krawiec.github.io/wilga-tts-server/install/).

**Without Docker**, with [uv](https://docs.astral.sh/uv/): `uvx wilga-tts-server` starts the same server on `127.0.0.1:8000` (no key needed while it listens only there; open `/playground`), and `uvx wilga-tts-server --stdio` serves MCP to Claude Desktop or Claude Code. What you need for it and the client configs: [Install with uvx](https://kamil-krawiec.github.io/wilga-tts-server/install/#without-docker-uvx), [MCP](https://kamil-krawiec.github.io/wilga-tts-server/mcp/#connect).

## Voices

| Voice | Language | Description | Sample |
|---|---|---|---|
| `dorota` | Polish | mature woman | [listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/pl-dorota.mp3) |
| `marta` (default) | Polish | woman, warm | [listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/pl-marta.mp3) |
| `zosia` | Polish | young woman | [listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/pl-zosia.mp3) |
| `nela` | Polish | young woman, melancholic | [listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/pl-nela.mp3) |
| `tomasz` | Polish | man, baritone | [listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/pl-tomasz.mp3) |
| `kuba` | Polish | young man | [listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/pl-kuba.mp3) |
| `jerzy` | Polish | older man | [listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/pl-jerzy.mp3) |
| `emma` (default) | English | woman | [listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/en-emma.mp3) |
| `james` | English | man | [listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/en-james.mp3) |
| `henry` | English | man | [listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/en-henry.mp3) |

Descriptions are from the [Wilga model card](https://huggingface.co/lion-ai/wilga/blob/21dc156d4550354d88b2d47da02da6f18b86a87c/README.md#L124-L137). The voice sets the language; OpenAI names such as `alloy` get `DEFAULT_VOICE`. Always send `voice` ([why](https://kamil-krawiec.github.io/wilga-tts-server/api/#voices)).

## Sounds (Polish, voice `nela`)

**Beta:** [samples, how to try it and how the sounds were made](https://kamil-krawiec.github.io/wilga-tts-server/sounds/). The clips and rules may still change; tell us what you hear in a [GitHub issue](https://github.com/Kamil-Krawiec/wilga-tts-server/issues/new).

Put a tag in the text and `nela` laughs or sighs there: `"[westchnienie] Znowu nie przeszły testy. [chichot] Dobra, naprawiam."`. The sounds are for the voice `nela` only and for **non-commercial** use.

| Tag | Takes |
|---|---|
| `[śmiech]` | 2 |
| `[chichot]` | 4 |
| `[westchnienie]` (or `[westchnięcie]`) | 3 |
| `[ulga]` | 3 |

- Tags work in the speech API (streamed, every format), the MCP tools `speak` and `speak_dialogue`, and `/playground`. Case and Polish diacritics do not matter: `[SMIECH]` is `[śmiech]`.
- A tag may stand anywhere, also alone. It splits the text there: the text before and after it is read separately, each with its own punctuation.
- A sound has its own silence around it, in place of the gap between sentences: 0.28 s on both sides of a laugh, 0.14 s before and 0.10 s after the others. There is none at the start or end of the text, and two sounds side by side get the longer of their pauses. `sentence_gap` does not change these.
- Takes are picked at random: each once before any comes again, and never the same one twice in a row within a request. Send `sound_seed` (any integer) to get the same choice again.
- Only `nela` has sounds. Other voices leave the tags out of the speech, so text that is only tags has nothing to say (400). Other text in brackets is read as before.
- `speed` changes the tempo of the speech (not its pitch); the sounds and their pauses stay the same. `nela` reads at `1.35` by default, with or without tags, and the other voices at `1.1`; a `speed` in the request or a [`DEFAULT_SPEED`](docs/configuration.md#speed) wins.
- Sounds get no subtitle cue in `speak_dialogue`.

The sounds are AI generated, made to sound close to Nela (not identical); no recording of a real person was used. They follow a synthetic sample of Nela made with Wilga (CC BY-NC 4.0), so treat them as **non-commercial**. [NOTICE.md](NOTICE.md#sounds-ai-generated-non-commercial) lists the models and their licenses.

## Documentation

The full docs are at **[kamil-krawiec.github.io/wilga-tts-server](https://kamil-krawiec.github.io/wilga-tts-server/)**:

- [Listen](https://kamil-krawiec.github.io/wilga-tts-server/samples/): every voice, a technical text, Wilga next to Piper, three podcasts.
- [Install](https://kamil-krawiec.github.io/wilga-tts-server/install/): Docker Compose, GHCR, uvx (PyPI), uv, systemd, offline use.
- [Your agent speaks](https://kamil-krawiec.github.io/wilga-tts-server/narrator/): the Claude Code plugin, Codex and `wilga-say`.
- [Podcasts](https://kamil-krawiec.github.io/wilga-tts-server/podcast/): the `podcast` prompt, samples, limits and render times.
- [MCP](https://kamil-krawiec.github.io/wilga-tts-server/mcp/): connect Claude Code, Claude Desktop or Cursor; the tools and where files go.
- [OpenAI API](https://kamil-krawiec.github.io/wilga-tts-server/clients/): Open WebUI, the OpenAI SDK, n8n, and the [API reference](https://kamil-krawiec.github.io/wilga-tts-server/api/).
- [Configuration](https://kamil-krawiec.github.io/wilga-tts-server/configuration/), [Benchmarks](https://kamil-krawiec.github.io/wilga-tts-server/benchmarks/), [Changelog](https://kamil-krawiec.github.io/wilga-tts-server/changelog/).

## Security

One `API_KEY` protects everything except `/healthz` and the `/playground` page and fails closed (503 without a key). The Docker and Compose examples publish the port on `127.0.0.1` only. Started directly (`uvx wilga-tts-server`, `python -m wilga_tts_server`), the server listens on `127.0.0.1`; without `API_KEY` it then needs no key, and it refuses requests for any host name but `localhost` or a loopback address, so a web page cannot reach it through DNS rebinding. On any other address it needs `API_KEY`. For remote access, put a TLS reverse proxy in front. The container runs without root, and request text is never logged. More, and how to report a vulnerability privately: [SECURITY.md](https://github.com/Kamil-Krawiec/wilga-tts-server/blob/master/SECURITY.md).

## Contributing

See [CONTRIBUTING.md](https://github.com/Kamil-Krawiec/wilga-tts-server/blob/master/CONTRIBUTING.md), [AGENTS.md](https://github.com/Kamil-Krawiec/wilga-tts-server/blob/master/AGENTS.md) and the [Code of Conduct](https://github.com/Kamil-Krawiec/wilga-tts-server/blob/master/CODE_OF_CONDUCT.md).

## License

Our code is [MIT](https://github.com/Kamil-Krawiec/wilga-tts-server/blob/master/LICENSE) and covers only this repository. Wilga (the `wilga` package and its weights) is [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), so the Docker image, the weights and the audio you generate, including the [samples](https://kamil-krawiec.github.io/wilga-tts-server/samples/) and the voices in the [demo video](https://kamil-krawiec.github.io/wilga-tts-server/media/wilga-demo.mp4), are for **non-commercial use only**. Training data, tiny-voca and the code adapted from piper-tts-http-server are credited in [NOTICE.md](https://github.com/Kamil-Krawiec/wilga-tts-server/blob/master/NOTICE.md).

This is an independent, unofficial community project, not affiliated with or endorsed by the Wilga authors. By [Kod Zero](https://github.com/Kamil-Krawiec).

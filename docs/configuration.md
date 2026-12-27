# Configuration

All settings are environment variables. Invalid values stop the server at startup with a message. With Docker Compose, put them in the `environment:` section of `compose.yaml` (or in `.env` and reference them there); with `docker run`, pass them with `-e`.

| Variable | Default | Description |
|---|---|---|
| `API_KEY` | none | Bearer key for everything except `GET /healthz` and `GET /playground`. Any long random string of letters, digits and `._~+/-` works, e.g. `openssl rand -hex 32`. While it is not a valid token, every protected request gets 503, with one exception: when it is unset or empty and the server listens on a loopback address (`HOST` `127.0.0.1`, `::1` or `localhost`, or a systemd socket on one), no key is needed, a warning is logged at startup, and requests for any host name but `localhost` or a loopback address get 403. This applies only to the server's own command (`wilga-tts-server`, `python -m wilga_tts_server`); the app served by another ASGI server always needs the key. Not used with `--stdio` |
| `HOST` | `127.0.0.1`; `0.0.0.0` in the image | Address to listen on. Not used with `--sd-activate` (the socket decides) or `--stdio` |
| `PORT` | `8000` | Port to listen on. Not used with `--sd-activate` or `--stdio` |
| `DATA_DIR` | Hugging Face cache; `/data` in the image | Where the models are downloaded and cached |
| `LANGUAGES` | `pl,en` | Languages to load, comma-separated: `pl`, `en` or both. Each costs RAM |
| `DEFAULT_VOICE` | default voice of the first language (`marta` for `pl`, `emma` for `en`) | Voice for MCP `speak` without a voice, and in the HTTP API for requests without a voice (model `wilga`) and for OpenAI voice names that `VOICE_ALIASES` does not list. Must belong to a loaded language |
| `VOICE_ALIASES` | none | Comma-separated `openai_name=wilga_voice` pairs, e.g. `alloy=marta,onyx=tomasz`, so that clients which only offer OpenAI's voice names can choose a Wilga voice. HTTP API only. The names are OpenAI's (`alloy`, `echo`, …, see [api.md](api.md#voices)), each at most once; every Wilga voice must belong to a loaded language. Anything else stops the server at startup |
| `DEFAULT_SPEED` | unset | Speaking rate, 0.25 to 4, for every request that does not set one; `1` is Wilga's own pace. Unset, the rate is `1.35` for the voice `nela` and `1.1` for the others. See [Speed](#speed) |
| `WILGA_THREADS` | number of CPUs the process may use | ONNX Runtime threads per synthesis |
| `MAX_CONCURRENT_SYNTHESIS` | `1` | Sentences synthesized at the same time. Requests take turns sentence by sentence |
| `MAX_QUEUE` | `8` | Requests in progress at once (API and MCP together). One more gets 503 with `Retry-After` from the speech API, or a tool error from the MCP tools |
| `MAX_INPUT_CHARS` | `4096` | Longest `input` (speech API) or `text` (MCP `speak`). Longer gets 400 from the speech API; MCP `speak` cuts it to this length and says so in its warnings |
| `MAX_DIALOGUE_CHARS` | `20000` | Longest script for MCP `speak_dialogue`, all lines together (about 18 to 20 minutes of audio). Each line is also held to `MAX_INPUT_CHARS`. Longer is an error |
| `OUTPUT_DIR` | `output` (relative to the working directory); `/output` in the image | Where MCP `speak` and `speak_dialogue` save files |
| `OUTPUT_HOST_DIR` | none | Where `OUTPUT_DIR` is on the host, when it is a bind mount. MCP `speak` then answers with the host path of the file, which a local agent can open. The compose file sets it to `${PWD}/output` |
| `OUTPUT_RETENTION_HOURS` | `0` | `0` keeps files forever. Otherwise each save deletes every regular file directly in `OUTPUT_DIR` named `wilga-*` with an audio or subtitle extension (`.wav`, `.pcm`, `.mp3`, `.opus`, `.srt`) and older than this many hours, whoever wrote it. Subdirectories, symlinks and other names are left alone. Use a directory only for this server |
| `MCP_AUDIO_MODE` | `file` | `file`, `inline` or `both` (see [MCP tools](mcp.md#tools)) |
| `ALLOWED_ORIGINS` | none | Comma-separated origins (`scheme://host[:port]`) allowed to call `/mcp` from a browser. Requests without an `Origin` header are always allowed. This is not CORS (see [Cursor and other MCP clients](mcp.md#cursor-and-other-mcp-clients)) |

## Speed

A request that sends `speed` gets exactly that value, so `"speed": 1.0` is Wilga's own, slower pace. Without it (or with `null`) the server takes, in this order:

1. `DEFAULT_SPEED`, if you set it, for every voice. `DEFAULT_SPEED=1.1` therefore also slows `nela` down to 1.1.
2. The default of the voice: `1.35` for `nela`, `1.1` for every other voice.

The same holds for the speech API (also when `VOICE_ALIASES` points to `nela`), MCP `speak`, each line of `speak_dialogue` (at the pace of its own voice), the `/playground` page until you move its slider, and [`wilga-say`](narrator.md) unless `WILGA_SPEED` is set.

Open WebUI sends only `input`, `voice` and `model` (its playback speed setting speeds up the audio in the browser, on top of ours), and the OpenAI SDK sends `speed` only when you pass it, so both get the server's default. A client that always sends `speed` decides the speed itself: set it there.

Every sentence is also cut down to 0.02 s of silence before and after its sound (Wilga pads each one with up to about 0.25 s). Only audio quieter than -60 dBFS is cut, measured in 10 ms steps, so quiet word endings such as a final *f* or *s* stay. Sentences are joined with 0.15 s of silence. A [sound tag](../README.md#sounds-polish-voice-nela) of `nela` has its own pauses instead, and the edge of speech next to it is cut at -55 dBFS. The trimming is always on. The gap is fixed in MCP `speak` and `speak_dialogue`; a speech request may change it with `sentence_gap` ([speech request](api.md#speech-request)).

## Other variables

The Hugging Face variables also apply, e.g. `HF_HUB_OFFLINE=1` (see [Offline and air-gapped use](install.md#offline-and-air-gapped-use)) or `HF_HOME` when `DATA_DIR` is not set. Tuning advice for the concurrency settings is in [benchmarks.md](benchmarks.md#default-settings).

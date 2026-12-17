# HTTP API and MCP reference

The examples use `http://127.0.0.1:8000` and assume `API_KEY` is set in your shell. Every request except `GET /healthz` needs the key as a Bearer token. Settings named in `CAPITALS` are environment variables, described in [configuration.md](configuration.md).

## HTTP API

| Endpoint | Description |
|---|---|
| `POST /v1/audio/speech` | Synthesize speech (alias `POST /audio/speech`) |
| `GET /v1/audio/voices` | Voices with their language |
| `GET /v1/models` | One model, `wilga`, in OpenAI's list format |
| `GET /v1/audio/models` | The same model in the format Open WebUI reads |
| `GET /healthz` | `200 {"status":"ok"}` when the server is ready; no key needed. The server accepts connections only after the models are loaded, so retry refused or reset connections until it answers 200 |
| `GET /docs` | Interactive OpenAPI docs (needs the key) |
| `/mcp` | MCP, Streamable HTTP (see [MCP tools](#mcp-tools)) |

### Speech request

```sh
curl http://127.0.0.1:8000/v1/audio/speech \
  -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \
  -d '{"model": "wilga", "voice": "marta", "input": "Dzień dobry! Spotkanie jest o 14:30.", "response_format": "mp3"}' \
  -o hello.mp3
```

Body of `POST /v1/audio/speech`:

| Field | Default | Description |
|---|---|---|
| `model` | required | Ignored, except that it is used as the voice when `voice` is missing |
| `input` | required | Text, at most `MAX_INPUT_CHARS` characters |
| `voice` | the value of `model` | A Wilga voice. OpenAI names (`alloy`, `ash`, `ballad`, `cedar`, `coral`, `echo`, `fable`, `marin`, `nova`, `onyx`, `sage`, `shimmer`, `verse`) get `DEFAULT_VOICE`; other unknown names get 404. Without `voice`, `model` is the voice, so `{"model": "wilga", "input": "Dzień dobry."}` gets 404 and `{"model": "dorota", "input": "Dzień dobry."}` works |
| `response_format` | `wav` | `wav`, `pcm` (16-bit signed little-endian mono), `mp3` or `opus` (in Ogg). `format` is accepted as an alias |
| `speed` | `1.0` | 0.25 to 4; larger is faster |
| `pitch_shift` | `0.0` | -1 to 1, added to the log of the pitch (about 0.058 per semitone) |
| `pitch_range` | `1.0` | 0 to 2, scales pitch movement |
| `sentence_gap` | `0.0` | 0 to 5 seconds of silence between sentences |

### Voices

The language follows from the voice; the voices are listed in the [README](../README.md#voices). `DEFAULT_VOICE` (by default `dorota`, the default voice of the first language in `LANGUAGES`) is used when the MCP tool `speak` gets no voice, and for OpenAI voice names such as `alloy` in the HTTP API. An HTTP request without `voice` uses the value of `model` as the voice (see the table above), so always send `voice`. `GET /v1/audio/voices` and the MCP tool `list_voices` list the voices of the loaded languages.

### Streaming

Text is synthesized sentence by sentence, and audio is sent as soon as each sentence is ready, so playback can start before the whole text is done. HTTP chunks do not match sentences (an `mp3` or `opus` stream arrives in many small chunks), so play or save the stream as one continuous file. The audio is synthesized as 24 kHz mono; `wav`, `pcm` and `mp3` keep that rate, while Opus decoders usually output 48 kHz. A streamed `wav` has a header with unknown length, which players and ffmpeg accept.

### Errors

Errors of the HTTP API are JSON `{"detail": "..."}`:

| Status | When |
|---|---|
| 400 | Invalid body, empty or too long `input`, unsupported format (`aac` and `flac` included), value out of range |
| 401 | Missing or wrong key, or more than one `Authorization` header |
| 403 | `/mcp` called with an `Origin` that is not in `ALLOWED_ORIGINS` |
| 404 | Unknown voice |
| 503 | No usable `API_KEY` configured, or the queue is full (then with `Retry-After`) |

## MCP tools

The MCP server is called `wilga-tts` and is served over Streamable HTTP at `/mcp`. How to connect clients is in [clients.md](clients.md). It shares the engine, the queue and the limits with the HTTP API. Its errors are tool errors, not HTTP status codes: an unknown voice, empty text or a full queue comes back as a tool result with `isError: true` and a message, over a normal HTTP 200. MCP callers should check the tool result.

- **`speak(text, voice?, speed?, format?, filename?)`**: speaks `text`. Text over `MAX_INPUT_CHARS` characters is cut there (between words) and spoken, with a warning. `format` is `wav`, `pcm`, `mp3` or `opus`; without it, the extension of `filename` decides, else `wav`. What it returns depends on `MCP_AUDIO_MODE`:
  - `file` (default): saves the audio in `OUTPUT_DIR` and returns JSON with the file's path, duration in seconds, voice, format and warnings, e.g. `{"path": "/home/me/wilga-tts/output/wilga-intro.mp3", "duration_seconds": 4.2, "voice": "jerzy", "format": "mp3", "warnings": []}`. The path is on the host when `OUTPUT_HOST_DIR` is set (as in the compose file), else where the server saved it.
  - `inline`: returns the audio as MCP audio content (base64) and saves nothing. Warnings, if any, come first as JSON text: `{"warnings": [...]}`.
  - `both`: does both.

  Warnings say when the text was cut, and which characters the voice could not read and left out, such as emoji or other scripts (`left out characters the voice cannot read: 🙂 中`). Numbers and the symbols the language's normalizer writes out (`2 + 2`, `50%`, `€`) are read and not reported.
- **`list_voices()`**: the voices with their language, a short description and a link to a sample, and the default voice.

### Saved files

Saved files are named `wilga-<filename>.<format>`. The name is reduced to ASCII letters, digits, `-` and `_`, so it cannot leave `OUTPUT_DIR`, and an existing file is never overwritten (`-2`, `-3`, … is appended). Without `filename` the name is a timestamp. The compose file mounts `./output` next to it as `OUTPUT_DIR`, so the files appear there. The folder must be writable by the container's uid 1000 (see [Docker Compose](install.md#docker-compose)). With `docker run` and no mount, get a file with `docker cp wilga-tts:/output/wilga-intro.mp3 .`.

Give the server a folder of its own: with `OUTPUT_RETENTION_HOURS` set, cleanup deletes any old file there that matches its naming pattern (such as your own `wilga-family.wav`), not only files the server wrote.

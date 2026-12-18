# HTTP API reference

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
| `/mcp` | MCP, Streamable HTTP (see [mcp.md](mcp.md)) |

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
| `speed` | `DEFAULT_SPEED` (`1.1`) | 0.25 to 4; larger is faster, `1` is Wilga's own pace. Missing or `null` means `DEFAULT_SPEED` ([Speed](configuration.md#speed)) |
| `pitch_shift` | `0.0` | -1 to 1, added to the log of the pitch (about 0.058 per semitone) |
| `pitch_range` | `1.0` | 0 to 2, scales pitch movement |
| `sentence_gap` | `0.15` | 0 to 5 seconds of silence between sentences. Each sentence keeps 0.06 s of silence before and after its speech on top of this |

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

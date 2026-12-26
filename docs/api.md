# HTTP API reference

The examples use `http://127.0.0.1:8000` and assume `API_KEY` is set in your shell. Every request except `GET /healthz` and `GET /playground` needs the key as a Bearer token, unless the server runs [without a key on loopback](install.md#without-docker-uvx). Settings named in `CAPITALS` are environment variables, described in [configuration.md](configuration.md).

## HTTP API

| Endpoint | Description |
|---|---|
| `POST /v1/audio/speech` | Synthesize speech (alias `POST /audio/speech`) |
| `GET /v1/audio/voices` | Voices with their language |
| `GET /v1/models` | One model, `wilga`, in OpenAI's list format |
| `GET /v1/audio/models` | The same model in the format Open WebUI reads |
| `GET /healthz` | `200 {"status":"ok"}` when the server is ready; no key needed. The server accepts connections only after the models are loaded, so retry refused or reset connections until it answers 200 |
| `GET /` | Redirects to `/playground`; no key needed |
| `GET /playground` | A page to try the voices in a browser: text, voice, speed, play, download and the same request as `curl`. No key needed to open it; you type the key into the page, which sends it only to this server. It sends no `speed` until you move the slider. Self-contained, so it works offline |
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
| `model` | required | Ignored, except when `voice` is missing: `wilga` (the id `GET /v1/models` lists) then means the default voice, and a voice name such as `dorota` means that voice |
| `input` | required | Text, at most `MAX_INPUT_CHARS` characters |
| `voice` | `DEFAULT_VOICE`, or the value of `model` if that is a voice | A Wilga voice. OpenAI names (`alloy`, `ash`, `ballad`, `cedar`, `coral`, `echo`, `fable`, `marin`, `nova`, `onyx`, `sage`, `shimmer`, `verse`) get `DEFAULT_VOICE`, or the voice `VOICE_ALIASES` gives them; other unknown names get 404 |
| `response_format` | `wav` | `wav`, `pcm` (16-bit signed little-endian mono), `mp3` or `opus` (in Ogg). `format` is accepted as an alias |
| `speed` | `1.1`; `nela` `1.35` | 0.25 to 4; larger is faster, `1` is Wilga's own pace. Missing or `null` means `DEFAULT_SPEED` if it is set, else the default of the voice ([Speed](configuration.md#speed)) |
| `pitch_shift` | `0.0` | -1 to 1, added to the log of the pitch (about 0.058 per semitone) |
| `pitch_range` | `1.0` | 0 to 2, scales pitch movement |
| `sentence_gap` | `0.15` | 0 to 5 seconds of silence between sentences. Each sentence keeps 0.02 s of silence before and after its sound on top of this. Next to a [sound tag](../README.md#sounds-polish-voice-nela) the pauses of the sound are used instead |
| `sound_seed` | random | An integer that repeats the choice of takes for [sound tags](../README.md#sounds-polish-voice-nela) such as `[śmiech]` (voice `nela` only, non-commercial) |

### Voices

The language follows from the voice; the voices are listed in the [README](../README.md#voices). `DEFAULT_VOICE` (by default `marta` if `pl` is the first of `LANGUAGES`, else `emma`) is the voice when the MCP tool `speak` gets none. The voice of a speech request is found like this:

| Request | Voice |
|---|---|
| `voice` is a Wilga voice (`marta`) | that voice, whatever `model` says |
| `voice` is an OpenAI name (`alloy`) | the voice `VOICE_ALIASES` gives it, else `DEFAULT_VOICE` |
| no `voice`, `model` is `wilga` | `DEFAULT_VOICE` |
| no `voice`, `model` is a Wilga voice (`emma`; Open WebUI sends it that way) | that voice |
| no `voice`, `model` is an OpenAI name | as for `voice` above |
| anything else, including `voice` set to `wilga` or to a voice of a language that is not loaded | 404 with the name in the message |

Sending `voice` is still the clearest. `GET /v1/audio/voices` and the MCP tool `list_voices` list the voices of the loaded languages.

#### Voice aliases

To let a client that only offers OpenAI's voice names pick between Wilga voices, set `VOICE_ALIASES`, for example `alloy=marta,onyx=tomasz`: a request with the voice `onyx` is then spoken by `tomasz`. It is off by default. Only OpenAI names can be aliased, so a Wilga voice always keeps its own name. A voice named on the right must belong to a loaded language: otherwise, like any other bad value (an empty side, a repeated name), the server stops at startup with a message. The MCP tools do not use aliases; they take Wilga voice names only. See [configuration.md](configuration.md).

### Streaming

Text is synthesized sentence by sentence, and audio is sent as soon as each sentence is ready, so playback can start before the whole text is done. HTTP chunks do not match sentences (an `mp3` or `opus` stream arrives in many small chunks), so play or save the stream as one continuous file. The audio is synthesized as 24 kHz mono; `wav`, `pcm` and `mp3` keep that rate, while Opus decoders usually output 48 kHz. A streamed `wav` has a header with unknown length, which players and ffmpeg accept.

### Errors

Errors of the HTTP API are JSON `{"detail": "..."}`:

| Status | When |
|---|---|
| 400 | Invalid body, empty or too long `input`, unsupported format (`aac` and `flac` included), value out of range |
| 401 | Missing or wrong key, or more than one `Authorization` header |
| 403 | `/mcp` called with an `Origin` that is not in `ALLOWED_ORIGINS`, or, on a server without a key, a host name that is not `localhost` or a loopback address |
| 404 | Unknown voice |
| 503 | No usable `API_KEY` configured on an address other than loopback, or the queue is full (then with `Retry-After`) |

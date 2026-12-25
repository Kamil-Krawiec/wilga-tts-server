# Listen

This server made all the clips except the Piper comparison recording, and none is edited afterwards. The page has [every voice](#all-voices) reading the same sentence, a [technical text](#technical-text) that is also our pronunciation audit, [Wilga next to Piper](#wilga-and-piper) on the same paragraph, and three short [podcasts](#podcasts). All clips are mono mp3 at 64 kbit/s.

The laughs and sighs of `nela` have [their own page (Beta)](../sounds.md), with samples.

## All voices

One short clip per voice, made with the server's default settings. The Polish clips also show how numbers and times are read out.

| Voice | Language | Sample |
|---|---|---|
| `dorota` | pl | [pl-dorota.mp3](pl-dorota.mp3) |
| `marta` (default) | pl | [pl-marta.mp3](pl-marta.mp3) |
| `zosia` | pl | [pl-zosia.mp3](pl-zosia.mp3) |
| `nela` | pl | [pl-nela.mp3](pl-nela.mp3) |
| `tomasz` | pl | [pl-tomasz.mp3](pl-tomasz.mp3) |
| `kuba` | pl | [pl-kuba.mp3](pl-kuba.mp3) |
| `jerzy` | pl | [pl-jerzy.mp3](pl-jerzy.mp3) |
| `emma` (default) | en | [en-emma.mp3](en-emma.mp3) |
| `james` | en | [en-james.mp3](en-james.mp3) |
| `henry` | en | [en-henry.mp3](en-henry.mp3) |

Texts:

- Polish: "Dzień dobry! Spotkanie zaczyna się o 14:30 w sali numer 5. Czy wszyscy już są?"
- English: "Hello! This voice runs offline on a plain CPU. Shall we begin?"

### How the voice clips were made

- Server: the Docker image built from commit [`bddb5a4`](https://github.com/Kamil-Krawiec/wilga-tts-server/tree/bddb5a4), started with [`compose.yaml`](../../compose.yaml) and no settings other than `API_KEY`.
- Engine: `wilga` 0.3.0, model [`lion-ai/wilga`](https://huggingface.co/lion-ai/wilga/tree/21dc156d4550354d88b2d47da02da6f18b86a87c) at revision `21dc156`, onnxruntime 1.32.0.
- Request: `POST /v1/audio/speech` with `response_format: mp3`; `speed`, `pitch_shift`, `pitch_range` and `sentence_gap` left at their defaults (1.1, 0, 1, 0.15).
- Encoding: the server's own ffmpeg pipe (ffmpeg 7.1 from Debian, `libmp3lame` at 64 kbit/s), mono, 24 kHz. The files are not edited afterwards.

To make them again with a running server (see the [README](../../README.md#quick-start)), run this in this directory:

```sh
PL='Dzień dobry! Spotkanie zaczyna się o 14:30 w sali numer 5. Czy wszyscy już są?'
EN='Hello! This voice runs offline on a plain CPU. Shall we begin?'
for voice in dorota marta zosia nela tomasz kuba jerzy; do
  curl -sSf http://127.0.0.1:8000/v1/audio/speech -H "Authorization: Bearer $API_KEY" \
    -H "Content-Type: application/json" -o "pl-$voice.mp3" \
    -d "{\"model\": \"wilga\", \"voice\": \"$voice\", \"input\": \"$PL\", \"response_format\": \"mp3\"}"
done
for voice in emma james henry; do
  curl -sSf http://127.0.0.1:8000/v1/audio/speech -H "Authorization: Bearer $API_KEY" \
    -H "Content-Type: application/json" -o "en-$voice.mp3" \
    -d "{\"model\": \"wilga\", \"voice\": \"$voice\", \"input\": \"$EN\", \"response_format\": \"mp3\"}"
done
```

The model does not give bit-identical audio on every run, so new files will differ slightly.

## Technical text

The kind of text a coding agent says: names, a version, an IP address, a date, a time, a price and a percentage, read by `marta`. The server does no text normalization yet, so this clip is also our pronunciation audit. The text was written once and is not changed to make the result sound better.

| Voice | Audio |
|---|---|
| `marta` | [tech-text-pl.mp3](tech-text-pl.mp3) |

Text:

> Kod jest w repozytorium GitHub, a obraz Docker uruchamia aplikację FastAPI na serwerze VPS. Wersja v0.3.0 działa pod adresem 192.168.1.100. Aktualizacja jest zaplanowana na 18.12.2026 o 14:30. Plan kosztuje 3,99 zł miesięcznie, a dostępność wynosi 99,95%.

Things to listen for: GitHub, Docker, FastAPI, VPS, v0.3.0, 192.168.1.100, 18.12.2026, 14:30, 3,99 zł, 99,95%.

## Wilga and Piper

The same Polish paragraph (the "paragraph" text of [`scripts/bench.py`](../../scripts/bench.py)) read by Wilga through this server and by [Piper](https://github.com/OHF-Voice/piper1-gpl) with the Polish voice that [piper-tts-http-server](https://github.com/Kamil-Krawiec/piper-tts-http-server) uses. Each engine runs with its own default settings, so the clips differ in length; speed is compared in [Benchmarks](../benchmarks.md).

| Engine | Voice | Audio |
|---|---|---|
| Wilga | `marta` | [compare-wilga.mp3](compare-wilga.mp3) |
| Piper | `pl_PL-gosia-medium` | [compare-piper.mp3](compare-piper.mp3) |

Text:

> Wilga to średniej wielkości ptak śpiewający, którego samiec ma jaskrawożółte upierzenie i czarne skrzydła. Mimo tak wyrazistych barw trudno go zobaczyć, bo większość czasu spędza wysoko w koronach drzew. Znacznie łatwiej go usłyszeć: fletowy, melodyjny gwizd niesie się daleko po lesie i parku. Wilgi przylatują do Polski późną wiosną, zwykle w maju, a już pod koniec lata wyruszają w długą podróż do Afryki.

### How the technical and comparison clips were made

- Wilga (`tech-text-pl.mp3`, `compare-wilga.mp3`): the Docker image with the server code of commit [`52c34fb`](https://github.com/Kamil-Krawiec/wilga-tts-server/tree/52c34fb), started with no settings other than `API_KEY`; `wilga` 0.3.0, model `lion-ai/wilga` at revision `21dc156`, onnxruntime 1.32.0. Request: `POST /v1/audio/speech` with `voice: marta` and `response_format: mp3`, everything else at its default (speed 1.1). Encoded by the server's ffmpeg pipe (ffmpeg 7.1 from Debian, `libmp3lame`), 24 kHz.
- Piper (`compare-piper.mp3`): `piper-tts` 1.9.2 with onnxruntime 1.32.0, voice `pl/pl_PL/gosia/medium/pl_PL-gosia-medium.onnx` from [`rhasspy/piper-voices`](https://huggingface.co/rhasspy/piper-voices/tree/614fc090ceb399b07c52e6c9e4c8cc6523a44b9f) at revision `614fc09` (the same as in the benchmarks), `PiperVoice.synthesize_wav` with the voice's default settings, 22.05 kHz. The WAV was encoded with ffmpeg 7.0.2 (`-ac 1 -c:a libmp3lame -b:a 64k`).

To make the Wilga clips again with a running server, run this in this directory:

```sh
TECH='Kod jest w repozytorium GitHub, a obraz Docker uruchamia aplikację FastAPI na serwerze VPS. Wersja v0.3.0 działa pod adresem 192.168.1.100. Aktualizacja jest zaplanowana na 18.12.2026 o 14:30. Plan kosztuje 3,99 zł miesięcznie, a dostępność wynosi 99,95%.'
PARA='Wilga to średniej wielkości ptak śpiewający, którego samiec ma jaskrawożółte upierzenie i czarne skrzydła. Mimo tak wyrazistych barw trudno go zobaczyć, bo większość czasu spędza wysoko w koronach drzew. Znacznie łatwiej go usłyszeć: fletowy, melodyjny gwizd niesie się daleko po lesie i parku. Wilgi przylatują do Polski późną wiosną, zwykle w maju, a już pod koniec lata wyruszają w długą podróż do Afryki.'
for pair in "tech-text-pl.mp3:$TECH" "compare-wilga.mp3:$PARA"; do
  curl -sSf http://127.0.0.1:8000/v1/audio/speech -H "Authorization: Bearer $API_KEY" \
    -H "Content-Type: application/json" -o "${pair%%:*}" \
    -d "{\"model\": \"wilga\", \"voice\": \"marta\", \"input\": \"${pair#*:}\", \"response_format\": \"mp3\"}"
done
```

## Podcasts

Three short podcasts made with the MCP tool `speak_dialogue` (see [podcast.md](../podcast.md)), each with its subtitles:

| Language | Voices | Audio | Subtitles | Script |
|---|---|---|---|---|
| Polish | `marta`, `tomasz` | [podcast-pl.mp3](podcast-pl.mp3) | [podcast-pl.srt](podcast-pl.srt) | [podcast-pl.json](podcast-pl.json) |
| English | `emma`, `james` | [podcast-en.mp3](podcast-en.mp3) | [podcast-en.srt](podcast-en.srt) | [podcast-en.json](podcast-en.json) |
| Polish · [Wilga demo](../live-voice.md#transcript-polish) | `marta`, `tomasz` | [podcast-demo-pl.mp3](podcast-demo-pl.mp3) | [podcast-demo-pl.srt](podcast-demo-pl.srt) | [podcast-demo-pl.json](podcast-demo-pl.json) |

- Server: for the demo, commit [`f4e6edd`](https://github.com/Kamil-Krawiec/wilga-tts-server/tree/f4e6edd) over MCP stdio. For the first two recordings, the Docker image built from commit [`9702ecb`](https://github.com/Kamil-Krawiec/wilga-tts-server/tree/9702ecb), started with [`compose.yaml`](../../compose.yaml) and no settings other than `API_KEY`.
- Engine: `wilga` 0.3.0, model `lion-ai/wilga` at revision `21dc156`, onnxruntime 1.32.0; ffmpeg 9.0.2 for the demo and Debian ffmpeg 7.1 for the first two, `mp3` at 64 kbit/s, mono, 24 kHz.
- Request: each `.json` file holds the exact arguments of the `speak_dialogue` call; `pause_ms` and `speed` left at their defaults (300 ms, 1.1). The files are renamed from `wilga-podcast-*` and not edited otherwise.

To make them again, pass a script file's arguments to `speak_dialogue` from any MCP client, for example by asking Claude Code: *"Call the wilga-tts tool speak_dialogue with exactly the arguments in docs/samples/podcast-pl.json."*

## License

These recordings, except the Piper clip, are generated by the Wilga model, whose code, models and front-end data are CC BY-NC 4.0. This project releases all of them, the Piper clip included, under the same license, [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): **non-commercial use only**. The MIT license of this repository does not cover them. Attribution: Wilga model, see its [licence and attribution section](https://huggingface.co/lion-ai/wilga/blob/21dc156d4550354d88b2d47da02da6f18b86a87c/README.md#L211-L217) (the English voices are trained on Hi-Fi TTS, CC BY 4.0, made from LibriVox recordings). More in [NOTICE.md](../../NOTICE.md). The Piper clip uses the voice `pl_PL-gosia-medium`; see its [model card](https://huggingface.co/rhasspy/piper-voices/blob/614fc090ceb399b07c52e6c9e4c8cc6523a44b9f/pl/pl_PL/gosia/medium/MODEL_CARD) (dataset CC0, fine-tuned from a Hi-Fi TTS voice, CC BY 4.0).

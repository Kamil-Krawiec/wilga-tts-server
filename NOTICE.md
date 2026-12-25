# Third-party notices

The source code of this repository is licensed under the MIT License (see [LICENSE](LICENSE)). The MIT license covers **only our code**. The components below have their own licenses.

## Wilga: CC BY-NC 4.0 (non-commercial)

The code, the models and the front-end data of the Wilga text-to-speech model (the `wilga` Python package and the weights it downloads) are licensed under [Creative Commons Attribution-NonCommercial 4.0 International](https://creativecommons.org/licenses/by-nc/4.0/). The training datasets and bundled resources keep their own licenses, as listed in the model card: Hi-Fi TTS (CC BY 4.0, the English voices), MC Speech (CC0), CMUdict (BSD-2-Clause, included) and PoliMorf (BSD-2-Clause, two tables of the Polish front end are derived from it).

- The Docker image of this project and the model weights downloaded at first start are for **non-commercial use only**.
- This project treats audio generated with Wilga voices as non-commercial too. The samples in [docs/samples/](docs/samples/README.md) and the voice audio of the demo video, [docs/media/wilga-demo.mp4](docs/media/wilga-demo.mp4) (Polish voices and `emma`, an English voice trained on Hi-Fi TTS), are released under CC BY-NC 4.0. The background music of the video was generated with AI.
- One of those samples, `compare-piper.mp3`, is made with Piper and its voice `pl_PL-gosia-medium` for comparison and is released under the same license; its credits are in the [samples' license section](docs/samples/README.md#license).
- Attribution: the [licence and attribution section of the Wilga model card](https://huggingface.co/lion-ai/wilga/blob/21dc156d4550354d88b2d47da02da6f18b86a87c/README.md#L211-L217) (revision `21dc156`), lines 211–217, is the source of the categories above. Model: <https://huggingface.co/lion-ai/wilga>. Package: <https://pypi.org/project/wilga/>. Check these pages for the authoritative license text and credits.

## Sounds: AI generated, non-commercial

The clips in [`src/wilga_tts_server/sounds/`](src/wilga_tts_server/sounds/) (laughs, chuckles, sighs and sounds of relief, inserted for tags such as `[śmiech]` and only for the voice `nela`) are AI generated. No recording of a real person was used. Their voice reference is the Wilga voice `nela` (package `wilga` 0.3.0, model [lion-ai/wilga](https://huggingface.co/lion-ai/wilga), CC BY-NC 4.0, credits above), so treat the clips and audio that contains them as **non-commercial** under CC BY-NC 4.0, naming the Wilga authors and saying what was changed. This is a cautious reading, not legal advice.

Models used to make them:

| Model | License of the weights | Used for |
|---|---|---|
| [openbmb/VoxCPM2](https://huggingface.co/openbmb/VoxCPM2) | Apache-2.0 | `smiech_03`, `smiech_09`, `chichot_08`, `westchnienie_10`, `westchnienie_11`, `ulga_11`; source voices made from a text description |
| [inclusionAI/Ming-3.0-tts-0.5B](https://huggingface.co/inclusionAI/Ming-3.0-tts-0.5B) | MIT | `chichot_14`, `chichot_16`, `chichot_25`, `westchnienie_04`, `ulga_01` |
| [Edge0/Audio8-TTS-Realistic-Air](https://huggingface.co/Edge0/Audio8-TTS-Realistic-Air) | Apache-2.0 | `ulga_13` |
| [ResembleAI/chatterbox](https://huggingface.co/ResembleAI/chatterbox) (S3Gen) | MIT | changing the timbre; it adds an inaudible Perth watermark |
| [openai/whisper-large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) | MIT | cutting only |
| [MIT/ast-finetuned-audioset-10-10-0.4593](https://huggingface.co/MIT/ast-finetuned-audioset-10-10-0.4593) | BSD-3-Clause | first selection only |

The clips were then cut, faded, leveled and resampled to 24 kHz.

## tiny-voca: Apache-2.0

The [Wilga model card](https://huggingface.co/lion-ai/wilga/blob/21dc156d4550354d88b2d47da02da6f18b86a87c/README.md#L179-L186) states that Wilga's architecture builds on [tiny-voca](https://huggingface.co/n4ze3m/tiny-voca), licensed under the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0), and that no weights come from it. Check the upstream project for its copyright notice and credits.

## piper-tts-http-server: MIT

Parts of this server are adapted from [piper-tts-http-server](https://github.com/Kamil-Krawiec/piper-tts-http-server), licensed under the [MIT License](https://github.com/Kamil-Krawiec/piper-tts-http-server/blob/9eccf27ebf454a56d25e1e7255b2e2f36c30c017/LICENSE). Sources, at commit `9eccf27`:

- Bearer auth middleware ([`server.py` L50–L77](https://github.com/Kamil-Krawiec/piper-tts-http-server/blob/9eccf27ebf454a56d25e1e7255b2e2f36c30c017/server.py#L50-L77)) and its tests ([`tests/test_server_e2e.py` L255–L329](https://github.com/Kamil-Krawiec/piper-tts-http-server/blob/9eccf27ebf454a56d25e1e7255b2e2f36c30c017/tests/test_server_e2e.py#L255-L329)): adapted in `src/wilga_tts_server/api.py` and `tests/test_api.py`.
- OpenAI request model with `model` as the voice fallback and the `format` alias ([`server.py` L87–L163](https://github.com/Kamil-Krawiec/piper-tts-http-server/blob/9eccf27ebf454a56d25e1e7255b2e2f36c30c017/server.py#L87-L163)): adapted in `src/wilga_tts_server/api.py`.
- ffmpeg conversion ([`server.py` L279–L331](https://github.com/Kamil-Krawiec/piper-tts-http-server/blob/9eccf27ebf454a56d25e1e7255b2e2f36c30c017/server.py#L279-L331)): reworked into a streaming pipe in `src/wilga_tts_server/synthesis.py`.
- Socket activation with `--sd-activate` ([`server.py` L502–L526](https://github.com/Kamil-Krawiec/piper-tts-http-server/blob/9eccf27ebf454a56d25e1e7255b2e2f36c30c017/server.py#L502-L526)): adapted in `src/wilga_tts_server/__main__.py`. The systemd units in [`systemd/`](systemd/) link their sources in their headers.
- CI workflow ([`.github/workflows/tests.yml` L1–L27](https://github.com/Kamil-Krawiec/piper-tts-http-server/blob/9eccf27ebf454a56d25e1e7255b2e2f36c30c017/.github/workflows/tests.yml#L1-L27)): the starting point of `.github/workflows/ci.yml`.

## Other dependencies

Python dependencies (FastAPI, uvicorn, the `mcp` SDK and others) keep their own licenses, available from their packages. ffmpeg is used as an external program through a pipe and is licensed by its own authors.

## Disclaimer

This is an independent, unofficial community project, not affiliated with or endorsed by the Wilga authors.

# Benchmarks

Two kinds of numbers live here, and they are kept apart:

- **Claimed by the creators**: what the authors of Wilga and Piper publish, with a link to the source. We did not reproduce these.
- **Measured by us**: output of [`scripts/bench.py`](../scripts/bench.py) on a named machine, with its full hardware.

In short: on both measured machines (a 2-vCPU x86_64 VPS and an Apple M1 Pro laptop), Wilga synthesizes many times faster than real time, at a speed close to Piper's and with less peak RAM. The first audio of a request arrives after its first sentence instead of after the whole text. Under concurrent load, requests share the CPU sentence by sentence, so a short request does not wait for a long one to finish.

## How to run

```sh
uv sync
uv run scripts/bench.py                  # full run, about 2 minutes on 2 cores
uv run scripts/bench.py --quick          # for PRs: no 4096-character text, fewer repeats
uv run --with piper-tts==1.9.2 scripts/bench.py --engine piper   # Piper, same texts and metrics
```

The script is run by hand and never in CI. It prints Markdown that can be pasted here. `WILGA_THREADS`, `MAX_CONCURRENT_SYNTHESIS`, `MAX_QUEUE` and `DATA_DIR` are read from the environment, as in the server. `LANGUAGES` defaults to `pl` here because the texts are Polish. The first run downloads the models.

What it measures:

- **Path.** Requests go through the server's `Engine` in the benchmark process: sentence split, semaphore, queue and 16-bit PCM encoding. HTTP is not included.
- **Texts.** Our own Polish texts: a short sentence (58 characters), a paragraph (408 characters, 4 sentences) and a long text of 4096 characters (the default `MAX_INPUT_CHARS`). The voice is pinned to `dorota` for Wilga and `gosia` for Piper, whatever `DEFAULT_VOICE` says, and printed as "Voice". The full runs below were made before that line existed. They used the same voices (`LANGUAGES=pl`, no `DEFAULT_VOICE`).
- **First audio.** Time from the request to the first audio chunk, which is the first sentence.
- **RTF** (real-time factor). Synthesis time divided by the length of the audio. "Real time" is 1 / RTF: 20× means 1 s of work gives 20 s of speech. Voices speak at different rates, so between engines compare the wall time for the same text too.
- **Throughput.** N requests for the paragraph are started at once, for N = 1, 2 and 4. Throughput is seconds of audio produced per second of wall time.
- **Peak RAM.** Peak resident set size of the process: after the imports, after the model load, and at the end. Not available on Windows.
- **CPU used elsewhere** (Linux only). Share of the machine's CPU time during the measurement used by other processes or stolen by the hypervisor. A run with a high value is disturbed and should be repeated.

The single-request tables show medians of 5 runs (3 with `--quick`). The concurrency tables cover 3 rounds (1 with `--quick`).

## Claimed by the creators

### Wilga

From the [model card](https://huggingface.co/lion-ai/wilga/blob/21dc156d4550354d88b2d47da02da6f18b86a87c/README.md#L173-L175) (revision `21dc156`, the one we measured):

> Text to audio with the Python package, ONNX Runtime on 4 CPU threads: **~70× faster than real time** in both languages (~2.5× faster than v0.2.1 thanks to the neural iSTFT vocoder, and 24.2 MB instead of 32.6 MB). The front end takes about 1 ms per Polish and 10 ms per English sentence in Python, and 0.5 ms and 5 ms in WebAssembly.

The same card gives 5.95M parameters and 24 MB of ONNX per language, at 24 kHz. It does not name the CPU or the texts.

### Piper

The [Piper README](https://github.com/OHF-Voice/piper1-gpl/blob/d38c23a6bfcd8f35341a01f44136883a622402bd/README.md#L3) calls Piper "a fast and local neural text-to-speech engine" but gives no number. The [model card of `pl_PL-gosia-medium`](https://huggingface.co/rhasspy/piper-voices/blob/614fc090ceb399b07c52e6c9e4c8cc6523a44b9f/pl/pl_PL/gosia/medium/MODEL_CARD) gives 22,050 Hz and "medium" quality, with no speed figure.

## Measured by us

### Machine 1: VPS, AMD EPYC 9354P, 2 vCPU

A shared VPS with other workloads on it. Steal time from neighbours is part of the result.

#### Wilga, default settings

Measured with v0.3.0, at speed 1.0 and without the trimming of Wilga's sentence padding. Since then the default speed is 1.1, so the same text gives about 12% less audio and takes about as much less time: a quick run of the paragraph gave 30.61 s of audio before and 26.98 s after, at the same real-time factor within noise.

- Date: 2026-12-17 14:38 UTC
- CPU: AMD EPYC 9354P 32-Core Processor
- Cores: 2 logical, 2 usable by this process
- RAM: 7.8 GiB
- OS: Linux-6.8.0-147-generic-x86_64-with-glibc2.39
- Architecture: x86_64
- Python: 3.12.3
- Engine: wilga 0.3.0, model lion-ai/wilga@21dc156, onnxruntime 1.32.0
- Settings: WILGA_THREADS=2, MAX_CONCURRENT_SYNTHESIS=1, MAX_QUEUE=8, LANGUAGES=pl
- Mode: full; runs per text: 5, rounds per concurrency level: 3
- Model load and warm-up: 0.6 s
- CPU used elsewhere during the measurement: 0% by other processes, 3% hypervisor steal
- Peak RAM (MiB): 47 after imports, 137 after model load, 318 at the end
- Load average (1, 5, 15 min): 1.97 1.81 1.47 before, 2.00 1.88 1.54 after

One request at a time (medians):

| Text | Characters | Audio (s) | First audio (s) | Total (s) | RTF | Real time |
|---|---|---|---|---|---|---|
| short | 58 | 4.01 | 0.219 | 0.219 | 0.055 | 18.3× |
| paragraph | 408 | 30.61 | 0.392 | 1.562 | 0.051 | 19.6× |
| long | 4096 | 298.23 | 0.374 | 15.307 | 0.051 | 19.5× |

Concurrent requests, each the paragraph:

| Concurrent requests | Rounds | Wall per round (s) | Throughput (audio s per s) | First audio, median (s) | First audio, max (s) |
|---|---|---|---|---|---|
| 1 | 3 | 1.63 | 19.3× | 0.390 | 0.414 |
| 2 | 3 | 3.34 | 18.2× | 0.610 | 0.923 |
| 4 | 3 | 6.50 | 18.8× | 0.948 | 1.656 |

With both languages loaded (`LANGUAGES=pl,en`, the server default; `--quick` run on 2026-12-17 14:51 UTC, voice `dorota`), peak RAM was 226 MiB after model load and 324 MiB at the end. With Polish only it was 137 and 318 MiB.

#### Piper, same machine and settings

- Date: 2026-12-17 14:36 UTC
- CPU: AMD EPYC 9354P 32-Core Processor
- Cores: 2 logical, 2 usable by this process
- RAM: 7.8 GiB
- OS: Linux-6.8.0-147-generic-x86_64-with-glibc2.39
- Architecture: x86_64
- Python: 3.12.3
- Engine: piper-tts 1.9.2, voice pl_PL-gosia-medium.onnx from rhasspy/piper-voices@614fc09, onnxruntime 1.32.0
- Settings: WILGA_THREADS=2, MAX_CONCURRENT_SYNTHESIS=1, MAX_QUEUE=8, LANGUAGES=pl
- Mode: full; runs per text: 5, rounds per concurrency level: 3
- Model load and warm-up: 0.6 s
- CPU used elsewhere during the measurement: 0% by other processes, 3% hypervisor steal
- Peak RAM (MiB): 43 after imports, 180 after model load, 573 at the end
- Load average (1, 5, 15 min): 1.64 1.69 1.39 before, 1.97 1.81 1.47 after

One request at a time (medians):

| Text | Characters | Audio (s) | First audio (s) | Total (s) | RTF | Real time |
|---|---|---|---|---|---|---|
| short | 58 | 3.89 | 0.217 | 0.217 | 0.056 | 17.7× |
| paragraph | 408 | 28.22 | 0.427 | 1.822 | 0.065 | 15.5× |
| long | 4096 | 279.14 | 0.404 | 16.091 | 0.058 | 17.3× |

Concurrent requests, each the paragraph:

| Concurrent requests | Rounds | Wall per round (s) | Throughput (audio s per s) | First audio, median (s) | First audio, max (s) |
|---|---|---|---|---|---|
| 1 | 3 | 1.62 | 17.3× | 0.412 | 0.422 |
| 2 | 3 | 3.19 | 17.8× | 0.563 | 0.881 |
| 4 | 3 | 6.22 | 18.3× | 0.950 | 1.691 |

#### Wilga compared with Piper

Both ran through the same `Engine` with the same texts, 2 ONNX Runtime threads and one synthesis at a time. Piper's voice is the one [piper-tts-http-server](https://github.com/Kamil-Krawiec/piper-tts-http-server) uses. Ranges cover all clean full runs (Wilga: 3 runs, Piper: 2 runs).

| | Wilga 0.3.0 (`dorota`) | Piper 1.9.2 (`pl_PL-gosia-medium`) |
|---|---|---|
| Audio seconds per wall second, long text | 18.7–19.5× | 17.0–17.3× |
| Wall time, long text (s) | 15.3–15.9 | 16.1–16.4 |
| Audio length, long text (s) | 298.2 | 278.9–279.1 |
| First audio, short sentence (s) | 0.21–0.22 | 0.22–0.24 |
| First audio, long text (s) | 0.37–0.42 | 0.40 |
| Throughput, 4 concurrent requests | 18.1–19.5× | 17.9–18.3× |
| Peak RAM, one Polish voice (MiB) | 318 | 573–576 |
| Sample rate | 24 kHz | 22.05 kHz |

On the long text Wilga produces 18.7–19.5 s of audio per wall second and Piper 17.0–17.3 s. Part of that gap is speaking rate: for the same 4096 characters Wilga's voice speaks for 298 s and Piper's for 279 s. The wall time for the same text differs by only about 5% (1–7% across runs). First audio, including the whole short sentence, is the same within noise. Wilga's process needs about 255 MiB less peak RAM. This compares speed and memory only, not voice quality.

#### Settings on this machine

Full runs on the same machine, one row per run. RT = real time.

| WILGA_THREADS | MAX_CONCURRENT_SYNTHESIS | Long text, RT | First audio, paragraph (s) | Throughput, 1 / 2 / 4 requests | First audio max, 4 requests (s) | Peak RAM (MiB) |
|---|---|---|---|---|---|---|
| 2 (default) | 1 (default) | 19.3× | 0.390 | 19.2× / 19.8× / 19.5× | 1.52 | 318 |
| 2 (default) | 1 (default) | 18.7× | 0.384 | 17.3× / 19.3× / 18.1× | 1.88 | 318 |
| 2 (default) | 1 (default) | 19.5× | 0.392 | 19.3× / 18.2× / 18.8× | 1.66 | 318 |
| 1 | 1 | 13.9× | 0.578 | 12.8× / 13.6× / 13.6× | 2.23 | 319 |
| 1 | 2 | 13.3× | 0.548 | 14.0× / 21.0× / 25.3× | 1.40 | 342 |
| 1 | 2 | 13.4× | 0.569 | 12.9× / 21.8× / 23.1× | 1.43 | 329 |
| 1 | 2 | 13.5× | 0.549 | 14.1× / 24.2× / 24.2× | 1.69 | 333 |
| 2 | 2 | 19.2× | 0.375 | 20.0× / 18.2× / 19.1× | 1.65 | 332 |

One more run with the default settings is left out. Its concurrency part was clearly disturbed: 14.2× and 13.1× at 1 and 2 requests, against 17–20× in the three clean runs. Its single-request numbers matched the clean runs.

With the default settings and **8** concurrent paragraph requests (`MAX_QUEUE`), measured with the script's `measure()` over 3 rounds, throughput was 18.5×. First audio had a median of 1.77 s and a maximum of 3.33 s.

### Machine 2: the maintainer's MacBook, Apple M1 Pro, 8 cores

A laptop, not a server. One run per engine at default settings, no reruns. Only the summary of the run is recorded here, not the full tables of machine 1: the short and paragraph texts, the concurrency tables and the model load time are not included.

- Date: 2026-12-17 UTC
- CPU: Apple M1 Pro
- Cores: 8
- RAM: 16 GiB
- OS: macOS 26.6.1
- Architecture: arm64
- Load average (1, 5, 15 min) before the run: 2.20 1.57 1.43, with 80.6% CPU idle
- CPU used elsewhere: Linux-only, so interference during the macOS run could not be assessed.
- Timings: medians of five requests for the long text (4096 characters). Peak RAM covers the full run.

| | Wilga 0.3.0 (`dorota`) | Piper 1.9.2 (`gosia`) |
|---|---|---|
| Real time, long text | 40.7× | 40.8× |
| First audio, long text (s) | 0.195 | 0.175 |
| Total, long text (s) | 7.335 | 6.843 |
| Peak RAM (MiB) | 365 | 550 |

On the long text Piper took about 6.7% less wall time (6.843 s against 7.335 s), and Wilga's process needed about 185 MiB less peak RAM. The real-time figures are within 0.1× of each other. This is one run per engine, so differences of a few percent may be noise. It compares speed and memory only, not voice quality.

## Default settings

The defaults stay as they are: `WILGA_THREADS` = number of usable cores, `MAX_CONCURRENT_SYNTHESIS=1` and `MAX_QUEUE=8`. The reasons, from machine 1:

- **`WILGA_THREADS` = cores.** With 2 threads instead of 1 (same voice, so the same audio), the long text takes 15.3–15.9 s instead of 21.4 s: about 40% more audio per second. First audio for the paragraph is 0.39 s instead of 0.55–0.58 s. One request at a time, sentence by sentence, is how Open WebUI calls the server.
- **`MAX_CONCURRENT_SYNTHESIS=1`.**
  - Two syntheses with 2 threads each gained nothing (19.1× at 4 requests), because the cores are already busy.
  - Two syntheses with 1 thread each raised throughput at 4 requests to 23–25×, against 18–19.5× (about +25%). The cost: one request alone takes 22.1–22.4 s for the long text instead of 15.3–15.9 s, and its first audio for the paragraph grows by about 45%.
  - Thread safety of one shared Wilga model is still unconfirmed.
  - So the default stays tuned for one client at a time. A server with several clients at once can try `WILGA_THREADS=1` with `MAX_CONCURRENT_SYNTHESIS` = cores, accepting that risk.
- **`MAX_QUEUE=8`.**
  - Requests take turns sentence by sentence, so first audio grows slowly with load: the maximum was 0.41 s for 1 request, 1.66 s for 4 and 3.33 s for 8.
  - Throughput does not change with load (18–19.5×).
  - Eight requests in progress still give first audio within a few seconds on 2 cores. A larger queue would only make waits longer on such a machine. A faster machine can raise it.

The reasons come from one 2-core machine. Machine 2 ran only the default settings, so it does not test them. Check them on a machine with more cores before anyone changes a default.

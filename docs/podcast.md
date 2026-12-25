# Podcasts

Your agent writes a script, and the server reads it with several voices into one audio file with subtitles, in Polish or English. The agent can work from anything it can read: a PDF, a README, a folder of code or a topic. The server only renders; it never writes or changes the script. The audio is made offline on your machine, but the script is not: it is written by your agent, so with a cloud agent (Claude Code, Codex, Cursor) the source and the script go to that agent's provider. An agent that runs a local model keeps everything on your machine.

Listen first, all made with the tool below:

| Sample | Voices | Audio | Subtitles |
|---|---|---|---|
| Polish | `marta`, `tomasz` | [podcast-pl.mp3](samples/podcast-pl.mp3) | [podcast-pl.srt](samples/podcast-pl.srt) |
| English | `emma`, `james` | [podcast-en.mp3](samples/podcast-en.mp3) | [podcast-en.srt](samples/podcast-en.srt) |
| Polish · [Wilga demo](live-voice.md#transcript-polish) | `marta`, `tomasz` | [podcast-demo-pl.mp3](samples/podcast-demo-pl.mp3) | [podcast-demo-pl.srt](samples/podcast-demo-pl.srt) |

## Make one

Connect your agent to the MCP endpoint first ([mcp.md](mcp.md#connect)). In Claude Code, with the server added as `wilga-tts`, run the prompt the server ships:

```text
/mcp__wilga-tts__podcast README.md pl 5
```

The arguments are the source (a file, a folder, a URL or a topic), the language (`pl` or `en`) and the length in minutes. The prompt tells the agent to write for a narrator, pick two voices of the language, add an intro and an outro, and then call the tool `speak_dialogue`. Any other agent works the same way if you ask it, for example: *"Make a five-minute podcast in English from this PDF with the wilga-tts tool speak_dialogue."*

The answer names both files, the length and when each line starts:

```json
{
  "path": "/home/me/wilga-tts/output/wilga-readme.mp3",
  "subtitles": "/home/me/wilga-tts/output/wilga-readme.srt",
  "duration_seconds": 100.04,
  "format": "mp3",
  "lines": ["00:00 marta", "00:10 tomasz", "00:24 marta"],
  "warnings": []
}
```

With the [compose file](install.md#docker-compose) the files are in `output` next to `compose.yaml`. The subtitles have one cue per sentence, labelled with the voice:

```text
1
00:00:00,000 --> 00:00:00,600
[marta] Dzień dobry.
```

## What to expect

Wilga reads like a narrator of an audiobook, not like two people chatting. Each voice reads its lines in turn, calmly, with a pause between lines. There is no interrupting, no talking over each other and no change of mood on request, and the only laughs and sighs are the [sounds](../README.md#sounds-polish-voice-nela) of `nela`. A script written as an interview or a lesson sounds best.

The script matters more than the settings:

- Short, complete sentences. Code, tables, links and file paths are described in words, not read out.
- Numbers, dates, versions and abbreviations written out as they are spoken (*dwa tysiące dwadzieścia sześć*, *twenty twenty-six*). Wilga writes out many of them itself and uses the context (*W 2026 roku* becomes *W dwa tysiące dwudziestym szóstym roku*, *np.* becomes *na przykład*), but not all: a version such as `v0.3.0` comes out garbled, and a bare number has to be guessed. Written-out words leave nothing to guess.
- Foreign names: the Polish voices know some English ones (*Claude Code*, *OpenAI*) and spell acronyms out (*MCP* as *em ce pe*). Other names follow Polish spelling rules, so write unusual ones as they sound.
- The subtitles are the text the voice read, word for word: there is no separate subtitle text. So a name written as it sounds (*Open Web Ju Aj* for *Open WebUI*) shows up that way in the `.srt` too. Write names in their usual spelling wherever the voice reads them well (names it knows, acronyms in capitals), and use a phonetic spelling only where it does not. If you publish the subtitles, fix those few names in the `.srt` afterwards: it is plain text, and the timings stay right.

The `podcast` prompt asks the agent for all of this. Characters a voice cannot read, such as emoji, are left out and listed in `warnings` with the line number.

**Length.** The prompt gives the agent a range of characters, not only an upper bound: the minutes you ask for times the reading rate, from 5% below to 10% above. The rate is about 1,030 characters per minute for Polish (`marta` and `tomasz`, measured on three 3,300 to 3,500 character scripts, pauses between lines included) and 1,050 for English (`emma` and `james`, one 3,400 character text), at speed 1.1. The prompt scales it with `DEFAULT_SPEED`; its four voices read at 1.1 without it (`nela`, which reads at 1.35, is not one of them). The range never goes past `MAX_DIALOGUE_CHARS`; when it would, the prompt asks for fewer minutes. In a test of the earlier prompt, which gave only "under N characters", agents wrote scripts 12 to 17% shorter than the minutes asked for. Agents count characters roughly, so expect the audio to land within about ±10% of the minutes you ask for.

## The tool

`speak_dialogue(lines, pause_ms?, speed?, format?, filename?, sound_seed?)`:

| Argument | Default | Description |
|---|---|---|
| `lines` | required | The script in order: `[{"voice": "marta", "text": "…"}, …]`. A line may add `pause_after_ms` to change the pause after it |
| `pause_ms` | `300` | Silence between lines, 0 to 5000 ms. There is none after the last line. Each sentence also keeps 0.02 s of silence before and after its sound, so 300 ms is heard as about 0.34 s of silence |
| `speed` | per voice | Speaking rate for every line, 0.25 to 4; `1` is Wilga's own pace. Without it, `DEFAULT_SPEED` if set, else each line has the default of its voice: `1.35` for `nela`, `1.1` for the others ([Speed](configuration.md#speed)) |
| `format` | from `filename`, else `wav` | `wav`, `mp3` (64 kbit/s) or `opus` |
| `filename` | a timestamp | Saved as `wilga-<filename>.<format>` and `wilga-<filename>.srt` ([Saved files](mcp.md#saved-files)) |
| `sound_seed` | random | An integer that repeats the choice of takes for the [sound tags](../README.md#sounds-polish-voice-nela) of `nela` |

The sentences of one line are 0.15 s apart. The voice sets the language of its line, so Polish and English may alternate, for example in a language lesson. Before anything is read, the server checks the voices (an unknown voice, or one whose language is not in `LANGUAGES`), the length of each line and of the whole script, the pauses, the speed and the format. Text a voice cannot read at all fails at either stage: a line of only emoji is caught before anything is read, a line of only `中文` when its turn comes. A word too long to speak, and audio over one hour, fail while reading (pauses alone over an hour are caught before). Errors about one line name it (`line 3: unknown voice 'nobody'`); errors about the whole script do not. Whenever there is an error, nothing is saved, even if earlier lines were already read. In `MCP_AUDIO_MODE=inline` the audio and the subtitles come back in the answer instead of as files.

## Limits

| Limit | Default | Setting |
|---|---|---|
| All lines together | 20,000 characters, about 18 to 20 minutes of audio | `MAX_DIALOGUE_CHARS` |
| One line | 4,096 characters | `MAX_INPUT_CHARS` |
| Pause after a line | 0 to 5,000 ms | |
| Audio, pauses included | 1 hour (173 MB as raw 16-bit PCM) | |

The whole dialogue is held in memory until it is saved, on top of the server itself (with both languages, [226 MiB after loading the models and 324 MiB at peak](benchmarks.md#measured-by-us) in our benchmark). For an hour of audio saved as a file, we measured a peak of 181 MB of Python allocations for `wav` and 245 MB for `mp3`, which holds the raw PCM and the encoded file at once (stub voice, `tracemalloc`). With `MCP_AUDIO_MODE=inline` the file also travels in base64 inside the JSON answer, which takes several more copies of it, so keep long podcasts in `file` mode.

A dialogue counts as one request in the queue (`MAX_QUEUE`), and each of its sentences waits its turn like any other, so a long podcast does not block Open WebUI or a short `speak`: they take turns sentence by sentence.

## How long it takes

The server renders the whole dialogue before it answers. In our [benchmarks](benchmarks.md#measured-by-us) Wilga makes about 19 seconds of speech per second on a 2-vCPU VPS (machine 1) and about 40 on an Apple M1 Pro (machine 2). Measured on machine 1 for this page, with the default settings (speed 1.1, 300 ms pauses), one run each:

| Dialogue | Audio | Render time | Real time |
|---|---|---|---|
| 20 Polish lines, 18,865 characters, `dorota` and `tomasz`, `mp3` | 19.3 min | 68.0 s | 17× |
| 4 lines, Polish and English, `dorota` and `james`, `wav` / `mp3` | 3.7 min | 10.2 s / 13.0 s | 21.9× / 17.2× |
| The same 4 lines, `wav`, through the Docker image (3 calls) | 3.7 min | 11.8–12.1 s | 18.4–18.9× |

So a podcast of the maximum length takes a little over a minute on two cores. The cost of encoding `mp3` varied from run to run on this shared machine (0 to 3 s here). We did not time a dialogue on the M1 Pro. Other requests at the same time slow it down, as they share the CPU.

**Timeouts.** The first call after a start can take longer than the render alone: over stdio the server loads the models before it answers at all (a few seconds; on the very first start it also downloads them, see [Connect](mcp.md#connect)), and a long dialogue renders for a minute or more. Keep every timeout between the agent and the server above that:

- In Claude Code, `MCP_TOOL_TIMEOUT` (milliseconds) limits each tool call; leave it unset or set it high, for example `MCP_TOOL_TIMEOUT=600000` (10 minutes). Claude Code also has `MCP_TIMEOUT` (milliseconds) for starting a server, which matters for the first start over stdio.
- Other clients have a timeout of their own. A client written with the MCP Python SDK waits up to 5 minutes for an answer over HTTP, but when it passes its own HTTP client (for example to send the `Authorization` header), that client's timeout applies, 5 seconds by default. It then gives up with `MCPError: SSE stream ended without a response` while the server is still rendering (what then happens to the render is below). Give that client a longer timeout, for example `httpx2.AsyncClient(headers=..., timeout=600)` for `streamable_http_client(url, http_client=...)`.

The server reports progress after each line (MCP `notifications/progress`). Clients may show it, but in Claude Code it does not extend the tool timeout: `MCP_TOOL_TIMEOUT` is a hard limit on the whole call. With `MCP_TOOL_TIMEOUT=10000`, Claude Code 2.1.352 gave up on a 36-second render after 10 seconds, although progress came every 4 to 5 seconds. Without it, renders of 36 seconds and two and a half minutes came back normally. If you set `MCP_TOOL_TIMEOUT`, or your client has a short timeout of its own, keep it above the render time or ask for shorter parts.

What happens to a render the client gave up on depends on the connection. In the test above, Claude Code stopped waiting but kept the connection, so the render finished and its files appeared in `output` 26 seconds later. When the client closes the connection (it is stopped, killed or loses the network), the server stops the render after the sentence it is reading, frees its place in the queue and saves nothing: we closed a client after line 1 of 10 and no file appeared. Look in `output` before you ask for the same podcast again.

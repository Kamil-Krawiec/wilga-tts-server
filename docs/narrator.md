# Voice summaries from Claude Code and Codex

!!! note "Stable v0.4.1, not the Live Voice beta"
    This page describes the stable plugin `wilga@wilga-tts-server` (v0.4.1), which speaks in every session from its start and plays the audio itself. The [Live Voice beta](live-voice.md) (v0.5.0-beta.1, `wilga@wilga-live-beta`) works differently: Claude Code stays silent until you run `/wilga:on` in a conversation, which also starts Wilga in the background; it speaks only through that receiver.

When a coding agent finishes a task, it can say aloud, in Polish or English, what it did, and Claude Code can also tell you when it needs your permission (*"Potrzebuję Twojej zgody w projekcie shop-api."*, or with an English voice *"I need your permission in the shop-api project."*). This uses the HTTP API, not MCP. The script [`wilga-say`](../plugin/scripts/wilga-say) asks the server for the audio and plays it on your computer, so the server never needs speakers. It needs only Python 3.9 or newer and a player: `afplay` (macOS), `paplay` or `aplay` (Linux), or `ffplay` (comes with ffmpeg). It works on macOS and Linux. Python 3.9 is the floor only for this client script, so it runs on the system `python3` (such as the one macOS ships); the server itself needs Python 3.12.

The script never gets in the agent's way: it returns at once, speaks in the background and stays silent when anything fails, such as the server being down (it gives up after 15 seconds). When several sessions finish at once, they speak one after another. Without `WILGA_VOICE`, each project folder gets its own Polish voice, picked from its name, so parallel agents are easy to tell apart. For English, set `WILGA_VOICE` to `emma`, `james` or `henry`.

## Claude Code

Have the server running: on this computer, `uvx wilga-tts-server` is enough ([install](install.md#without-docker-uvx)). Install the plugin from this repository:

```sh
claude plugin marketplace add Kamil-Krawiec/wilga-tts-server
claude plugin install wilga@wilga-tts-server
```

Start a new session. That is all: Claude Code then speaks when it stops, and when it asks for a permission. The plugin also tells Claude Code to end each reply with the [summary line](#the-summary-line), so you do not edit `CLAUDE.md`.

If it stays silent, run `/wilga:test`. It says a test sentence and waits for it, then prints `OK` or why there is no sound: the server is not running at `WILGA_URL`, it wants a key, the voice is muted, there is no audio player, or `python3` is older than 3.9. `/wilga:mute` turns the voice off for every session, and on again.

A server started with `uvx wilga-tts-server` or `python -m wilga_tts_server` on `127.0.0.1` without `API_KEY` needs no key. A server with an `API_KEY`, such as the Docker image, does: give the same key to the plugin in `~/.claude/settings.json`, next to any other settings there, and start a new session:

```json
{
  "env": { "WILGA_API_KEY": "<your key>" }
}
```

The other [settings](#settings) go in the same `env` block.

## Codex

Codex calls a `notify` program when a turn ends; it has no event for permission requests, so it only speaks the summary. Download the script:

```sh
mkdir -p ~/.local/bin
curl -fsSL https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/master/plugin/scripts/wilga-say -o ~/.local/bin/wilga-say
```

Then add this line to `~/.codex/config.toml`, at the top, before any `[section]` (a line below a section header belongs to that section). Codex does not expand `~`, so give the full path:

```toml
notify = ["python3", "/home/you/.local/bin/wilga-say"]
```

`wilga-say` reads its settings from the environment Codex runs in, so if your server has an `API_KEY`, export `WILGA_API_KEY` in your shell profile. To mute, set `WILGA_MUTE=1` or run `python3 ~/.local/bin/wilga-say --mute` (the same switch as `/wilga:mute`).

## The summary line

The agent writes its own summary. In Claude Code, the plugin gives it this instruction at the start of every session (and after `/clear` or compaction), in English when `WILGA_VOICE` is an English voice, and not while muted. If you added the snippet below to `~/.claude/CLAUDE.md` for an earlier version, you can remove it. For Codex, add it to your `AGENTS.md`, in a project or for all projects (`~/.codex/AGENTS.md`):

```markdown
## Voice summary

End every final reply with one last line that starts with `🔊 ` and says in Polish, in one or two short sentences, what you did or what you need from me. It is read aloud, so write it for the ear: no code, file paths, links or Markdown.
```

With an English voice, write "in English" instead of "in Polish": the voice reads the line in its own language.

`wilga-say` speaks the last `🔊` line of the reply. A reply without one gets its first sentence read, cut to about 200 characters.

## Settings

All optional, as environment variables:

| Variable | Default | Description |
|---|---|---|
| `WILGA_URL` | `http://127.0.0.1:8000` | The server |
| `WILGA_API_KEY` | none | The server's `API_KEY`. Not needed for a server on a loopback address (such as `127.0.0.1`) without `API_KEY` |
| `WILGA_VOICE` | one per project | A [voice](../README.md#voices), Polish or English. Without it, one of the seven Polish voices, the same every time for a project folder name |
| `WILGA_SPEED` | the server's `DEFAULT_SPEED` (`1.1`) | Speech speed, as `speed` in the [speech request](api.md#speech-request) |
| `WILGA_EVENTS` | `stop,notification` | What to speak: `stop` (the summary), `notification` (permission requests, Claude Code only) |
| `WILGA_MUTE` | none | `1` keeps it silent |

To try it by hand: `python3 wilga-say --check` (the same as `/wilga:test`), `python3 wilga-say "Dzień dobry."`, or in English `WILGA_VOICE=emma python3 wilga-say "Good morning."`. Add `WILGA_API_KEY=<your key>` in front for a server with a key.

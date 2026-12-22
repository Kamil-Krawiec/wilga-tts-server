# Live Voice (beta)

Your coding agent talks to you while you work. You type a question and hear a short answer. While the agent works, it can tell you what it found, or that it needs your permission. Details stay in the chat.

- **You choose who speaks.** In Claude Code every conversation is silent until you type `/wilga:on` in it. A resumed one is silent again.
- **It speaks your language,** Polish or English, and switches when you do.
- **It runs on your machine.** The voice is made and played there, not in a cloud.

**Non-commercial use only.** The Wilga voices are [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), and this project treats the audio the same way. See [credits](../NOTICE.md).

## Install on your machine

Paste this to your agent on the computer with the speakers. It is the same for Claude Desktop (Code tab), Claude Code in VS Code or a terminal, Codex and Antigravity:

```text
Set up Wilga Live Voice, so that you can talk to me. Download this guide with curl, read all of it and follow it:
https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/v0.5.0-beta.1/plugin/INSTALL.md
```

The agent checks your computer, shows you a plan and waits for your yes. Then it installs Wilga and plays a test sentence. In Claude Code, open a **new** conversation and type `/wilga:on`.

**Do you work on a VPS over SSH?** Paste the prompt only once, on your own computer, and give the agent the SSH alias of the VPS. It prepares both. The VPS gets only a small plugin that sends text to your computer: no voices and no server. If your agent cannot log in there by itself, paste the same prompt to the agent on the VPS too.

**Codex and Antigravity (experimental)** have no `/wilga:on`: once you agree, **every** conversation there can speak.

It works on macOS and Linux, not on native Windows. So far only Claude Desktop on one Mac (M1 Pro) has been tried with real speakers, before the latest changes; everything else was tested on Linux without sound. The prompt works once the `v0.5.0-beta.1` tag is released.

## Everyday commands

Type them in a Claude Code conversation. In Codex or Antigravity, ask the agent to mute, test or shut down Wilga.

| Command | What it does |
|---|---|
| `/wilga:on` | Turns the voice on in this conversation |
| `/wilga:quiet` | Turns it on, but only for what needs you |
| `/wilga:off` | Turns it off in this conversation |
| `/wilga:stop` | Cuts what you hear now and what waits |
| `/wilga:mute` | Silences every conversation on this machine; type it again to undo |
| `/wilga:test` | Plays a test sentence, or says why it is silent |
| `/wilga:status` | Shows what runs and what is wrong |
| `/wilga:shutdown` | Stops Wilga and frees its memory |

The first time the agent wants to speak, Claude Code asks about the tool `wilga_say`. If you allow it for good, allow only `mcp__plugin_wilga_live__wilga_say`. You can undo this in `/permissions`.

## What runs in the background

Wilga starts by itself when it is needed. You keep no terminal open, and nothing starts at login. It takes about 0.5 GB of memory while it runs.

- **It stops by itself** after 10 minutes without speech. The next sentence starts it again and comes a few seconds late.
- **After `/wilga:shutdown`** it stays off until you type `/wilga:test`, `/wilga:on` or `/wilga:quiet`.

## Language and voice

English is read by `emma`. Polish is read by one voice per project folder, always the same. If you write in another language, the agent answers in English.

You can ask your agent to change this. These variables go where the agent runs, for example in the `env` block of `~/.claude/settings.json`, and work in new conversations:

| Variable | Values |
|---|---|
| `WILGA_LANGUAGE` | `auto` (default), `pl` or `en` |
| `WILGA_VOICE` | One [voice](../README.md#voices), or one for each language: `tomasz,james` |

`WILGA_LANGUAGE` decides first. Without it, a single voice also sets the language: `emma` alone means English only. A very short or mixed sentence can get the wrong voice; a fixed language prevents that.

## Update, reconnect or uninstall

**Update:** paste the installation prompt of the new version.

**Reconnect a VPS** after sleep, a restart or a network failure. Paste this on the computer with the speakers:

```text
Reconnect Wilga to my VPS. Download this guide with curl, read all of it and follow its part about reconnecting:
https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/v0.5.0-beta.1/plugin/INSTALL.md
```

**Uninstall:** paste this on the computer with the speakers:

```text
Uninstall Wilga Live Voice, also on my VPS if I use one. Download this guide with curl, read all of it and follow its uninstall part:
https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/v0.5.0-beta.1/plugin/INSTALL.md
```

The agent shows the plan first. It removes only Wilga's own files and tells you what stays. The [stable plugin](narrator.md) is not brought back; install it again if you want it.

## Problems

Start with `/wilga:test` and `/wilga:status`. They usually name the reason.

| What you see | What to do |
|---|---|
| No `/wilga:` commands | Open a new conversation. The plugin must be installed on the machine where the agent runs. A company policy can block plugins. |
| Wilga does not start | `/wilga:status` shows why. The log is `~/.wilga/service.log`; it holds no spoken text and no keys. |
| Silence from a VPS | [Reconnect it](#update-reconnect-or-uninstall). |
| You declined the permission | Type `/wilga:test`. If you saved a rule that denies the tool, first remove it in `/permissions`. |
| "Not spoken" although `/wilga:status` says "This conversation: on" | The plugin's hooks do not run (check `/hooks`), or the app does not identify the tool call. Wilga then stays silent on purpose. |
| `/wilga:status` has no "This conversation" line | The app does not tell the plugin which conversation it is, so Wilga stays silent. Please report the app and its version. |
| Some updates are not spoken | Repeated and too frequent updates are skipped on purpose. |

Every command behind the prompt is in the [guide for the agent](../plugin/INSTALL.md).

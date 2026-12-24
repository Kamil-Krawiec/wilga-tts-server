# Live Voice (beta)

Your coding agent talks to you while you work. You type a question and hear a short answer. While the agent works, it can tell you what it found, or that it needs your permission. Details stay in the chat.

- **You choose who speaks.** In Claude Code every conversation is silent until you type `/wilga:on` in it. A resumed one is silent again.
- **It speaks your language,** Polish or English, and switches when you do.
- **It runs on your machine.** The voice is made and played there, not in a cloud.

**Non-commercial use only.** The Wilga voices are [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), and this project treats the audio the same way. See [credits](../NOTICE.md).

## Demo walkthrough

1. **Hear a sample.** Check that `/healthz` returns `{"status":"ok"}`. Point an [app](clients.md) at `http://127.0.0.1:8000/v1` and try a voice in the server’s `/playground`.
2. **Turn a code review into a podcast.** [Connect Claude Code over MCP](mcp.md#connect). Ask the agent to write a two-voice review and call [`speak_dialogue`](podcast.md#the-tool). In the demo, Wilga reads the review with `nela` and `kuba`, producing one MP3 and a separate subtitle file.
3. **Hear a test result as you work (Live Voice beta).** After [installation](#install-on-your-machine), send `/wilga:on` on its own in a new conversation. Ask the agent to fix the code behind a failing test and tell you when it passes. In the demo, the agent divides the sum by the number of items instead of one fewer and reruns the test. Wilga reads the short update aloud.

**Polish podcast (57 seconds)** · [Listen to Marta and Tomasz](samples/podcast-demo-pl.mp3) · [Transcript](#transcript-polish) · [Subtitles](samples/podcast-demo-pl.srt) · [Script](samples/podcast-demo-pl.json)

## Install on your machine

Paste this to your agent on the computer with the speakers. It is the same for Claude Desktop (Code tab) and Claude Code in VS Code or a terminal:

```text
Set up Wilga Live Voice, so that you can talk to me. Download this guide with curl, read all of it and follow it:
https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/master/plugin/INSTALL.md
```

The agent checks your computer, shows you a plan and waits for your yes. Then it installs Wilga and plays a test sentence. In Claude Code, open a **new** conversation and type `/wilga:on`.

**Do you work on a VPS over SSH?** Paste the prompt only once, on your own computer, and give the agent the SSH alias of the VPS. It prepares both. The VPS gets only a small plugin that sends text to your computer: no voices and no server. If your agent cannot log in there by itself, paste the same prompt to the agent on the VPS too.

Its voice works while your SSH connection is open and comes back with it. What is said during a break is lost. This takes two lines in `~/.ssh/config`, added only with your yes.

It works on macOS and Linux, not on native Windows. So far only Claude Desktop on one Mac (M1 Pro) has been tried with real speakers, before the latest changes; everything else was tested on Linux without sound.

## Everyday commands

Type them in a Claude Code conversation, each as a message of its own. Inside a longer message they do not run; Claude Code then shows you a hint.

| Command | What it does |
|---|---|
| `/wilga:on` | Turns the voice on in this conversation |
| `/wilga:quiet` | Turns it on, but only for what needs you |
| `/wilga:off` | Turns it off in this conversation, and drops what it was saying or still had to say |
| `/wilga:stop` | Cuts what you hear now and what waits, from every conversation |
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

Only `WILGA_LANGUAGE` fixes the language. A voice is used for its own language, and the other language keeps its default voice: with `emma` alone, Polish is still read in Polish. Before you have written anything, a single voice also decides the language of the test sentence. A very short or mixed sentence can get the wrong voice; a fixed language prevents that.

## How it differs from the speaker button

The **Read aloud** button reads a reply when you click it; Live Voice lets the agent speak short sentences while it works.

| | Read aloud button | Live Voice |
|---|---|---|
| Speaks | A reply, one click each time ([user report](https://github.com/anthropics/claude-code/issues/111571)) | What it found, or that it needs your permission, without a click |
| Claude Code in | Desktop Code tab ([same report](https://github.com/anthropics/claude-code/issues/111571)); we did not find it in the [VS Code docs](https://code.claude.com/docs/en/vs-code) | Desktop Code tab, VS Code, terminal |
| Voice and languages | Your Claude account voice ([same report](https://github.com/anthropics/claude-code/issues/111571)) | Made on your computer; Polish and English; also for an agent on a VPS |

The button is enough to hear a single reply: nothing to install, and the non-commercial limit of the Wilga voices does not apply. It is not [dictation](https://code.claude.com/docs/en/voice-dictation) (you speak, it types) or a [voice call](https://code.claude.com/docs/en/desktop#talk-to-claude-in-a-voice-call) (you talk with Claude, in Desktop and on the web). Anthropic's help [mentions read aloud](https://support.claude.com/en/articles/11101966-use-voice-mode) but, as far as we found, does not describe it. Checked 22 December 2026; this changes often.

## Update or uninstall

**Update:** paste the installation prompt again. It also replaces `v0.5.0-beta.1`, whose marketplace was called `wilga-live-beta`, and the stable plugin.

**The stable plugin (v0.4.1) went silent after an update?** Live Voice took its place, and it speaks only after its own installation and `/wilga:on`. Paste the installation prompt, or [go back to v0.4.1](narrator.md#claude-code).

**Uninstall:** paste this on the computer with the speakers:

```text
Uninstall Wilga Live Voice, also on my VPS if I use one. Download this guide with curl, read all of it and follow its uninstall part:
https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/master/plugin/INSTALL.md
```

The agent shows the plan first. It removes only Wilga's own files and tells you what stays. The [stable plugin](narrator.md) is not brought back; install it again if you want it.

## Problems

Start with `/wilga:test` and `/wilga:status`. They usually name the reason.

| What you see | What to do |
|---|---|
| No `/wilga:` commands | Open a new conversation. The plugin must be installed on the machine where the agent runs. A company policy can block plugins. |
| Wilga does not start | `/wilga:status` shows why. The log is `~/.wilga/service.log`; it holds no spoken text and no keys. |
| Silence from a VPS | Connect again. `~/.wilga/bin/wilga status` on your computer says why. |
| Your SSH key has a passphrase | Ask your agent to set up `ssh-agent`. Never give it the passphrase. |
| You declined the permission | Type `/wilga:test`. If you saved a rule that denies the tool, first remove it in `/permissions`. |
| "Not spoken" although `/wilga:status` says "This conversation: on" | The plugin's hooks do not run (check `/hooks`), or the app does not identify the tool call. Wilga then stays silent on purpose. |
| `/wilga:status` has no "This conversation" line | The app does not tell the plugin which conversation it is, so Wilga stays silent. Please report the app and its version. |
| Some updates are not spoken | Repeated and too frequent updates are skipped on purpose. |

Every command behind the prompt is in the [guide for the agent](../plugin/INSTALL.md) and, for a VPS, its [SSH guide](../plugin/INSTALL-SSH.md).

## Transcript (Polish)

**Marta:** Dzień dobry, tu Marta i Tomasz. Czy z przeglądu kodu da się zrobić podcast?

**Tomasz:** Tak. Agent czyta kod i pisze scenariusz. Serwer Wilga zamienia tekst na mowę po polsku i po angielsku. Głos powstaje na twoim komputerze.

**Marta:** Jak to wygląda w praktyce?

**Tomasz:** Na nagraniu najpierw sprawdzamy, czy serwer działa. Potem w ustawieniach aplikacji zmieniamy adres usługi na lokalny. W przeglądarce wybieramy głos i słuchamy próbki.

**Marta:** A jak podłączyć agenta?

**Tomasz:** W Claude Code dodajemy serwer przez MCP. Agent przekazuje mu tekst i wskazuje, kto czyta każdą kwestię. Tak z przeglądu kodu powstaje jeden plik z dwoma głosami i osobny plik z napisami.

**Marta:** A pod koniec filmu słyszę, że test już przechodzi. Kto naprawił błąd?

**Tomasz:** Agent poprawił funkcję, która liczy średnią, i uruchomił test. Wilga przeczytała krótki komunikat. To już funkcja Live Voice, dostępna w wersji beta.

**Marta:** Czyli mogę posłuchać całego przeglądu później albo usłyszeć wynik testu w trakcie pracy.

**Tomasz:** Właśnie tak. Dziękujemy za uwagę.

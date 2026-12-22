# Live Voice (beta)

Claude Code talks to you while you work in VS Code or Claude Desktop. You type a question and hear a short answer. While the agent works, it can tell you what it found, or that it needs your permission. Details stay in the chat.

- **You choose who speaks.** Every conversation is silent until you type `/wilga:on` in it. A resumed one is silent again.
- **It speaks your language,** Polish or English, and switches when you do.
- **It runs on your Mac.** The agent can work on a [VPS](#agent-on-a-vps-remote-ssh) and send only text.

**Non-commercial use only.** The Wilga voices are [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), and this project treats the audio the same way. See [credits](../NOTICE.md).

**Not checked yet:** only the installation and `/wilga:test` have been tried on a real Mac, in Claude Desktop; the VS Code panel, starting and stopping in the background, Remote SSH and uninstalling there have not.

## Install on a Mac

You need an Apple Silicon Mac with macOS 14 or newer, Python 3.9 or newer (`python3`) and [uv](https://docs.astral.sh/uv/getting-started/installation/). If you use the [stable plugin](narrator.md), first disable `wilga@wilga-tts-server` in `/plugins`.

1. Install the plugin. These commands need the `v0.5.0-beta.1` tag; if it is missing, the beta is not released yet.

    ```sh
    claude plugin marketplace add "https://github.com/Kamil-Krawiec/wilga-tts-server.git#v0.5.0-beta.1"
    claude plugin install wilga@wilga-live-beta
    ```

    **No `claude` command?** This is normal with Claude Desktop. Open a local session in its Code tab and ask Claude to run both commands with `"$CLAUDE_CODE_EXECPATH"` in place of `claude`. In VS Code you can also use `/plugins`.

2. Open a **new** conversation and run `/wilga:setup local`. Read the plan, then approve it.
3. Run `/wilga:test`. It starts Wilga in the background and plays a test sentence. The first start downloads the server and the voices, which can take a few minutes. Then Claude asks to use the voice tool. If you allow it for good, allow only `mcp__plugin_wilga_live__wilga_say`. You can undo this in `/permissions`.
4. Run `/wilga:on`. The test alone does not turn the voice on.

Now ask something, for example "Why does this test fail and what should I try next?"

## Everyday commands

| In a conversation | In a Mac terminal | What it does |
|---|---|---|
| `/wilga:on` | | Turns the voice on in this conversation |
| `/wilga:quiet` | | Turns it on, but only for what needs you |
| `/wilga:off` | | Turns it off in this conversation |
| `/wilga:stop` | `wilga stop` | Cuts what you hear now and what waits |
| `/wilga:mute` | `wilga mute` | Silences every conversation on this machine; run it again to undo |
| `/wilga:status` | `wilga status` | Shows what runs and what is wrong |
| `/wilga:test` | `wilga test` | Starts Wilga and plays a test sentence, or says why it is silent. In a conversation it also tries the voice tool |
| `/wilga:shutdown` | `wilga shutdown` | Stops Wilga and frees its memory |

If the terminal does not find `wilga`, use `~/.local/bin/wilga`.

## What runs in the background

`/wilga:test`, `/wilga:on` and `/wilga:quiet` start Wilga in the background on the Mac. All conversations share it. Nothing starts at login.

- **It stops by itself** after 10 minutes without speech. The next sentence in a conversation with the voice on starts it again and comes a few seconds late.
- **After `/wilga:shutdown`** it stays off until you run one of these commands, `wilga test` or `wilga start`.

| Memory it takes | |
|---|---|
| Speech server | about 360 MB on Linux, about 440 MB on a Mac |
| Receiver and its helper | about 30 MB |
| Voice tool, for each open Claude session | about 15 to 25 MB, also when Wilga is stopped |

Between sentences it uses almost no CPU. Starting again takes about 5 seconds, 8 at worst. We measured this with `wilga start` on a Linux server with 2 CPUs; the Mac figure is a single measurement on an M1 Pro.

## Language and voice

English is read by `emma`. Polish is read by one voice per project folder, always the same. If you write in another language, the agent answers in English.

To change this, set these variables where the agent runs, for example in the `env` block of `~/.claude/settings.json`, and open a new conversation:

| Variable | Values |
|---|---|
| `WILGA_LANGUAGE` | `auto` (default), `pl` or `en` |
| `WILGA_VOICE` | One [voice](../README.md#voices), or one for each language: `tomasz,james` |

`WILGA_LANGUAGE` decides first. Without it, a single voice also sets the language: `emma` alone means English only. A very short or mixed sentence can get the wrong voice; a fixed language prevents that.

## Uninstall

Stop any open `wilga ssh` with Ctrl+C. Then, in a Mac terminal:

```sh
wilga uninstall           # shows the plan, changes nothing
wilga uninstall --apply
```

On a VPS, run `/wilga:setup uninstall` in a conversation instead, before you remove the plugin there.

It stops Wilga and removes only Wilga's own files. It keeps and lists anything it does not recognise. The voice models stay, because another Wilga may use them; add `--models` to delete them too. At the end it prints what is left for you, such as removing the plugin and the saved permission.

**Back to the stable plugin:** then enable `wilga@wilga-tts-server` again and open a new conversation. It accepts only one voice in `WILGA_VOICE`.

**Update:** install the plugin from the new tag and run `/wilga:setup` again on each machine.

## Problems

Start with `/wilga:test` and `/wilga:status`. They usually name the reason.

| What you see | What to do |
|---|---|
| No `/wilga:` commands or no voice tool | Open a new conversation. Check that the plugin is installed on the machine where the agent runs, and that `python3` works there. A company policy can block plugins or their tools. |
| Wilga does not start | `/wilga:status` shows why. The log is `~/.wilga/service.log`; it holds no spoken text and no keys. |
| The test sentence plays, but the tool call is refused with "Voice is off" | Run `/wilga:test` again. It allows one call, within two minutes. |
| You declined the permission | Run `/wilga:test` again. If you saved a rule that denies the tool, first remove it in `/permissions`. |
| "Not spoken" although `/wilga:status` says "This conversation: on" | The plugin's hooks do not run (check `/hooks`), or the app does not identify the tool call. Wilga then stays silent on purpose. |
| `/wilga:status` has no "This conversation" line | The app does not tell the plugin which conversation it is, so Wilga stays silent. Try `claude` in a terminal; if that speaks, report the app and its version. |
| Silence from a VPS | Check that Wilga runs on the Mac and `wilga ssh` is still open. After sleep or a network failure, start `wilga ssh` again. |
| Some updates are not spoken | Repeated and too frequent updates are skipped on purpose. |

## Agent on a VPS (Remote SSH)

Wilga runs on the Mac. The VPS needs only Python 3.9 or newer: no models, no server, no player. Use your own account there, not a shared one.

1. Set up the Mac as [above](#install-on-a-mac), or [without Claude](#mac-without-claude).
2. In the VS Code window connected to the VPS, install the plugin the same way and run `/wilga:setup remote`. It prints the remote HOME, such as `/home/ada`.
3. Start Wilga on the Mac: `/wilga:test` in a local conversation, or `wilga test` in a terminal. Commands on the VPS cannot start it.
4. In a **Mac terminal**, run this with your SSH alias (not `user@host`) in place of `vps`, and leave it open. The first time it asks for the remote HOME; type `yes` to save it.

    ```sh
    wilga ssh vps
    ```

5. In the remote conversation, run `/wilga:test`, then `/wilga:on`.

One connection serves all projects on that account. It uses the system `ssh`, changes no SSH settings and opens no network port. The SSH server must allow Unix socket forwarding (`AllowStreamLocalForwarding`). If the remote HOME changes, delete `~/.wilga/home-vps` on the Mac.

## Mac without Claude

For a Mac that only plays the voice of a VPS. Download three scripts:

```sh
cd "$(mktemp -d)" && (
  set -e
  base=https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/v0.5.0-beta.1/plugin/scripts
  for script in wilga-setup wilga-ssh wilga-say; do
    curl -fsS --proto '=https' "$base/$script" -o "$script"
  done
)
```

If there was no error, run the setup. The first command only shows the plan:

```sh
uv run --no-project --python 3.12 python -I wilga-setup local
uv run --no-project --python 3.12 python -I wilga-setup local --apply
```

Then run `wilga start`, and continue with step 2 [above](#agent-on-a-vps-remote-ssh).

## Run it in a terminal or with your own server

`wilga start` runs Wilga in a visible terminal instead of the background. It does not stop when nobody speaks. Ctrl+C stops it, and it then stays off as after `/wilga:shutdown`.

`wilga start --existing` uses a server you already run, such as Docker, and never stops it. Use it only with a server you trust. The address is `http://127.0.0.1:8000`, or set `WILGA_URL` to another local one. If the server has a key, set `WILGA_API_KEY` for this command only, never in the chat.

If you set `WILGA_VOICE` for `wilga start`, it wins over the agent's voice for text in the same language.

## Codex and Antigravity (experimental)

These apps have no switch per conversation, so with this command **every** conversation of the profile can speak. Their panels are not checked yet. Run the setup first, then one of:

```sh
codex mcp add wilga -- python3 "$HOME/.wilga/bin/wilga-say" --mcp --every-chat
agy mcp add wilga -- python3 "$HOME/.wilga/bin/wilga-say" --mcp --every-chat
```

Wilga then starts in the background when they speak, and stops as described [above](#what-runs-in-the-background). After `wilga shutdown`, `wilga test` starts it again. For spoken summaries in Codex without Live Voice, see [Codex](narrator.md#codex).

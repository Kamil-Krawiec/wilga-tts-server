# Live Voice for VS Code

**Preview · v0.5.0-beta.1**. The public steps below require the beta tag. The
first acceptance test is Claude Code in a local VS Code panel on a Mac. Repeat
it in Remote SSH. Linux command-line probes do not establish panel or macOS
compatibility. Use the [stable narrator](narrator.md) for v0.4.1.

Ask a question in writing. The agent can speak a short answer and mention a
discovery while it works. Long details stay in chat. The agent chooses when
to call the tool. Timing of follow-up questions depends on the client. Wilga
doesn't listen to a microphone or read the terminal. Tool arguments can appear
in the agent's history. Keep secrets and sensitive details out of speech.

**Non-commercial use only.** The [Wilga model](https://huggingface.co/lion-ai/wilga)
uses [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). This project
also treats the audio as non-commercial. See [credits](../NOTICE.md).

## Choose where things run

| Computer | Install once | To hear it |
|---|---|---|
| Mac running Claude locally | Plugin and `/wilga:setup local` | `/wilga:on` in a conversation |
| Mac with Claude Desktop | [Plugin from the Code tab](#claude-desktop-code-tab) and `/wilga:setup local` | `/wilga:on` in a conversation |
| Mac with local and remote chats | Plugin and `/wilga:setup both` | `/wilga:on`, and `wilga ssh vps` in a terminal for the VPS |
| Mac used only for playback | [Three scripts](#mac-without-claude) | `wilga start`, then `wilga ssh vps` in another tab |
| Linux VPS running the agent | Plugin and `/wilga:setup remote` | Open VS Code as usual. No model or player here |

Local and both install the same listener. Both reminds you to prepare each
remote account separately. In VS Code use **Developer: Show Running Extensions**
to check which machine runs the agent. Check the [extension host](https://code.visualstudio.com/docs/remote/ssh)
before installing. A Remote SSH terminal normally runs on the VPS. Run listener
and tunnel commands in **Terminal on the Mac**.

Use a trusted account on each end, the Mac's `afplay`, and Python 3.9+ visible as
`python3` to the Claude extension. For a new server use [uv](https://docs.astral.sh/uv/getting-started/installation/)
on Apple Silicon macOS 14+ or use an existing loopback Wilga 0.4.1 server
(including Docker). The VPS needs no uv, Docker, or TTS installation.

## Install the plugin on the agent host

1. If stable is enabled, disable `wilga@wilga-tts-server` first and close older
   sessions that still have its hooks. Keep the stable marketplace for rollback.
   In the [Claude Code panel](https://code.claude.com/docs/en/vs-code-guide)
   open `/plugins`. Add the marketplace
   `Kamil-Krawiec/wilga-tts-server#v0.5.0-beta.1`, check the source, then install
   `wilga@wilga-live-beta` at user scope. If you have the Claude CLI in the
   **same user profile**, the [one-command installation](https://code.claude.com/docs/en/plugins/install)
   also adds the marketplace to user settings.

   ```sh
   claude plugin install wilga --marketplace Kamil-Krawiec/wilga-tts-server#v0.5.0-beta.1
   ```

2. Open a new conversation and use the setup command from the table. Review
   the plan before accepting. A manual alternative is to run the following in
   the plugin's installed directory shown by Claude. Substitute the literal
   mode `remote` on a VPS or `both` for a Mac also receiving remote speech.

   ```sh
   python3 -I scripts/wilga-setup local
   python3 -I scripts/wilga-setup local --apply
   ```

3. Setup creates a private `~/.wilga` directory, a role file and a copy of
   `wilga-say` under `bin/`. On the VPS it creates `sock/` and prints the
   remote HOME to use on the Mac. On the Mac it also installs the launcher
   and helpers, linking `~/.local/bin/wilga`. If that directory isn't on PATH,
   use `"$HOME/.local/bin/wilga"` in place of `wilga` below. No shell profile,
   SSH config or login item is changed.

## Claude Desktop (Code tab)

The Code tab of the Claude desktop app can use the same plugin. Checked once, on
macOS 26 (Apple M1 Pro) with the app's Claude Code 2.1.354: `/wilga:test` played
both the test sentence and the `wilga_say` call. Longer use, `/wilga:on` in daily
work and Remote SSH from the app are not verified yet.

The app brings its own Claude Code, so you may have no `claude` command in your
terminal.

1. In a local Code session, ask Claude to run these two commands. The variable
   points to the app's own Claude Code and is set only inside a session. Review
   the source before you approve.

   ```sh
   "$CLAUDE_CODE_EXECPATH" plugin marketplace add "https://github.com/Kamil-Krawiec/wilga-tts-server.git#v0.5.0-beta.1"
   "$CLAUDE_CODE_EXECPATH" plugin install wilga@wilga-live-beta
   ```

2. Open a **new** session, so that the plugin loads, and run `/wilga:setup local`.
   Review the plan before accepting.
3. Run `/wilga:on`. It starts Wilga in the background; the first time it also
   downloads the voices. No terminal is needed.
4. Run `/wilga:test` and approve only `wilga_say`. Run `/wilga:on` in every other
   conversation that should speak.

## Mac without Claude

In a Mac terminal, fetch the three scripts from the same release into a new
temporary folder. Check the source and inspect the files before running them.
Stop if any download fails. No repository checkout or archive is required.

```sh
stage=$(mktemp -d) && cd "$stage" && (
  set -e
  base=https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/v0.5.0-beta.1/plugin/scripts
  for script in wilga-setup wilga-ssh wilga-say; do
    curl -fsS --proto '=https' "$base/$script" -o "$script"
  done
)
```

Use uv to provide Python when needed. Run this outside a project environment.
If using an existing server and Python 3.9+, replace `uv run --no-project --python 3.12 python`
with `python3` to skip uv.

```sh
uv run --no-project --python 3.12 python -I wilga-setup both
# After reviewing the paths and changes
uv run --no-project --python 3.12 python -I wilga-setup both --apply
```

You can now remove the three temporary copies. The launcher uses the
interpreter that ran setup. Repeat setup if you replace that interpreter.

## What runs in the background

`/wilga:on` and `/wilga:quiet` start Wilga in the background on the Mac, if it does
not run yet: the listener and a private server (`uvx`, `wilga-tts-server==0.4.1`).
You need no open terminal, and nothing starts at login.

- **It starts once.** All conversations share one listener and one server.
- **The first start** downloads the server and the voices, which can take a few
  minutes. The conversation goes on, and what is said meanwhile waits.
  `/wilga:status` shows when it is ready. If the start fails, you see why.
- **It stops by itself** after 15 minutes without speech and frees its memory. The next
  sentence in a conversation with the voice on starts it again; that sentence
  comes a few seconds late but is not lost. While `wilga ssh` is open, the small
  listener stays and only the server stops.
- **`/wilga:shutdown`** (or `wilga shutdown` in a terminal) stops it now. It stays
  off until you run `/wilga:on`, `/wilga:quiet` or `wilga start`. This is not
  `/wilga:stop`, which only cuts the sentence you hear.
- **A conversation without `/wilga:on` never starts it**, and nothing ever starts
  on the VPS.

The server gets a fresh key each time. The key stays in the memory of these
processes. The background listener does not take over keys, tokens or voice settings from
the conversation that started it.

## Run it in a terminal instead

Run **one** of these in a visible terminal and leave it open. It replaces Wilga in
the background, and conversations use it. It does not stop when nobody speaks.

- `wilga start` starts the receiver and a private `uvx` server pinned to
  `wilga-tts-server==0.4.1`. The first run downloads dependencies and model
  weights. Setup holds the loopback socket and passes it to the server with
  a fresh key shared with the receiver. No key goes into Claude or SSH.
- `wilga start --existing` reuses a **trusted** running server. Check who owns
  the port before connecting. A successful health check cannot authenticate
  the server. Stop the receiver before replacing that server. For Docker,
  provide `WILGA_API_KEY` only to the listener from your secret manager.
  Never paste keys in the chat or command line. The default is
  `http://127.0.0.1:8000`. Set `WILGA_URL` to an HTTP loopback URL with a port.
  The launcher maps `localhost` to `127.0.0.1`. For IPv6 use `http://[::1]:8000`.

Ctrl+C stops the receiver and any server started by this command. A separately
managed server keeps running. After Ctrl+C Wilga stays off, as after
`/wilga:shutdown`.

## Connect Remote SSH

Leave VS Code open as usual. Wilga must run on the Mac: `/wilga:on` in a local
conversation, or `wilga start`. In a **Mac terminal**, run
`wilga ssh vps` with your own trusted SSH host alias in place of `vps`.
Use a plain alias without additional forwards or custom commands. Verify the
host key as usual. Enter the absolute remote HOME from setup, such as
`/home/ada`. Type `yes` to save just that path in `~/.wilga/home-vps`.
One tunnel serves every project on that account. Repeat for another VPS.

The wrapper uses [system OpenSSH](https://man.openbsd.org/ssh) with
`-N -T` and a reverse Unix socket forward. It runs no remote shell command.
The receiver has no TCP listener. SSH authenticates the host and account.
Private directories and socket ownership restrict access to the account.
Other processes with that UID and administrators remain trusted. Never use
a shared login. The remote SSH server must allow stream-local forwarding.
`GatewayPorts` applies to TCP. There is no TCP fallback.

Keep the tunnel open. After sleep or a network failure, stop the old tunnel
and repeat `wilga ssh vps`. Each connection uses a fresh socket name, so a
stale file cannot reserve the next one. Without a working tunnel, new remote
speech is dropped. A clip already accepted on the Mac can still finish.

## Test in the panel

1. Run `/wilga:test`. Wilga must be running: on the Mac, `/wilga:on` starts it. You can
   also test before turning on voice, with `wilga start`. This explicit diagnostic
   plays a fixed test sentence on your Mac, then calls the `wilga_say` tool
   once with a fixed test phrase. Only that one call gets through while the
   conversation is silent, so Claude can ask for tool approval now. Normal
   speech stays off. Confirm the sound on your Mac. If the tool call is
   not spoken, see [When the test call is not spoken](#when-the-test-call-is-not-spoken).
   When Claude asks for tool approval, check the plugin's `live` server.
   If you choose to remember approval, select only
   `mcp__plugin_wilga_live__wilga_say` and check its scope. Approval does not
   turn voice on: the tool speaks only in conversations with `/wilga:on`.
   You can decline or undo it in `/permissions`. Installing a plugin does not
   grant tool approval.
2. Run `/wilga:on` in one conversation. Try “Why did the test fail and what
   should I try next?” Keep another conversation silent. Try `/wilga:quiet`
   for fewer interruptions and `/wilga:off` to stop that conversation.
   **New and resumed conversations start silent.** Enable only the coordinator
   if several agents work together.
3. Repeat in two Remote SSH projects. Verify that speech takes turns. Disconnect
   the tunnel, check for silence on the VPS, then reconnect and repeat the test.
   Use `/wilga:status` for diagnostics. On the listening machine, `/wilga:stop`
   interrupts playback and `/wilga:mute` toggles silence across sessions.
   From a Mac terminal use `wilga status`, `wilga test`, `wilga stop` or
   `wilga mute`. The terminal test checks playback only. MCP permissions
   belong to the agent panel.

### When the test call is not spoken

The tool's answer and `/wilga:status` tell the cases apart. Repeating the
test helps only in the first two.

- **Refused with "Voice is off in this conversation".** The one test call
  expires two minutes after `/wilga:test`, and only the exact test phrase
  gets through. Run `/wilga:test` again and let the call follow at once.
  After `/wilga:on`, any short sentence may be spoken.
- **You declined the approval prompt.** Run `/wilga:test` again and choose
  again. If you saved a rule that denies the tool, remove it in
  `/permissions` first. Declining keeps everything else working.
- **`/wilga:status` shows no "This conversation" line, or `/wilga:on` says
  "The voice is turned on per conversation in Claude Code only".** The panel does not give the
  plugin a conversation id. Live Voice stays silent there by design;
  repeating the test or `/wilga:on` does not change that.
- **"Not spoken: the voice is off in this conversation, or the wilga
  plugin's hooks do not run here" while `/wilga:status` shows "This
  conversation: on".** The plugin's `PreToolUse` hook did not run, for
  example with `disableAllHooks` or a policy that blocks plugin hooks, or
  the panel does not identify the tool call. Check `/hooks` for the wilga
  hooks. Repeating the test does not help.

In the last two cases, compare with the Claude CLI on the same host and
account: run `claude` in a terminal there and repeat `/wilga:test` and
`/wilga:on`. If the CLI speaks and the panel does not, report the panel and
its version. Do not turn off policies or approvals to make it speak.

## Language and voice

Wilga speaks the language you write in. Write in Polish and it answers in
Polish; switch to English in the middle of a conversation and it switches too.
Messages in any other language are answered in English. English is read by
`emma`. Polish is read by one voice per project folder, always the same.

To change that, set these where the **agent** runs, for example in the `env`
block of `~/.claude/settings.json`, and start a new conversation:

| Variable | Values |
|---|---|
| `WILGA_LANGUAGE` | `auto` (default), `pl` or `en` to always speak one language |
| `WILGA_VOICE` | one [voice](../README.md#voices) for each language, such as `tomasz,james` |

- `WILGA_LANGUAGE` decides the language. Without it, a single voice in
  `WILGA_VOICE` also fixes the language, as in earlier versions: `emma` means
  English only. Add `WILGA_LANGUAGE=auto` to keep both languages.
- `WILGA_VOICE` set for `wilga start` wins over the agent's choice, but only for
  the same language: a Polish voice never reads English text.
- The server needs the voices of both languages (`LANGUAGES=pl,en`, its
  default). If one is missing, `/wilga:test`, `/wilga:status` and the listener's
  terminal say so.

The voice follows the text itself. When a sentence is too short to tell, and for
permission requests, Wilga uses the language of your last message. It keeps only
`pl` or `en` for each conversation in `~/.wilga/lang`, never your text.

## Troubleshooting

| Symptom | Check |
|---|---|
| No commands | Verify which extension host and profile loaded the beta. Restart the panel in a fresh conversation. Check plugin policy and Python on PATH. |
| No MCP tool | Check the plugin server and approvals. Managed policies or strict MCP settings may prevent it loading. Do not bypass them. |
| Wilga does not start | `/wilga:status` shows the reason. Its log is `~/.wilga/service.log`; it holds no spoken text and no keys. After a plugin update run `/wilga:setup local` again. |
| Port busy or server down | Check the current process and `/healthz`. Use `--existing` only for your own server. For a new server, check uvx and model downloads. |
| Silent after reconnect | Check the listener and SSH terminals. Remove the saved HOME for that alias if it changed. Verify both private directories are owned by the account and mode 0700. Socket paths must fit in 100 bytes. |
| Tool says "not spoken" with voice on | The plugin's hooks must run and the panel must identify the conversation and the tool call. Otherwise the tool stays silent by design and repeating the test does not help. See [When the test call is not spoken](#when-the-test-call-is-not-spoken). Do not bypass the policy. |
| Some updates skipped | Short, duplicate or stale events may be filtered. The receiver accepts bounded messages and queues at most four pending clips. Check mute and the Mac audio output. |

## Experimental MCP clients

Try this only in an isolated profile. Codex and Antigravity do not inherit
Claude's session controls, so `wilga_say` stays silent there by default.
Registering it with `--every-chat` lets every conversation of that profile
speak. **Panel support and per-chat isolation are unverified.** Run
setup for the appropriate host first. Choose one command in the agent host's
terminal, then inspect the client's MCP list and explicitly test one short
utterance with normal approval. Stop if the tool is missing or other chats speak.

```sh
codex mcp add wilga -- python3 "$HOME/.wilga/bin/wilga-say" --mcp --every-chat
agy mcp add wilga -- python3 "$HOME/.wilga/bin/wilga-say" --mcp --every-chat
```

## Rollback and update

**Remove Wilga.** On the Mac, stop voice tunnels with Ctrl+C, then run:

```sh
wilga uninstall           # shows the plan and changes nothing
wilga uninstall --apply
```

On a VPS, run `/wilga:setup uninstall` in a conversation **before** you remove the
plugin there. That also works on the Mac.

- It stops Wilga in the background or in a terminal. A server you
  run yourself (`--existing`) keeps running.
- It removes Wilga's files in `~/.wilga`, the narrator's lock in
  `~/.local/state/wilga-say` and the `~/.local/bin/wilga` link, if it points to
  Wilga. Files it does not recognise stay and are listed.
- It keeps the voice models, because another Wilga may use them. Add `--models`
  to delete them too. The rest of the Hugging Face cache is not touched.
- It keeps a mute you set, because the stable plugin shares it.

Uninstall then prints the steps only you can do: remove the plugin with its
marketplace (`wilga-live-beta`, or `wilga-tts-server`), the saved approval in
`/permissions`, any Codex or Antigravity registration, and the server's
environment in uv's cache. The commands also work without a `claude` command in
the terminal.

**Go back to the stable narrator.** After that, enable `wilga@wilga-tts-server`
again and open a new conversation, so that no old hooks remain. If you set two
voices in `WILGA_VOICE`, go back to one: the stable version knows only one.

**Update the beta.** Install the new tag explicitly, run setup again on each host
to refresh its copies, then repeat the sound test.

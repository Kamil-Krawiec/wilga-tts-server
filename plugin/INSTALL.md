# Wilga Live Voice: guide for the agent

You are a coding agent. Your user asked you to install, update, reconnect or uninstall Wilga Live Voice, which lets you talk to them aloud. Read this whole file first, then do the part they asked for. People read [the user page](../docs/live-voice.md) instead.

## Rules

- Talk in the user's language. Say in one sentence what you are about to do. Do not make them run commands you can run yourself.
- Show a plan and wait for a clear yes before you change anything, on any machine. The checks in step 1 change nothing. Only a reconnection needs no plan: the request is the yes.
- Never give yourself permissions, never edit permission or SSH settings, never turn off a sandbox for good. If your client asks to approve a command, let the user decide.
- Never ask for a password or key in the chat, and never print keys or whole environments.
- If something is not covered here or fails twice, stop and tell the user what you saw.

**Placeholders.** `REF` is the version of this guide. In the address you got it from, `https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/REF/plugin/INSTALL.md`, it is everything between `wilga-tts-server/` and `/plugin/`, such as `v0.5.0-beta.1` or `feat/live-voice`. Use the same `REF` everywhere below. `CLAUDE` is the command from step 1, `DIR` the folder from step 2 and `ALIAS` the user's SSH alias. Shell variables may not survive between your commands, so write the values in.

## How it works

One computer has the speakers. Wilga makes and plays the voice there, in the background. An agent on a remote machine (a VPS) only sends text to it over SSH: that machine gets a small client, with no voices, server or player.

## 1. Check

**Where are you?** You need to be on the computer with the speakers. If `SSH_CONNECTION` is set, or the user says this machine is remote, you are on the VPS: ask the user to paste the same prompt to an agent on their own computer, which can set up both. If they have no agent there, or it cannot reach this machine with `ssh`, use [Only the VPS](#only-the-vps).

**Ask one question:** "Do you also work with an agent on a remote machine over SSH, for example VS Code Remote SSH? If so, what is its SSH alias?" Skip it if they already told you. You can list the aliases in `~/.ssh/config` as a hint.

**This computer:**

```sh
uname -sm; python3 --version
for name in uvx afplay paplay aplay ffplay ps curl git; do command -v $name; done
ls ~/.local/bin/uvx ~/.cargo/bin/uvx /opt/homebrew/bin/uvx /usr/local/bin/uvx; ls ~/.wilga
```

| Needed | If it is missing |
|---|---|
| macOS 13 or newer, or Linux with glibc 2.28 or newer | Native Windows and Alpine do not work: stop. WSL is not tested: say so and ask. |
| `python3` 3.9 or newer | Offer to install it. |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | Offer to install it, as part of the plan. |
| One player: `afplay` (part of macOS), `paplay`, `aplay` or `ffplay` | On Linux offer `pulseaudio-utils`, `alsa-utils` or `ffmpeg`. |
| `ps`, `curl`, and `git` for Claude Code | Offer to install it. On Linux `ps` is in `procps`. |
| About 300 MB of disk, and 0.5 GB of memory while it speaks | |

**Claude Code only:** find the command. Claude Desktop and the VS Code extension bring their own `claude`, which is often not on PATH.

```sh
echo "${CLAUDE_CODE_EXECPATH:-$(command -v claude)}"
"${CLAUDE_CODE_EXECPATH:-claude}" plugin marketplace list --json
```

Note the `name` of every marketplace whose `url` or `repo` is `Kamil-Krawiec/wilga-tts-server`. It is an older version or the stable plugin, and step 3 replaces it.

**The VPS,** if there is one. `BatchMode` makes `ssh` fail instead of asking for a password.

```sh
ssh -o BatchMode=yes ALIAS sh -s <<'END'
uname -sm; python3 --version; echo "HOME=$HOME"; ls -d ~/.wilga
for name in claude codex agy git curl; do command -v $name; done
ls -t ~/.local/bin/claude ~/.local/bin/codex ~/.local/bin/agy
ls -t ~/.*-server*/extensions/anthropic.claude-code-*/resources/native-binary/claude | head -1
END
```

"No such file" lines are normal, here and above. On the VPS, `CLAUDE` is the first of these that exists: `claude` on PATH, `~/.local/bin/claude`, or the file inside the VS Code extension (the last line). They share the same settings. The VPS also needs `python3` 3.9 or newer.

If `ssh` fails because it needs a password or a new host key, do not work around it. Set up this computer first, then use [Only the VPS](#only-the-vps).

## 2. Show the plan

Download the scripts, here and on the VPS (there inside `ssh ALIAS sh -s <<'END'`). This writes only to a new temporary folder. Each machine has its own `DIR`.

```sh
dir=$(mktemp -d); for name in wilga-setup wilga-say wilga-ssh; do
  curl -fsSL "https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/REF/plugin/scripts/$name" -o "$dir/$name" || echo "FAILED $name"
done; echo "DIR=$dir"
```

Without `--apply`, setup only prints what it would do:

```sh
python3 -I DIR/wilga-setup local     # on the computer with the speakers
python3 -I DIR/wilga-setup remote    # on the VPS
```

Tell the user in a few lines, for each machine: what you install and where, what step 3 replaces, the downloads (about 270 MB for the server and the voices, only on the computer with the speakers), and that it runs in the background only while needed. Add:

- The Wilga voices are for **non-commercial use only** (CC BY-NC 4.0).
- Claude Code stays silent in every conversation until the user types `/wilga:on` in it. During the installation it warns that a hook reads every prompt: the hook notes only whether you write in Polish or English, never the text.
- **Codex and Antigravity have no such switch: every conversation there may speak.** Ask for a separate yes to this.
- To undo everything, they can ask you to uninstall it.

Wait for a yes.

## 3. Install

**On each machine,** run its setup command again with `--apply` at the end.

**Claude Code,** on each machine where it runs. First remove each marketplace you noted in step 1; this also removes its plugin.

```sh
CLAUDE plugin marketplace remove NAME
CLAUDE plugin install wilga --marketplace "https://github.com/Kamil-Krawiec/wilga-tts-server.git#REF"
```

**Codex or Antigravity,** if you are one of them or the user asks for it, after the separate yes:

```sh
codex mcp add wilga -- python3 "$HOME/.wilga/bin/wilga-say" --mcp --every-chat
agy mcp add wilga -- python3 "$HOME/.wilga/bin/wilga-say" --mcp --every-chat
```

Without an instruction these agents do not use the tool. Add this to the end of `~/.codex/AGENTS.md` for Codex or `~/.gemini/GEMINI.md` for Antigravity. Show it in the plan too, and keep the rest of the file.

```markdown
## Wilga voice

The user hears you through the `wilga_say` tool, and the voice is on in every conversation. Call it with one short sentence when you find something that matters or need the user, and once with the result before your final reply. Write it for the ear, in Polish or English as the user writes: no code, paths, links or secrets.
```

## 4. Test the voice

On the computer with the speakers:

```sh
~/.wilga/bin/wilga test
```

The first start downloads the voices and can take a few minutes. If it says that Wilga is still starting, look at `~/.wilga/bin/wilga status` until it says "ready to speak", then test again. `OK` means that the sound played. Ask the user whether they heard it. If not, check the volume and the output device.

## 5. Connect the VPS

Run this on the computer with the speakers, while Wilga runs. `REMOTE_HOME` is the `HOME` of the VPS from step 1. The connection stays open after your command ends.

```sh
python3 - ALIAS REMOTE_HOME <<'END'
import pathlib, subprocess, sys, tempfile, time
alias, home = sys.argv[1:]
log = tempfile.NamedTemporaryFile("w+", prefix="wilga-ssh-", delete=False)
wilga = str(pathlib.Path.home() / ".wilga/bin/wilga")
ssh = subprocess.Popen([wilga, "ssh", alias], stdin=subprocess.PIPE, stdout=log, stderr=log,
                       start_new_session=True)
ssh.stdin.write(f"{home}\nyes\n".encode())
ssh.stdin.close()
time.sleep(6)
print("connected" if ssh.poll() is None else "FAILED", pathlib.Path(log.name).read_text())
END
```

Then let the VPS speak:

```sh
ssh ALIAS sh -s <<'END'
python3 ~/.wilga/bin/wilga-say --check
END
```

If the connection fails with "remote port forwarding failed", the VPS does not allow Unix socket forwarding (`AllowStreamLocalForwarding`). Only its administrator should change that.

## 6. Tell the user how to use it

- **Claude Code:** open a **new** conversation, because this one does not have the plugin yet, and type `/wilga:on`. The first time you want to speak, Claude Code asks about the tool `wilga_say`; they can allow this one tool for good. `/wilga:off` makes the conversation silent again.
- **On the VPS** it is the same, in a new conversation there. After sleep, a restart or a network failure the connection is gone: they can ask you to reconnect Wilga.
- **Codex or Antigravity:** open a new conversation. The first time you want to speak, the client may ask about the tool `wilga_say`. To silence it, they can ask you to run `~/.wilga/bin/wilga mute`; the same command turns it back on.
- More is on the [user page](https://github.com/Kamil-Krawiec/wilga-tts-server/blob/REF/docs/live-voice.md).

Delete the temporary folders you made.

## Update

Do the installation again with the new guide. Setup replaces its own files. After step 3 run `~/.wilga/bin/wilga shutdown`, so that the test starts the new version.

## Reconnect the VPS

`ALIAS` is in the name of the file `~/.wilga/home-ALIAS`, and `REMOTE_HOME` is its content. Run `~/.wilga/bin/wilga test`, then step 5.

## Uninstall

1. Download the scripts as in step 2, on each machine that has `~/.wilga`. The files `~/.wilga/home-ALIAS` name the remote machines.
2. Show the plan of each machine, and wait for a yes:

    ```sh
    python3 -I DIR/wilga-setup uninstall
    ```

    It removes only Wilga's own files and lists what stays. The downloaded voices stay too; add `--models` only if the user wants them gone.
3. Close the connections. For each file `~/.wilga/tunnel-NUMBER`, check with `ps -o command= -p NUMBER` that it is `ssh` with `.wilga/play.sock`, then `kill NUMBER`.
4. Run the plans again with `--apply`, first on the VPS.
5. Remove the plugin: `CLAUDE plugin marketplace remove NAME`, with the name from step 1, on each machine. In Codex or Antigravity: `codex mcp remove wilga` or `agy mcp remove wilga`, and delete the "Wilga voice" section you find in the file from step 3.
6. Pass on what is left for the user, such as the saved permission in `/permissions`. Open conversations keep a small `wilga-say --mcp` process until they are closed. Do not delete anything else.

## Only the VPS

For an agent on the VPS, when no agent on the user's own computer can reach it.

1. Do steps 1 to 3 here with `remote`.
2. Tell the user that their computer needs Wilga too. If an agent runs there, they paste the same prompt to it. Then they open the connection in a terminal there and leave it open; it asks for the `HOME` of the VPS, which you know:

    ```sh
    ~/.wilga/bin/wilga ssh ALIAS
    ```

3. If there is no agent on their computer, give them these lines for a terminal there instead, with `REF` filled in, and explain them:

    ```sh
    cd "$(mktemp -d)" && for name in wilga-setup wilga-say wilga-ssh; do
      curl -fsSLO "https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/REF/plugin/scripts/$name"
    done
    python3 -I wilga-setup local            # shows the plan
    python3 -I wilga-setup local --apply
    ~/.wilga/bin/wilga test
    ~/.wilga/bin/wilga ssh ALIAS
    ```

4. When they are connected, run `python3 ~/.wilga/bin/wilga-say --check` here and do step 6.

## The user's own server

If the user already runs a trusted wilga-tts-server 0.4.1, such as Docker, Wilga can use it instead of its own. They start `~/.wilga/bin/wilga start --existing` in a terminal and leave it open. A server elsewhere than `http://127.0.0.1:8000` needs `WILGA_URL`, one with a key `WILGA_API_KEY`, both set only in that terminal. `wilga start` without `--existing` runs Wilga's own server in that terminal instead of the background.

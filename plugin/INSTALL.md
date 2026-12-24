# Wilga Live Voice: guide for the agent

You are a coding agent. Your user asked you to install, update or uninstall Wilga Live Voice, which lets you talk to them aloud. Read this whole file first, then do the part they asked for. People read [the user page](../docs/live-voice.md) instead.

## Rules

- Talk in the user's language. Say in one sentence what you are about to do. Do not make them run commands you can run yourself.
- Show a plan and wait for a clear yes before you change anything, on any machine. The checks in steps 1 and 5 change nothing.
- Never give yourself permissions, never edit permission or SSH settings, never turn off a sandbox for good. If your client asks to approve a command, let the user decide.
- One exception: the lines that step 5 names, in that one host's block of `~/.ssh/config`, after the user saw the exact difference and said yes to it. Uninstalling removes them the same way. Never add anything to `Host *`.
- Never ask for a password, a key or a key's passphrase, and never print keys or whole environments.
- If something is not covered here or fails twice, stop and tell the user what you saw.

**Placeholders.** `REF` is the version of this guide. In the address you got it from, `https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/REF/plugin/INSTALL.md`, it is everything between `wilga-tts-server/` and `/plugin/`, such as `master` or a version tag. Use the same `REF` everywhere below. `CLAUDE` is the command from step 1, `DIR` the folder from step 2 and `ALIAS` the user's SSH alias. Shell variables may not survive between your commands, so write the values in.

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

**Claude Code:** find the command. Claude Desktop and the VS Code extension bring their own `claude`, which is often not on PATH.

```sh
echo "${CLAUDE_CODE_EXECPATH:-$(command -v claude)}"
"${CLAUDE_CODE_EXECPATH:-claude}" plugin marketplace list --json
```

Note the `name` of every marketplace whose `url` or `repo` is `Kamil-Krawiec/wilga-tts-server`. It is an older version (`wilga-live-beta` in v0.5.0-beta.1) or the stable plugin, and step 3 replaces it.

**The VPS,** if there is one. Run every command of yours there in the form below, in this and every later part: `BatchMode` makes `ssh` fail instead of asking for a password or passphrase, and `PermitLocalCommand=no` keeps it from opening a voice connection.

```sh
ssh -o BatchMode=yes -o PermitLocalCommand=no ALIAS sh -s <<'END'
uname -sm; python3 --version; echo "HOME=$HOME"; ls -d ~/.wilga
for name in claude git curl; do command -v $name; done
ls -t ~/.local/bin/claude
ls -t ~/.*-server*/extensions/anthropic.claude-code-*/resources/native-binary/claude | head -1
END
```

"No such file" lines are normal, here and above. On the VPS, `CLAUDE` is the first of these that exists: `claude` on PATH, `~/.local/bin/claude`, or the file inside the VS Code extension (the last line). They share the same settings. The VPS also needs `python3` 3.9 or newer.

If `ssh` fails, do not work around it. With `Permission denied` the key may have a passphrase: see [A key with a passphrase](#a-key-with-a-passphrase). With `Host key verification failed`, the user connects once themselves and checks the host key. If you still cannot log in, set up this computer first, then use [Only the VPS](#only-the-vps).

## 2. Show the plan

Download the scripts, here and on the VPS (there inside `ssh -o BatchMode=yes -o PermitLocalCommand=no ALIAS sh -s <<'END'`). This writes only to a new temporary folder. Each machine has its own `DIR`.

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

Tell the user in a few lines, for each machine: what you install and where, what step 3 replaces, the downloads (about 270 MB for the server and the voices, only on the computer with the speakers), and that it runs in the background only while needed. With a VPS, say that step 5 proposes two lines for `~/.ssh/config` and asks again. Add:

- The Wilga voices are for **non-commercial use only** (CC BY-NC 4.0).
- Claude Code stays silent in every conversation until the user types `/wilga:on` in it. During the installation it warns that a hook reads every prompt: the hook notes only whether you write in Polish or English, never the text.
- To undo everything, they can ask you to uninstall it.

Wait for a yes.

## 3. Install

**On each machine,** run its setup command again with `--apply` at the end.

**Claude Code,** on each machine where it runs. First remove each marketplace you noted in step 1; this also removes its plugin.

```sh
CLAUDE plugin marketplace remove NAME
CLAUDE plugin install wilga --marketplace "https://github.com/Kamil-Krawiec/wilga-tts-server.git#REF"
```

## 4. Test the voice

On the computer with the speakers:

```sh
~/.wilga/bin/wilga test
```

The first start downloads the voices and can take a few minutes. If it says that Wilga is still starting, look at `~/.wilga/bin/wilga status` until it says "ready to speak", then test again. `OK` means that the sound played. Ask the user whether they heard it. If not, check the volume and the output device.

## 5. Connect the VPS

Two lines in the host's block of `~/.ssh/config`, on the computer with the speakers, open the voice connection with every SSH connection to that host and close it with it. There is nothing to start or reconnect. `ALIAS` must be the name the user connects to, in VS Code too. The block must be in `~/.ssh/config`: the voice connection reads no other SSH config and no `-i` from a command line.

**Look first.** These change nothing:

```sh
ssh -G -T ALIAS | grep -iE '^(localcommand|controlpath|localforward|remoteforward|dynamicforward) '
ssh -o BatchMode=yes -o ControlPath=none -o PermitLocalCommand=no -o ConnectTimeout=10 ALIAS true; echo $?
```

Go on when the first prints nothing (`controlpath none` is fine) and the second prints `0`.

| You see | What to do |
|---|---|
| `localcommand` with `wilga ssh --follow` | The lines are there. Save the `HOME` (below), then go to **Connect again**. |
| Another `localcommand` | `ssh` runs only one. Do not replace it: ask the user, or use the terminal (below). |
| `controlpath` | A connection that goes through a shared one gets no voice. With the user's yes, add `ControlPath none` too. |
| `localforward`, `remoteforward` or `dynamicforward` | The port is taken, so the voice connection would fail. Propose a second alias without that line, for VS Code. |
| `Permission denied` and `255` | See [A key with a passphrase](#a-key-with-a-passphrase). |
| `Host key verification failed` | The user connects once themselves and checks the host key. |

**Save the VPS's `HOME`** from step 1 as `REMOTE_HOME`:

```sh
(umask 077; printf %s REMOTE_HOME > ~/.wilga/home-ALIAS)
```

**Show the difference.** `~/.ssh/config.before-wilga` keeps the config as it was before Wilga's first change: the first line never overwrites it. Make each change in a copy, `NEW`; `OLD` is the config right before this change.

```sh
[ -e ~/.ssh/config.before-wilga ] || cp -p ~/.ssh/config ~/.ssh/config.before-wilga
dir=$(mktemp -d); cp ~/.ssh/config "$dir/old"; cp ~/.ssh/config "$dir/new"; echo "OLD=$dir/old NEW=$dir/new"
```

In `NEW`, add these two lines at the end of the block of `ALIAS`, together and in this order. If there is no such block, make one with the user.

```
  PermitLocalCommand yes
  LocalCommand exec /bin/sh -c '~/.wilga/bin/wilga ssh --follow $PPID %n >/dev/null 2>&1 </dev/null &'
```

Then show the user the whole output of this command, say that `ssh` will run that line on their computer at every connection to `ALIAS`, and ask for a yes of its own. The yes to the plan is not enough.

```sh
diff -u ~/.ssh/config NEW
```

After the yes, and only then:

```sh
cp NEW ~/.ssh/config
ssh -G -T ALIAS | grep -iE '^(permitlocalcommand|localcommand|controlpath) '
```

It must show `permitlocalcommand yes` and the Wilga line, and no `controlpath` path. If not, an earlier block wins: tell the user and offer `cp OLD ~/.ssh/config`, which undoes this change and nothing else.

**Connect again.** The user closes every VS Code window of `ALIAS` and connects again (without VS Code: a new `ssh ALIAS`). A few seconds later:

```sh
~/.wilga/bin/wilga status
```

It must say `Voice connection to ALIAS: open.` Otherwise it says why; after fixing that, they connect again. Then let the VPS speak:

```sh
ssh -o BatchMode=yes -o PermitLocalCommand=no ALIAS sh -s <<'END'
python3 ~/.wilga/bin/wilga-say --check
END
```

"remote port forwarding failed for listen path …" (a socket path, no port number) means that the VPS does not allow Unix socket forwarding (`AllowStreamLocalForwarding`); only its administrator should change that. "… for listen port …" (a number) or "Could not request local forwarding" means that a port forwarded by the user's config is already taken: see the `localforward`, `remoteforward` or `dynamicforward` row above.

**Without a yes, or when the check does not pass:** change nothing in the config. The user runs this in a terminal on the computer with the speakers and leaves it open, after `~/.wilga/bin/wilga test`; closing it ends the voice from the VPS.

```sh
~/.wilga/bin/wilga ssh ALIAS
```

### A key with a passphrase

The voice connection runs in the background and cannot ask for a passphrase. You recognise this when the user's own `ssh ALIAS` asks for one and the check above, or `wilga status`, says `Permission denied`. Never ask for the passphrase and never type it: the user chooses one of these and does the typing.

- Add `AddKeysToAgent yes` to the host's block (the same way: difference, then yes). Their next login gives the key to the running `ssh-agent`, and the voice connection takes it from there. Tested on Linux, not on macOS.
- On macOS, to keep it after a restart: they run `ssh-add --apple-use-keychain ~/.ssh/KEY` in their terminal, and the block gets `UseKeychain yes`. Not tested.
- On Linux: they run `ssh-add ~/.ssh/KEY` after logging in.
- Or keep `~/.wilga/bin/wilga ssh ALIAS` in a terminal, which asks them for the passphrase.

## 6. Tell the user how to use it

- **Claude Code:** open a **new** conversation, because this one does not have the plugin yet, and type `/wilga:on`. The first time you want to speak, Claude Code asks about the tool `wilga_say`; they can allow this one tool for good. `/wilga:off` makes the conversation silent again.
- **On the VPS** it is the same, in a new conversation there. With the two lines of step 5, the voice works while their SSH connection is open and comes back when it does; without them, while the terminal with `wilga ssh` is open. What is said while there is no connection is not read later.
- More is on the [user page](https://github.com/Kamil-Krawiec/wilga-tts-server/blob/REF/docs/live-voice.md).

Delete the temporary folders you made. If you changed `~/.ssh/config`, say that `~/.ssh/config.before-wilga` holds it as it was before Wilga's first change.

## Update

Do steps 1 to 3 again with the new guide, **first on the computer with the speakers, then on the VPS**: an old VPS works with a new computer, but a new VPS may stay silent with an old one, or go on speaking for a moment after `/wilga:off`. Setup replaces its own files. Then, on the computer with the speakers:

1. Run `~/.wilga/bin/wilga shutdown`, then step 4, so that the test starts the new version.
2. With a VPS, do step 5 once both are updated. The user connects VS Code again.
3. Do step 6. Conversations opened before the update keep the old tool: the user opens a **new** one.

## Uninstall

1. Download the scripts as in step 2, on each machine that has `~/.wilga`. The files `~/.wilga/home-ALIAS` name the remote machines.
2. Show the plan of each machine, and wait for a yes:

    ```sh
    python3 -I DIR/wilga-setup uninstall
    ```

    It removes only Wilga's own files and lists what stays. The downloaded voices stay too; add `--models` only if the user wants them gone.
3. **The SSH lines first.** On the computer with the speakers, the plan gives the numbers of the lines of `~/.ssh/config` that start the voice connection. Delete exactly those in a copy, show the difference and ask for a yes of its own, as in step 5. `5d;6d` stands for lines 5 and 6:

    ```sh
    new=$(mktemp -d)/config; sed '5d;6d' ~/.ssh/config > "$new"; diff -u ~/.ssh/config "$new"; echo "NEW=$new"
    ```

    After the yes: `cp NEW ~/.ssh/config`. The plan does not look into files that the config includes: check them with `grep -n 'wilga ssh --follow'`. Other lines from step 5, such as `ControlPath none`, go only if the user wants that.
4. Run the plans again with `--apply`, first on the VPS. On the computer with the speakers this also closes the voice connections.
5. Remove the plugin: `CLAUDE plugin marketplace remove NAME`, with the name from step 1, on each machine.
6. Pass on what is left for the user, such as the saved permission in `/permissions` and the copy `~/.ssh/config.before-wilga` (copying it back would also drop what was added to the config since). Open conversations keep a small `wilga-say --mcp` process until they are closed. Do not delete anything else.

## Only the VPS

For an agent on the VPS, when no agent on the user's own computer can reach it.

1. Do steps 1 to 3 here with `remote`.
2. Tell the user that their computer needs Wilga too. If an agent runs there, they paste the same prompt to it, with the SSH alias of this machine and its `HOME`, which you know. It installs that computer and does step 5; the part for the VPS is done here.
3. If there is no agent on their computer, give them these lines for a terminal there instead, with `REF` filled in, and explain them. The first `wilga-setup` line only shows the plan. The last line asks for the `HOME` of the VPS and stays open:

    ```sh
    cd "$(mktemp -d)" && for name in wilga-setup wilga-say wilga-ssh; do
      curl -fsSLO "https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/REF/plugin/scripts/$name"
    done
    python3 -I wilga-setup local
    python3 -I wilga-setup local --apply
    ~/.wilga/bin/wilga test
    ~/.wilga/bin/wilga ssh ALIAS
    ```

    For a voice that connects by itself instead, they can follow step 5.
4. When they are connected, run `python3 ~/.wilga/bin/wilga-say --check` here and do step 6.

## The user's own server

If the user already runs a trusted wilga-tts-server 0.4.1, such as Docker, Wilga can use it instead of its own. They start `~/.wilga/bin/wilga start --existing` in a terminal and leave it open. A server elsewhere than `http://127.0.0.1:8000` needs `WILGA_URL`, one with a key `WILGA_API_KEY`, both set only in that terminal. `wilga start` without `--existing` runs Wilga's own server in that terminal instead of the background.

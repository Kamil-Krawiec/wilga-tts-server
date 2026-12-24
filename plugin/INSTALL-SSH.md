# Wilga Live Voice: guide for the agent, remote machine over SSH

This adds to [the main guide](INSTALL.md), which you read first: its rules and placeholders apply here too. Each part below says where it fits in the main steps. `ALIAS` is the user's SSH alias.

## One exception to the rules

- One exception: the lines that [Connect the VPS](#connect-the-vps-after-step-4) names, in that one host's block of `~/.ssh/config`, after the user saw the exact difference and said yes to it. Uninstalling removes them the same way. Never add anything to `Host *`.

## How it works

An agent on a remote machine (a VPS) only sends text over SSH to the computer with the speakers: the VPS gets a small client, with no voices, server or player.

## If you are on the VPS (step 1)

Ask the user to paste the same prompt to an agent on their own computer, which can set up both. If they have no agent there, or it cannot reach this machine with `ssh`, use [Only the VPS](#only-the-vps).

## Check the VPS (with step 1)

Run every command of yours there in the form below, in this and every later part: `BatchMode` makes `ssh` fail instead of asking for a password or passphrase, and `PermitLocalCommand=no` keeps it from opening a voice connection.

```sh
ssh -o BatchMode=yes -o PermitLocalCommand=no ALIAS sh -s <<'END'
uname -sm; python3 --version; echo "HOME=$HOME"; ls -d ~/.wilga
for name in claude git curl; do command -v $name; done
ls -t ~/.local/bin/claude
ls -t ~/.*-server*/extensions/anthropic.claude-code-*/resources/native-binary/claude | head -1
END
```

"No such file" lines are normal, here and above. On the VPS, `CLAUDE` is the first of these that exists: `claude` on PATH, `~/.local/bin/claude`, or the file inside the VS Code extension (the last line). They share the same settings. Look for marketplaces there too, with `CLAUDE plugin marketplace list --json`. The VPS also needs `python3` 3.9 or newer.

If `ssh` fails, do not work around it. With `Permission denied` the key may have a passphrase: see [A key with a passphrase](#a-key-with-a-passphrase). With `Host key verification failed`, the user connects once themselves and checks the host key. If you still cannot log in, set up this computer first, then use [Only the VPS](#only-the-vps).

## Plan and install on the VPS (with steps 2 and 3)

- Run the download of step 2 on the VPS too, inside `ssh -o BatchMode=yes -o PermitLocalCommand=no ALIAS sh -s <<'END'`. Each machine has its own `DIR`.
- There the plan is `python3 -I DIR/wilga-setup remote`.
- Tell the user the plan of each machine: what you install and where, and what step 3 replaces. The voices are downloaded only on the computer with the speakers. Say that [Connect the VPS](#connect-the-vps-after-step-4) proposes two lines for `~/.ssh/config` and asks again.
- After the yes, install on each machine: its setup command with `--apply`, then Claude Code on each machine where it runs.

## Connect the VPS (after step 4)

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

## Tell the user (with step 5)

- **On the VPS** it is the same, in a new conversation there. With the two lines of [Connect the VPS](#connect-the-vps-after-step-4), the voice works while their SSH connection is open and comes back when it does; without them, while the terminal with `wilga ssh` is open. What is said while there is no connection is not read later.
- If you changed `~/.ssh/config`, say that `~/.ssh/config.before-wilga` holds it as it was before Wilga's first change.

## Update

Do steps 1 to 3 again with the new guides, **first on the computer with the speakers, then on the VPS**: an old VPS works with a new computer, but a new VPS may stay silent with an old one, or go on speaking for a moment after `/wilga:off`. Then follow the main guide's [Update](INSTALL.md#update). Between its two items, once both are updated, do [Connect the VPS](#connect-the-vps-after-step-4). The user connects VS Code again.

## Uninstall

These add to the steps of the main guide's [Uninstall](INSTALL.md#uninstall):

- **Steps 1 and 2:** on each machine that has `~/.wilga`. The files `~/.wilga/home-ALIAS` name the remote machines. Show the plan of each machine, and wait for a yes.
- **Before step 3, the SSH lines first.** On the computer with the speakers, the plan gives the numbers of the lines of `~/.ssh/config` that start the voice connection. Delete exactly those in a copy, show the difference and ask for a yes of its own, as in [Connect the VPS](#connect-the-vps-after-step-4). `5d;6d` stands for lines 5 and 6:

    ```sh
    new=$(mktemp -d)/config; sed '5d;6d' ~/.ssh/config > "$new"; diff -u ~/.ssh/config "$new"; echo "NEW=$new"
    ```

    After the yes: `cp NEW ~/.ssh/config`. The plan does not look into files that the config includes: check them with `grep -n 'wilga ssh --follow'`. Other lines that you added to connect the VPS, such as `ControlPath none`, go only if the user wants that.
- **Step 3:** first on the VPS. On the computer with the speakers this also closes the voice connections.
- **Step 4:** on each machine.
- **Step 5:** also name the copy `~/.ssh/config.before-wilga` (copying it back would also drop what was added to the config since).

## Only the VPS

For an agent on the VPS, when no agent on the user's own computer can reach it.

1. Do steps 1 to 3 of the main guide here, with `remote` in place of `local`.
2. Tell the user that their computer needs Wilga too. If an agent runs there, they paste the same prompt to it, with the SSH alias of this machine and its `HOME`, which you know. It installs that computer and connects the VPS; the part for the VPS is done here.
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

    For a voice that connects by itself instead, they can follow [Connect the VPS](#connect-the-vps-after-step-4).
4. When they are connected, run `python3 ~/.wilga/bin/wilga-say --check` here, then do step 5 of the main guide and [Tell the user](#tell-the-user-with-step-5).

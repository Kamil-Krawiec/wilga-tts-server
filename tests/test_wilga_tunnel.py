"""The voice tunnel that lives as long as an ssh connection: `wilga ssh --follow`.

Where OpenSSH's server is installed these tests connect for real: an sshd of this user, on the
loopback interface, with keys and settings of its own. The uvx and the player are stand-ins."""

import functools
import getpass
import json
import os
import runpy
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from test_wilga_service import PLUGIN, SESSION, mac, until  # noqa: F401 (mac is a fixture)

SCRIPT = Path(__file__).parents[1] / "plugin/scripts/wilga-ssh"
SSHD = shutil.which("sshd", path="/usr/sbin:/usr/bin")
LINE = (
    "LocalCommand exec /bin/sh -c "
    "'~/.wilga/bin/wilga ssh --follow $PPID %n >/dev/null 2>&1 </dev/null &'"
)
pidfd = pytest.mark.skipif(
    not (hasattr(os, "pidfd_open") or hasattr(select, "kqueue")), reason="needs os.pidfd_open"
)


class Remote:
    """A VPS on this computer: an sshd, and a ~/.wilga of its own."""

    def __init__(self, mac):  # noqa: F811
        self.mac, home = mac, mac.home
        self.base = home / "r/.wilga"
        (self.base / "sock").mkdir(parents=True, mode=0o700)
        self.base.chmod(0o700)
        (self.base / "role").write_text("remote")
        (self.base / "on").mkdir(mode=0o700)
        (self.base / "on" / SESSION).write_text("normal")
        for name in ("host", "key", "other"):
            keygen = ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(home / name)]
            subprocess.run(keygen, check=True)
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        (home / "sshd_config").write_text(
            f"ListenAddress 127.0.0.1:{port}\nHostKey {home}/host\nPidFile none\nUsePAM no\n"
            f"AuthorizedKeysFile {home}/key.pub\nStrictModes no\nPasswordAuthentication no\n"
        )
        (home / "known").write_text(f"[127.0.0.1]:{port} {(home / 'host.pub').read_text()}")
        self.config = home / "ssh_config"
        self.config.write_text(
            f"Host *\nHostName 127.0.0.1\nPort {port}\nUser {getpass.getuser()}\n"
            f"UserKnownHostsFile {home}/known\nIdentitiesOnly yes\nIdentityAgent none\n"
            f"Host vps\nIdentityFile {home}/key\nPermitLocalCommand yes\n{LINE}\n"
            f"Host locked\nPermitLocalCommand yes\n{LINE}\nIdentityFile {home}/other\n"
        )
        for host in ("vps", "locked"):
            (mac.base / f"home-{host}").write_text(str(home / "r"))
            (mac.base / f"home-{host}").chmod(0o600)
        script = mac.base / "bin/wilga-ssh"  # ssh does not take its settings from $HOME
        text = script.read_text()
        for old, new in [
            ('QUIET = "', f'QUIET = "-F {self.config} '),
            ("SETTLE = 3 ", "SETTLE = 1 "),
        ]:
            assert text.count(old) == 1
            text = text.replace(old, new)
        script.write_text(text)
        self.sshd = subprocess.Popen(
            [SSHD, "-D", "-e", "-f", str(home / "sshd_config")], stderr=subprocess.DEVNULL
        )
        until(lambda: socket.socket().connect_ex(("127.0.0.1", port)) == 0)
        self.open = []

    def connect(self, host="vps", *options, command="sleep 60"):
        """What VS Code does: an ordinary ssh, which runs our LocalCommand."""
        ssh = subprocess.Popen(
            ["ssh", "-F", str(self.config), *options, host, command],
            env=self.mac.env(SHELL="/bin/sh"),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.open.append(ssh)
        return ssh

    def followers(self):
        rows = self.mac.processes().items()
        return {pid: line for pid, line in rows if "/wilga-ssh --follow " in line}

    def tunnels(self):
        return [pid for pid, line in self.mac.processes().items() if "/play.sock -- " in line]

    def sockets(self):
        return {path.name for path in (self.base / "sock").iterdir()}

    def says(self, text):
        """An agent there ends its turn; returns how long that held it up."""
        began = time.monotonic()
        self.mac.answers(text, WILGA_HOME=str(self.base))
        return time.monotonic() - began


@pytest.fixture
def vps(mac):  # noqa: F811
    if not SSHD or sys.platform == "darwin" or not hasattr(os, "pidfd_open"):
        pytest.skip("needs OpenSSH's server on Linux and os.pidfd_open")
    remote = Remote(mac)
    yield remote
    for process in [*remote.open, remote.sshd]:
        process.kill()
        process.communicate()


def test_the_end_of_an_old_connection_leaves_the_new_one_alone(vps, mac):  # noqa: F811
    """After a network failure the new ssh starts before the old one ends."""
    mac.idle_after(1)
    old = vps.connect()
    until(lambda: len(vps.sockets()) == 1)
    first = vps.sockets()
    assert not mac.starts()  # a connection starts the receiver, not its server
    new = vps.connect()
    until(lambda: len(vps.sockets()) == 2)
    assert len(vps.followers()) == len(vps.tunnels()) == 2  # a tunnel's ssh starts no tunnel
    old.kill()
    until(lambda: len(vps.followers()) == len(vps.tunnels()) == 1)
    until(lambda: len(vps.sockets()) == 1)
    assert not vps.sockets() & first
    time.sleep(2.5)  # idle twice: the receiver stays for the new connection
    vps.says("Nowe połączenie.")
    until(lambda: mac.lines("spoken") == ["Nowe połączenie."])
    new.kill()
    until(lambda: not mac.processes().keys() - {vps.sshd.pid})  # now everything ends
    assert not vps.sockets() and not list(mac.base.glob("tunnel-*"))


def test_nothing_said_without_a_connection_is_read_later(vps, mac):  # noqa: F811
    first = vps.connect()
    until(vps.sockets)
    vps.says("Przed przerwą.")
    until(lambda: len(mac.lines("spoken")) == 1)
    first.kill()
    until(lambda: not vps.tunnels())
    assert vps.says("W czasie przerwy.") < 1.5
    began = time.monotonic()
    assert "Carry on without it" in mac.tool("Też w przerwie.", WILGA_HOME=str(vps.base))
    assert time.monotonic() - began < 1.5
    vps.connect()
    until(vps.sockets)
    vps.says("Po przerwie.")  # the same conversation, without /wilga:on
    until(lambda: len(mac.lines("spoken")) == 2)
    time.sleep(0.5)
    assert mac.lines("spoken") == ["Przed przerwą.", "Po przerwie."]


def test_a_sentence_for_a_stalled_connection_is_not_read_when_it_comes_back(vps, mac):  # noqa: F811
    vps.connect()
    until(vps.sockets)
    (tunnel,) = vps.tunnels()
    os.kill(tunnel, signal.SIGSTOP)  # sshd still holds the socket, nobody answers
    try:
        assert vps.says("Stare zdanie.") < 1.5  # the hook waits in the background
        time.sleep(2)
    finally:
        os.kill(tunnel, signal.SIGCONT)
    time.sleep(1)
    vps.says("Nowe zdanie.")
    until(lambda: mac.lines("spoken"))
    time.sleep(0.5)
    assert mac.lines("spoken") == ["Nowe zdanie."]


def test_a_stalled_new_connection_does_not_silence_the_old_one(vps, mac):  # noqa: F811
    vps.connect()
    until(vps.tunnels)
    until(vps.sockets)
    (old,) = vps.tunnels()
    vps.connect()
    until(lambda: len(vps.sockets()) == 2)
    (new,) = set(vps.tunnels()) - {old}
    os.kill(new, signal.SIGSTOP)
    try:
        assert vps.says("Starszym połączeniem.") < 1.5
        until(lambda: mac.lines("spoken"))
    finally:
        os.kill(new, signal.SIGCONT)
    time.sleep(1)
    assert mac.lines("spoken") == ["Starszym połączeniem."]  # and once
    counts = json.loads((mac.base / "status.json").read_text())["counts"]
    assert counts == {"played": 1}  # a connection that was not used is no error


def test_a_slow_test_leaves_nothing_invalid_on_the_other_connection(vps, mac):  # noqa: F811
    for number in (1, 2):
        vps.connect()
        until(lambda number=number: len(vps.sockets()) == number)
    (mac.home / "hold").touch()  # the server starts for longer than a receiver waits for a frame
    release = threading.Timer(3, (mac.home / "hold").unlink)
    release.start()
    out = mac.sh(f"python3 {PLUGIN}/scripts/wilga-say --check", WILGA_HOME=str(vps.base))
    release.join()
    assert out.startswith("OK:") and mac.lines("spoken") == ["Wilga działa."]
    until(lambda: json.loads((mac.base / "status.json").read_text())["counts"])
    time.sleep(0.5)
    assert json.loads((mac.base / "status.json").read_text())["counts"] == {"played": 1}


def test_a_connection_is_not_held_up_and_a_short_one_gets_no_tunnel(vps, mac):  # noqa: F811
    began = time.monotonic()
    short = vps.connect(command="echo done")
    assert short.communicate(timeout=10) == (b"done\n", b"")  # to the end of both outputs
    assert time.monotonic() - began < 1
    until((mac.base / "ssh-vps").exists)
    until(lambda: not vps.followers())
    assert "Voice connection to vps: none.\n" in mac.wilga("status").stdout  # no failure
    assert not vps.sockets() and not (mac.base / "play.sock").exists()


@pytest.mark.parametrize("victim", ["ssh", "follower"])
def test_no_tunnel_survives_a_sigkill(vps, victim):
    ssh = vps.connect()
    until(vps.sockets)
    (follower,) = vps.followers()
    os.kill(ssh.pid if victim == "ssh" else follower, signal.SIGKILL)
    until(lambda: not vps.followers() and not vps.tunnels(), seconds=4)
    until(lambda: not vps.sockets())
    assert victim == "ssh" or ssh.poll() is None


def test_a_shutdown_holds_while_connected_until_the_user_starts_wilga(vps, mac):  # noqa: F811
    vps.connect()
    until(vps.sockets)
    assert "stays off" in mac.wilga("shutdown").stdout
    vps.connect()  # neither a sentence nor a new connection starts it
    assert vps.says("Cisza.") < 1.5
    time.sleep(2.5)
    assert not mac.starts() and not (mac.base / "play.sock").exists()
    assert len(vps.tunnels()) == 1 and len(vps.followers()) == 2
    assert "OK:" in mac.wilga("test").stdout
    until(lambda: len(vps.sockets()) == 2)
    vps.says("Znowu działa.")
    until(lambda: mac.lines("spoken") == ["Wilga działa.", "shop api: Znowu działa."])


@pytest.mark.parametrize(
    "setting",
    [
        "StdinNull yes",
        "ForkAfterAuthentication yes",
        "SessionType none",
        "SessionType subsystem",
        "ClearAllForwardings yes",
        "RequestTTY force",
        "RemoteCommand sleep 1",
    ],
)
def test_settings_of_the_user_do_not_break_the_tunnel(vps, mac, setting):  # noqa: F811
    """The user's own ssh may need them; here only the voice connection reads them."""
    probe = ["ssh", "-F", "none", "-o", setting.replace(" ", "=", 1), "-G", "x"]
    if b"Bad configuration" in subprocess.run(probe, capture_output=True).stderr:
        pytest.skip("this OpenSSH does not know the setting")
    ssh = vps.connect()  # it has read its settings when it runs LocalCommand
    until(vps.followers)
    vps.config.write_text(f"{setting}\n" + vps.config.read_text())
    until(vps.sockets)
    time.sleep(1.5)
    assert len(vps.sockets()) == len(vps.tunnels()) == 1
    ssh.kill()
    until(lambda: not vps.followers() and not vps.tunnels() and not vps.sockets(), seconds=5)


def test_the_tunnel_asks_nothing_about_the_agent(vps, mac):  # noqa: F811
    ask, agent = mac.home / "ask", mac.home / "agent"
    ask.write_text(f"#!/bin/sh\necho asked >> {mac.home}/asked\n")
    ask.chmod(0o755)
    vps.open.append(subprocess.Popen(["ssh-agent", "-D", "-a", agent], stdout=subprocess.PIPE))
    until(agent.exists)
    settings = vps.config.read_text().replace("IdentityAgent none", f"IdentityAgent {agent}")
    vps.config.write_text(settings)
    mac.env = functools.partial(mac.env, SSH_ASKPASS=str(ask), SSH_ASKPASS_REQUIRE="force")
    vps.connect()
    until(vps.followers)
    vps.config.write_text("AddKeysToAgent ask\n" + settings)
    until(vps.sockets)
    assert not mac.lines("asked")


@pidfd
def test_an_old_openssh_gets_no_settings_it_does_not_know(mac):  # noqa: F811
    """A stand-in for OpenSSH before 8.7: there an unknown setting is an error."""
    fake = mac.home / "tools/ssh"
    fake.write_text(
        f'#!/bin/sh\ncase "$*" in *StdinNull*) exit 255;; esac\necho "$@" >> {mac.home}/ran\n'
    )
    fake.chmod(0o755)
    script = mac.base / "bin/wilga-ssh"
    text = script.read_text().replace('"/usr/bin/ssh"', f'"{fake}"')
    script.write_text(text.replace("SETTLE = 3 ", "SETTLE = 0 "))
    (mac.base / "home-vps").write_text(str(mac.home))
    (mac.base / "home-vps").chmod(0o600)
    ssh = subprocess.Popen(["ssh", "-c", "read x"], executable="/bin/sh", stdin=subprocess.PIPE)
    follow = [str(mac.base / "bin/wilga"), "ssh", "--follow", str(ssh.pid), "vps"]
    subprocess.run(follow, env=mac.env(), timeout=15)
    ssh.communicate()
    (ran,) = mac.lines("ran")
    assert "BatchMode=yes" in ran and "cat >/dev/null" in ran


def crash(mac):  # noqa: F811
    (pid,) = [pid for pid, line in mac.processes().items() if "--listen --service" in line]
    os.kill(pid, signal.SIGKILL)
    return pid


def test_an_open_connection_brings_a_crashed_receiver_back(vps, mac):  # noqa: F811
    vps.connect()
    until(vps.sockets)
    pid = crash(mac)
    until(lambda: (mac.base / "receiver.lock").read_text() not in ("", str(pid)), seconds=5)
    assert not mac.starts()  # without its server
    vps.says("Znowu słychać.")
    until(lambda: mac.lines("spoken") == ["Znowu słychać."])


def test_a_receiver_that_keeps_crashing_is_not_started_in_a_loop(vps, mac):  # noqa: F811
    vps.connect()
    until(vps.sockets)
    count = f"open({str(mac.home / 'receivers')!r}, 'a').write('one\\\\n')"
    mac.installed("^    receiver.report\\(\\)$", f"    {count}; time.sleep(1.5); os._exit(1)")
    crash(mac)
    until(lambda: mac.lines("receivers"))
    time.sleep(5)
    assert mac.lines("receivers") == ["one"]
    assert len(vps.tunnels()) == 1


def test_status_says_why_there_is_no_tunnel(vps, mac):  # noqa: F811
    ssh = vps.connect("locked", "-i", str(mac.home / "key"))  # as with a key's password
    until(lambda: "Permission denied" in mac.wilga("status").stdout)
    until(lambda: not vps.followers())  # it does not try again and again
    assert ssh.poll() is None
    status = mac.wilga("status").stdout
    assert "Voice connection to locked: none." in status
    assert "Check: ssh -o BatchMode=yes locked true" in status and "PRIVATE" not in status
    vps.sshd.kill()  # and an unreachable host
    ssh.kill()
    vps.connect("vps", "-o", "ConnectTimeout=1").wait(timeout=5)
    vps.config.write_text(vps.config.read_text().replace("Port ", "Port 1\nPort "))
    fake = subprocess.Popen(["ssh", "-c", "read x"], executable="/bin/sh", stdin=subprocess.PIPE)
    vps.open.append(fake)
    follow = [str(mac.base / "bin/wilga"), "ssh", "--follow", str(fake.pid), "vps"]
    subprocess.run(follow, env=mac.env(), timeout=10)
    assert "Voice connection to vps: none. ssh: connect to host" in mac.wilga("status").stdout


def test_uninstall_closes_connections_and_names_the_ssh_lines(vps, mac):  # noqa: F811
    (mac.home / ".ssh").mkdir(mode=0o700)
    config = mac.home / ".ssh/config"
    config.write_text(
        f"Host vps\n  User ada\n  PermitLocalCommand yes\n  {LINE}\n"
        "Host other\n  PermitLocalCommand yes\n  LocalCommand echo hello\n"
    )
    before = config.read_bytes()
    ssh = vps.connect()
    until(vps.sockets)
    (follower,) = vps.followers()  # it closes its tunnel itself
    by_hand = [str(mac.base / "bin/wilga"), "ssh", "vps"]  # and one in a terminal
    script, option = mac.base / "bin/wilga-ssh", '"PermitLocalCommand=no",'
    lines = vps.config.read_text().split("Host locked")[0].splitlines()
    known = [line.replace(" ", "=", 1) for line in lines if not line.startswith(("Host ", "Local"))]
    settings = "".join(f' "-o", "{line}",' for line in known if "Permit" not in line)
    script.write_text(script.read_text().replace(option, option + settings))
    terminal = subprocess.Popen(by_hand, env=mac.env(), stdout=subprocess.PIPE)
    vps.open.append(terminal)
    until(lambda: len(vps.sockets()) == 2)
    plan = mac.wilga("uninstall").stdout
    for pid in (follower, terminal.pid):
        assert f"Close the voice connection (process {pid})." in plan
    done = mac.wilga("uninstall", "--apply")
    assert done.returncode == 0, done.stderr
    for said in (plan, done.stdout):
        assert f"    3: PermitLocalCommand yes\n    4: {LINE}\n" in said and "    6:" not in said
    assert not vps.followers() and not vps.tunnels() and not mac.base.exists()
    assert ssh.poll() is None and config.read_bytes() == before
    left = vps.connect(command="echo works")  # the forgotten lines do no harm
    assert left.communicate(timeout=10) == (b"works\n", b"")


def test_uninstall_leaves_programs_that_only_look_like_ours(vps, mac):  # noqa: F811
    """What ps shows has no quotes: a command given to an ssh looks like arguments of its own."""
    ours = f"{mac.base}/bin/wilga-ssh --follow 123 vps"
    tunnel = f"-R /r/.wilga/sock/live-0000000a.sock:{mac.base}/play.sock -- vps"
    python = [sys.executable, "-c", "import time; print(flush=True); time.sleep(60)"]
    ssh = ["/usr/bin/ssh", "-F", str(vps.config), "-o", "PermitLocalCommand=no", "vps"]
    commands = [[*ssh, f"echo; : {text}; sleep 60"] for text in (ours, tunnel)]
    commands.append([*python, *ours.split()])
    others = [subprocess.Popen(command, stdout=subprocess.PIPE) for command in commands]
    vps.open += others
    for process in others:
        assert process.stdout.readline() == b"\n"
        (mac.base / f"tunnel-{process.pid}").touch()  # and has a number of an old tunnel
    assert "Close the voice" not in mac.wilga("uninstall").stdout
    assert mac.wilga("uninstall", "--apply").returncode == 0
    time.sleep(0.5)
    assert [process.poll() for process in others] == [None] * 3


@pidfd
def test_only_an_ssh_is_followed(mac):  # noqa: F811
    """The number LocalCommand passed can belong to another program by now."""
    with subprocess.Popen(["sleep", "30"]) as other:
        follow = [str(mac.base / "bin/wilga"), "ssh", "--follow", str(other.pid), "vps"]
        assert subprocess.run(follow, env=mac.env(), timeout=5).returncode == 0
        other.kill()
    assert not (mac.base / "play.sock").exists()


@pidfd
def test_a_process_is_held_not_its_number(monkeypatch):
    watch = runpy.run_path(str(SCRIPT))["watch"]
    process = subprocess.Popen(["sleep", "30"])
    ended = watch(os.getpid(), process.pid)
    assert not ended(0)
    process.kill()
    process.wait()  # the number is free from here on
    monkeypatch.setattr(os, "kill", lambda *_: None)  # as if somebody else had it
    assert ended(1) and ended(0)


def test_macos_waits_with_kqueue(monkeypatch):
    """A stand-in for kqueue, not a real Mac: one queue for both processes, one event each."""
    added, events = [], [["gone"], []]

    class Queue:
        def control(self, changes, count, timeout):
            added.extend(changes or [])
            return events.pop(0) if count and events else []

    for name in ("KQ_FILTER_PROC", "KQ_EV_ADD", "KQ_NOTE_EXIT"):
        monkeypatch.setattr(select, name, name, raising=False)
    monkeypatch.setattr(select, "kqueue", Queue, raising=False)
    monkeypatch.setattr(select, "kevent", lambda *what: what, raising=False)
    ended = runpy.run_path(str(SCRIPT))["watch"](7, 8)
    assert added == [(pid, "KQ_FILTER_PROC", "KQ_EV_ADD", "KQ_NOTE_EXIT") for pid in (7, 8)]
    assert ended(1) and ended(1)  # the event came once


def test_a_build_without_pidfd_says_so(monkeypatch):
    monkeypatch.delattr(select, "kqueue", raising=False)
    monkeypatch.delattr(os, "pidfd_open", raising=False)
    with pytest.raises(SystemExit, match="wilga ssh HOST in a terminal"):
        runpy.run_path(str(SCRIPT))["watch"](os.getpid())

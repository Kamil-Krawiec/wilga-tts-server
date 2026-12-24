"""Wilga in the background: /wilga:test or /wilga:on starts it, silence stops it, speech wakes it.

Real processes in a HOME of their own: the hooks as Claude Code runs them, the launcher, the
receiver and `wilga serve`. A stand-in for uvx is the server and a fake player is the speaker.
"""

import fcntl
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

PLUGIN = Path(__file__).parents[1] / "plugin"
SETUP = PLUGIN / "scripts/wilga-setup"
HOOKS = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
SESSION = "0d3c5a52-1f43-4c1f-9b8e-2f1c7a3e9b10"
OTHER = "9f1e2d3c-0000-4000-8000-000000000001"
# The server: logs each start and each text it reads; waits for $HOME/hold to go away.
UVX = f"""#!{sys.executable}
import http.server, json, os, pathlib, socket, struct, sys, time
home = pathlib.Path(os.environ['HOME'])
with open(home / 'starts', 'a') as log:
    log.write(json.dumps({{'env': dict(os.environ), 'argv': sys.argv}}) + '\\n')
if (home / 'fail').exists():
    sys.exit(1)
while (home / 'hold').exists():
    time.sleep(0.05)
WAV = (struct.pack('<4sI4s4sIHHI', b'RIFF', 236, b'WAVE', b'fmt ', 16, 1, 1, 24000)
       + struct.pack('<IHH4sI', 48000, 2, 16, b'data', 200) + bytes(200))
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{{"status":"ok"}}')
    def do_POST(self):
        assert self.headers['Authorization'] == 'Bearer ' + os.environ['API_KEY']
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        with open(home / 'spoken', 'a') as log:
            log.write(body['input'] + '\\n')
        self.send_response(200)
        self.end_headers()
        self.wfile.write(WAV)
    def log_message(self, *args):
        pass
if (home / 'child').exists() and os.fork():  # the real uvx has the server as a child
    os.wait()
    sys.exit()
server = http.server.HTTPServer(('127.0.0.1', 0), Handler, bind_and_activate=False)
server.socket.close()
server.socket = socket.socket(fileno=3)
server.serve_forever()
"""


class Computer:
    """One user's computer: a HOME with Wilga set up, and conversations on it."""

    def __init__(self, home):
        self.home, self.base = home, home / ".wilga"

    def env(self, session=SESSION, **extra):
        return {
            "HOME": str(self.home),
            "PATH": f"{self.home / 'tools'}:/usr/bin:/bin",
            "CLAUDE_PLUGIN_ROOT": str(PLUGIN),
            "CLAUDE_CODE_SESSION_ID": session,
            "ANTHROPIC_API_KEY": "sk-secret-of-the-chat",
            **extra,
        }

    def sh(self, line, payload=None, **env):
        result = subprocess.run(
            ["sh", "-c", line],
            input=json.dumps(payload) if payload else "",
            env=self.env(**env),
            cwd=self.home,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert (result.returncode, result.stderr) == (0, ""), result.stderr
        return result.stdout

    def command(self, name, **env):
        text = (PLUGIN / "commands" / f"{name}.md").read_text()
        (line,) = re.findall(r"^!`(.+)`$", text, flags=re.MULTILINE)
        return self.sh(line, **env)

    def wilga(self, *args, **env):
        return subprocess.run(
            [str(self.home / ".local/bin/wilga"), *args],
            env=self.env(**env),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def answers(self, text, session=SESSION, **env):
        """The agent ends its turn; returns what the Stop hook printed."""
        payload = {
            "session_id": session,
            "cwd": "/home/me/shop-api",
            "hook_event_name": "Stop",
            "last_assistant_message": f"🔊 {text}",
        }
        return self.sh(HOOKS["Stop"][0]["hooks"][0]["command"], payload, session=session, **env)

    def tool(self, text, **env):
        """The agent calls wilga_say, through the PreToolUse hook; returns the tool's answer."""
        (gate,) = [hook["command"] for hook in HOOKS["PreToolUse"][0]["hooks"]]
        call = {"text": text}
        self.sh(
            gate, {"session_id": SESSION, "tool_use_id": "toolu_01A", "tool_input": call}, **env
        )
        request = {"name": "wilga_say", "arguments": call}
        request["_meta"] = {"claudecode/toolUseId": "toolu_01A"}
        line = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": request}
        return self.sh(f"python3 {PLUGIN}/scripts/wilga-say --mcp", line, **env)

    def lines(self, name):
        path = self.home / name
        return path.read_text().splitlines() if path.exists() else []

    def starts(self):
        return [json.loads(line) for line in self.lines("starts")]

    def state(self):
        try:
            return json.loads((self.base / "status.json").read_text()).get("state")
        except (OSError, ValueError):
            return None

    def installed(self, pattern, new):
        """Change a value in the installed copy only, which is the receiver's."""
        path = self.base / "bin/wilga-say"
        text, found = re.subn(pattern, new, path.read_text(), flags=re.M)
        assert found == 1
        path.write_text(text)

    def idle_after(self, seconds):
        self.installed("^IDLE = .*$", f"IDLE = {seconds}")

    def processes(self):
        """Every process that runs from this HOME."""
        rows = subprocess.run(["ps", "-wwaxo", "pid=,command="], capture_output=True, text=True)
        mark = f"{self.home}/"
        found = [row.split(None, 1) for row in rows.stdout.splitlines() if mark in row]
        return {int(pid): line for pid, line in found}


def until(condition, seconds=10):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert condition()


def plugin_with(mac, *changes):
    """A copy of the plugin with some code replaced, for `CLAUDE_PLUGIN_ROOT`."""
    copy = mac.home / "plugin"
    shutil.copytree(PLUGIN, copy)
    script = copy / "scripts/wilga-say"
    text = script.read_text()
    for old, new in changes:
        assert text.count(old) == 1
        text = text.replace(old, new)
    script.write_text(text)
    return {"CLAUDE_PLUGIN_ROOT": str(copy)}


def patient(mac):
    """/wilga:on sees how the start ends, however busy the computer is: 3 s may be too short."""
    return plugin_with(mac, ("\nSTART_WAIT = 3 ", "\nSTART_WAIT = 30 "))


def slow_link(mac):
    """The first sentence arrives 1.5 s after its connection."""
    pause = "time.sleep(PAUSE.pop() if PAUSE else 0); sock.sendall(data)"
    start = ("\nVERSION = ", "\nPAUSE = [1.5]\nVERSION = ")
    return plugin_with(mac, ("sock.sendall(data)", pause), start)


@pytest.fixture
def mac():
    home = Path(tempfile.mkdtemp(prefix="wb", dir="/tmp"))  # short: it holds a socket
    (home / "tools").mkdir()
    (home / "tools/uvx").write_text(UVX)
    (home / "tools/afplay").write_text(f"#!/bin/sh\necho played >> {home}/played\n")
    for tool in (home / "tools").iterdir():
        tool.chmod(0o755)
    (home / ".cache/huggingface/hub/models--lion-ai--wilga").mkdir(parents=True)
    computer = Computer(home)
    subprocess.run(
        [sys.executable, str(SETUP), "local", "--apply"],
        env=computer.env(),
        check=True,
        capture_output=True,
    )
    yield computer
    for pid in computer.processes():
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    shutil.rmtree(home, ignore_errors=True)


@pytest.mark.parametrize("name", ["on", "quiet"])
def test_turning_the_voice_on_starts_wilga(mac, name):
    out = mac.command(name)
    assert "in the background. It stops after 10 minutes without speech" in out
    assert "/wilga:shutdown" in out
    until(lambda: mac.state() == "ready")
    mac.answers("Gotowe.")
    until(lambda: mac.lines("played"))
    assert mac.lines("spoken") == ["Gotowe."]
    assert "in the background" not in mac.command(name)  # it runs: nothing to say, no new start
    assert len(mac.starts()) == 1
    assert "ready to speak" in mac.command("status")


def test_the_command_does_not_wait_for_a_slow_start_or_download(mac):
    (mac.home / "hold").touch()
    shutil.rmtree(mac.home / ".cache")
    started = time.monotonic()
    out = mac.command("on")
    assert time.monotonic() - started < 5
    assert "downloads the voices once" in out and "/wilga:status" in out
    assert "downloads the voices once" in mac.command("status")
    started = time.monotonic()
    mac.answers("Pierwsze zdanie.")
    assert time.monotonic() - started < 2
    time.sleep(0.5)
    assert mac.lines("spoken") == []
    (mac.home / "hold").unlink()
    until(lambda: mac.lines("spoken") == ["Pierwsze zdanie."])  # it waited, it is not lost


def test_what_waits_for_the_start_does_not_go_stale(mac):
    mac.installed('"stop": 60', '"stop": 1')
    (mac.home / "hold").touch()
    mac.command("on")
    mac.answers("Czekam.")
    time.sleep(1.5)
    (mac.home / "hold").unlink()
    until(lambda: mac.lines("spoken") == ["Czekam."])


def test_two_conversations_at_once_start_one_server(mac):
    lines = [
        subprocess.Popen(
            [sys.executable, str(PLUGIN / "scripts/wilga-say"), "--on"],
            env=mac.env(session=session),
            stdout=subprocess.DEVNULL,
        )
        for session in (SESSION, OTHER)
    ]
    assert [line.wait(timeout=10) for line in lines] == [0, 0]
    until(lambda: mac.state() == "ready")
    time.sleep(0.5)
    assert len(mac.starts()) == 1
    receivers = [line for line in mac.processes().values() if "--listen --service" in line]
    assert len(receivers) == 1
    mac.answers("Raz.")
    mac.answers("Dwa.", session=OTHER)
    until(lambda: len(mac.lines("spoken")) == 2)


def test_silence_stops_everything_and_the_next_sentence_starts_it_again(mac):
    mac.idle_after(1)
    mac.command("on")
    until(lambda: mac.starts() and not mac.processes())
    assert not (mac.base / "play.sock").exists()
    assert "so does the next sentence" in mac.command("status")
    mac.answers("Znowu jestem.")
    until(lambda: mac.lines("played"))
    assert mac.lines("spoken") == ["Znowu jestem."] and len(mac.starts()) == 2


def test_the_idle_time_counts_from_the_end_of_the_sound(mac):
    mac.idle_after(2)
    player = mac.home / "tools/afplay"
    player.write_text(f"#!/bin/sh\nsleep 3\necho played >> {mac.home}/played\n")
    mac.command("on")
    mac.answers("Długie zdanie.")
    until(lambda: mac.lines("played"))
    time.sleep(1)
    assert mac.state() == "ready"
    until(lambda: not mac.processes())


@pytest.mark.parametrize("ending", ["off", "end"])
def test_a_conversation_that_stops_leaves_the_other_one_speaking(mac, ending):
    for session in (SESSION, OTHER):
        mac.command("on", session=session)
    until(lambda: mac.state() == "ready")
    mac.answers("Mówi A.")
    mac.answers("Mówi B.", session=OTHER)
    until(lambda: sorted(mac.lines("spoken")) == ["Mówi A.", "Mówi B."])
    if ending == "off":
        mac.command("off")
    else:
        (hook,) = HOOKS["SessionEnd"][0]["hooks"]
        mac.sh(hook["command"], {"session_id": SESSION, "reason": "prompt_input_exit"})
    assert [path.name for path in (mac.base / "on").iterdir()] == [OTHER]
    mac.answers("Nie.")
    assert "Not spoken" in mac.tool("Też nie.")
    mac.answers("Dalej mówi B.", session=OTHER)
    until(lambda: "Dalej mówi B." in mac.lines("spoken"))
    time.sleep(0.5)
    assert len(mac.lines("spoken")) == 3 and len(mac.starts()) == 1


def leaves(mac, ending, session=SESSION, **env):
    """The user types /wilga:off, or ends the conversation."""
    if ending == "off":
        assert mac.command("off", session=session, **env).startswith(
            "Voice is off in this conversation."
        )
    else:
        (hook,) = HOOKS["SessionEnd"][0]["hooks"]
        mac.sh(hook["command"], {"session_id": session, "reason": "prompt_input_exit"}, **env)


def queued(mac, count):
    """Wait until `count` sentences wait in the receiver, whose worker still starts the server."""
    until(lambda: json.loads((mac.base / "status.json").read_text())["pending"] == count)


@pytest.mark.parametrize("ending", ["off", "end"])
def test_what_waits_for_the_first_download_is_dropped_with_the_voice(mac, ending):
    """And only of this conversation."""
    (mac.home / "hold").touch()
    shutil.rmtree(mac.home / ".cache")
    for session in (SESSION, OTHER):
        mac.command("on", session=session)
    mac.answers("Pierwsze stare.")
    queued(mac, 1)
    mac.answers("Stare w kolejce.")
    queued(mac, 2)
    mac.answers("Inna rozmowa.", session=OTHER)
    queued(mac, 3)
    leaves(mac, ending)
    queued(mac, 1)
    mac.command("on")
    mac.answers("Stare w kolejce.")  # the same words again are new: the old ones were not heard
    queued(mac, 2)
    (mac.home / "hold").unlink()
    until(lambda: len(mac.lines("spoken")) == 2)
    time.sleep(0.5)
    spoken = [line.removeprefix("shop api: ") for line in mac.lines("spoken")]
    assert sorted(spoken) == ["Inna rozmowa.", "Stare w kolejce."]


@pytest.mark.parametrize("again", [False, True])
def test_a_sentence_on_its_way_when_the_voice_goes_off_is_not_spoken(mac, again):
    """It left before /wilga:off and arrives after it, also when the voice is on again by then."""
    (mac.home / "hold").touch()
    mac.command("on")
    mac.answers("W drodze.", **slow_link(mac))
    time.sleep(0.7)  # its connection is open and the consent is checked
    mac.command("off")
    if again:
        mac.command("on")
    time.sleep(1.5)
    (mac.home / "hold").unlink()
    if not again:
        mac.command("on")
    until(lambda: mac.state() == "ready")
    mac.answers("Nowe.")
    until(lambda: "Nowe." in mac.lines("spoken"))
    time.sleep(0.5)
    assert mac.lines("spoken") == ["Nowe."]


@pytest.mark.parametrize("ending", ["off", "end"])
def test_a_vps_drops_its_sentences_through_every_forward(mac, ending):
    """The newest forward may lead nowhere, or to another computer than the one that has them."""
    (mac.home / "hold").touch()
    mac.command("on")
    remote = mac.home / "r/.wilga"
    for folder in ("sock", "on"):
        (remote / folder).mkdir(parents=True, mode=0o700)
    remote.chmod(0o700)
    (remote / "role").write_text("remote")
    (remote / "on" / OTHER).write_text("normal")
    os.link(mac.base / "play.sock", remote / "sock/live-0000000a.sock")
    vps = {"WILGA_HOME": str(remote)}
    mac.answers("Lokalne.")
    queued(mac, 1)
    mac.answers("Zdalne.", session=OTHER, **vps)
    queued(mac, 2)
    with socket.socket(socket.AF_UNIX) as stalled:  # connects, and never answers
        stalled.bind(str(remote / "sock/live-0000000b.sock"))
        stalled.listen(4)
        os.utime(remote / "sock/live-0000000b.sock", (time.time() + 5, time.time() + 5))
        started = time.monotonic()
        leaves(mac, ending, session=OTHER, **vps)
        assert time.monotonic() - started < (1 if ending == "end" else 4)  # no hook waits for it
        queued(mac, 1)
    (mac.home / "hold").unlink()
    until(lambda: mac.lines("played"))
    time.sleep(0.5)
    assert mac.lines("spoken") == ["Lokalne."]


@pytest.mark.parametrize(
    ("typed", "spoken"),
    [(["quiet"], ["Nowe.", "W drodze."]), (["off", "on"], ["Nowe."])],
)
def test_a_late_sentence_costs_the_voice_that_is_on_nothing(mac, typed, spoken):
    """Its sender looks again after the answer, when newer sentences may wait already."""
    (mac.home / "hold").touch()
    mac.command("on")
    mac.answers("W drodze.", **slow_link(mac))
    time.sleep(0.7)  # its connection is open and the consent is checked
    for name in typed:
        mac.command(name)
    mac.answers("Nowe.")
    queued(mac, 1)
    time.sleep(2)
    (mac.home / "hold").unlink()
    until(lambda: len(mac.lines("spoken")) == len(spoken))
    time.sleep(0.5)
    assert sorted(mac.lines("spoken")) == spoken


def test_a_sentence_sent_while_wilga_goes_to_sleep_is_spoken_once(mac):
    mac.idle_after(1)
    slow = slow_link(mac)
    mac.command("on")
    until(lambda: mac.state() == "ready")
    mac.answers("W ostatniej chwili.", **slow)
    until(lambda: mac.lines("played"))
    until(lambda: not mac.processes())
    assert mac.lines("spoken") == ["W ostatniej chwili."] and len(mac.starts()) == 2


def test_an_update_wakes_wilga_too(mac):
    mac.idle_after(1)
    mac.command("on")
    until(lambda: mac.starts() and not mac.processes())
    started = time.monotonic()
    assert "Queued" in mac.tool("Mam przyczynę.")
    assert time.monotonic() - started < 4
    until(lambda: mac.lines("spoken") == ["Mam przyczynę."])


def test_the_test_starts_wilga_and_leaves_the_conversation_silent(mac):
    out = mac.command("test")
    assert out.startswith("OK: the test sentence played on the receiver.\n")
    assert "Voice in this conversation: off. /wilga:on turns it on." in out
    assert mac.lines("spoken") == ["Wilga działa."]
    mac.answers("Nie.")
    assert "Not spoken" in mac.tool("Też nie.")
    assert "Queued" in mac.tool("Test narzędzia głosu.")  # the one test call
    assert "Not spoken" in mac.tool("Test narzędzia głosu.")
    until(lambda: len(mac.lines("spoken")) == 2)
    time.sleep(0.5)
    assert mac.lines("spoken") == ["Wilga działa.", "Test narzędzia głosu."]
    assert len(mac.starts()) == 1 and not list((mac.base / "on").glob("*"))


def test_the_test_says_that_a_long_start_goes_on_and_nothing_is_lost(mac):
    """A download may outlast the wait and the ticket, so the ticket counts from the answer."""
    mac.installed('"test": 30}', '"test": 1}')
    mac.installed("^TEST_WAIT = .*$", "TEST_WAIT = 2")
    (mac.home / "hold").touch()
    shutil.rmtree(mac.home / ".cache")
    asked = time.time()
    out = mac.command("test")
    assert out.startswith("Silent for now: Wilga is still starting.")
    assert (mac.base / "test" / SESSION).stat().st_mtime > asked + 1.5
    assert "Queued" in mac.tool("Test narzędzia głosu.")
    assert mac.wilga("test").stdout.startswith("Silent for now:")  # the same wait on both sides
    assert mac.lines("spoken") == []
    (mac.home / "hold").unlink()
    until(lambda: len(mac.lines("spoken")) == 3)
    *tests, call = mac.lines("spoken")
    assert tests == ["Wilga działa."] * 2 and call.endswith("Test narzędzia głosu.")


def test_the_test_explains_a_failed_start_and_tries_again(mac):
    (mac.home / "fail").touch()
    assert mac.command("test").startswith("Silent: Wilga could not start its server. Wilga did")
    assert len(mac.starts()) <= 2  # the start itself and the sentence, no loop
    assert not (mac.base / "test").exists()  # and no ticket for the tool
    (mac.home / "fail").unlink()
    assert mac.command("test").startswith("OK:")


def test_the_test_explains_a_receiver_that_cannot_start(mac):
    mac.installed("^def player.*$", "def player():\n    return None\n\n\ndef unused():")
    started = time.monotonic()
    out = mac.command("test")
    assert out.startswith("Silent: Wilga did not start. Wilga: no audio player found")
    assert time.monotonic() - started < 5
    (mac.base / "bin/wilga").unlink()
    assert mac.command("test").startswith("Silent: Wilga is not installed completely.")


def test_only_the_users_test_or_a_conversation_with_the_voice_on_wakes_wilga(mac):
    mac.answers("Nie.")
    check = mac.sh(f"python3 {PLUGIN}/scripts/wilga-say --check")  # an agent can run this one
    assert check.startswith("Silent: Wilga is not running.") and "/wilga:test" in check
    codex = {"jsonrpc": "2.0", "id": 1, "method": "tools/call"}
    codex["params"] = {"name": "wilga_say", "arguments": {"text": "Codex."}}
    line = f"unset CLAUDE_CODE_SESSION_ID; python3 {PLUGIN}/scripts/wilga-say --mcp"
    assert "Not spoken" in mac.sh(line, codex)  # a client without conversations
    time.sleep(0.5)
    assert not mac.processes() and not mac.starts()


def test_a_muted_voice_starts_nothing(mac):
    mac.command("mute")
    assert "muted" in mac.command("on")
    assert mac.command("test").startswith("Silent: the voice is muted.")
    mac.answers("Nie.")
    time.sleep(0.5)
    assert not mac.processes()


@pytest.mark.parametrize("name", ["quiet", "test"])
def test_shutdown_lasts_until_the_user_starts_wilga_again(mac, name):
    mac.command("on")
    until(lambda: mac.state() == "ready")
    out = mac.command("shutdown")
    assert out.startswith("Wilga is shut down and its memory is free.\n")
    until(lambda: not mac.processes())
    mac.answers("Nie.")
    assert "Wilga is shut down." in mac.command("status")
    time.sleep(0.5)
    assert not mac.processes() and mac.lines("spoken") == []
    assert mac.command("shutdown").startswith("Wilga was not running.")
    mac.command(name)
    until(lambda: mac.state() == "ready")
    mac.command("shutdown")
    assert mac.command("test").startswith("OK:")  # and again, at once


def test_shutdown_during_a_slow_start(mac):
    (mac.home / "hold").touch()
    mac.command("on")
    mac.answers("Nie.")
    mac.command("shutdown")
    until(lambda: not mac.processes())


def test_shutdown_also_ends_a_receiver_that_is_still_starting(mac):
    """A sentence spoken just before may have started one; it goes on after the shutdown."""
    mac.command("on")
    launcher = [str(mac.base / "bin/wilga"), "service"]
    late = subprocess.Popen(launcher, env=mac.env(), stdout=subprocess.DEVNULL)
    late.send_signal(signal.SIGSTOP)
    mac.command("shutdown")
    late.send_signal(signal.SIGCONT)
    assert late.wait(timeout=10) == 0
    until(lambda: not mac.processes())


def test_a_failed_start_is_explained_and_tried_again(mac):
    plugin = patient(mac)
    (mac.home / "fail").touch()
    out = mac.command("on", **plugin)
    assert "Note: Wilga could not start its server. Wilga did not start. Check uvx" in out
    said = json.loads(mac.answers("Pierwsze."))  # the user sees why the sentence is lost
    assert said["systemMessage"].startswith("Wilga could not start its server.")
    assert "Pierwsze" not in said["systemMessage"]
    until(lambda: len(mac.starts()) == 2 and mac.state() == "failed")
    assert "the server did not start" in mac.command("status")
    (mac.home / "fail").unlink()
    # A new try, not the old reason.
    assert "Wilga runs in the background" in mac.command("on", **plugin)
    mac.answers("Drugie.")
    until(lambda: mac.lines("spoken") == ["Drugie."])
    assert mac.answers("Trzecie.") == ""


def test_a_slow_new_try_is_not_reported_as_the_old_failure(mac):
    """The receiver may need a while to act on /wilga:on, such as on a busy computer."""
    mac.installed("^ {12}self.nudged = True$", " " * 12 + "time.sleep(0.8); self.nudged = True")
    plugin = patient(mac)
    (mac.home / "fail").touch()
    assert "could not start" in mac.command("on", **plugin)
    (mac.home / "fail").unlink()
    assert "Wilga runs in the background" in mac.command("on", **plugin)


def test_a_failed_first_start_is_not_called_a_download(mac):
    shutil.rmtree(mac.home / ".cache")
    (mac.home / "fail").touch()
    out = mac.command("on", **patient(mac))
    assert "Note: Wilga could not start its server. Wilga did not start." in out


@pytest.mark.parametrize("how", ["link", "folder", "read-only"])
def test_a_log_that_cannot_be_written_is_named_and_the_voice_still_turns_on(mac, how):
    log, elsewhere = mac.base / "service.log", mac.home / "elsewhere"
    elsewhere.write_text("not Wilga's line\n")
    if how == "link":
        log.symlink_to(elsewhere)
    elif how == "folder":
        log.mkdir()
    else:
        if os.geteuid() == 0:
            pytest.skip("root writes any file")
        log.write_text("an old line\n")
        log.chmod(0o400)
    out = mac.command("on")
    assert f"Note: Wilga did not start: it cannot write its log {log}" in out
    assert "## Voice is on in this conversation" in out
    assert mac.command("test").startswith("Silent: Wilga did not start: it cannot write its log")
    mac.answers("Nie.")
    assert "not Wilga's line" not in out and "an old line" not in out
    assert elsewhere.read_text() == "not Wilga's line\n" and not mac.processes()


@pytest.mark.parametrize("models", [True, False])
def test_without_uv_the_user_learns_what_to_install(mac, models):
    if not models:
        shutil.rmtree(mac.home / ".cache")
    if any(Path(folder, "uvx").exists() for folder in ("/opt/homebrew/bin", "/usr/local/bin")):
        pytest.skip("uvx is installed for the whole computer")
    (mac.home / "tools/uvx").unlink()
    out = mac.command("on", **patient(mac))
    assert "Note: Wilga could not start its server. Install uv" in out
    assert list(json.loads(mac.wilga("serve").stdout)) == ["error"]  # never "downloading"


def test_uvx_is_found_outside_path(mac):
    """An app started from the Dock does not have ~/.local/bin on PATH."""
    (mac.home / "tools/uvx").rename(mac.home / ".local/bin/uvx")
    mac.command("on")
    until(lambda: mac.state() == "ready")


def test_the_key_and_the_chats_secrets_stay_private(mac):
    mac.command("on", WILGA_VOICE="james")
    until(lambda: mac.state() == "ready")
    mac.answers("Tajne zdanie.")
    until(lambda: mac.lines("played"))
    ((start,), key) = (mac.starts(), mac.starts()[0]["env"]["API_KEY"])
    assert len(key) == 64
    assert "ANTHROPIC_API_KEY" not in start["env"] and "WILGA_VOICE" not in start["env"]
    assert not [name for name in start["env"] if name.startswith("CLAUDE")]
    listing = subprocess.run(["ps", "-wwaxo", "command="], capture_output=True, text=True).stdout
    assert key not in listing
    for path in mac.base.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            assert key.encode() not in content and b"Tajne" not in content, path
            assert path.stat().st_mode & 0o077 == 0 or path.parent != mac.base, path


# A terminal, an existing server and a crash.


def foreground(mac, *args, **env):
    process = subprocess.Popen(
        [str(mac.home / ".local/bin/wilga"), "start", *args],
        env=mac.env(**env),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    until(lambda: (mac.base / "play.sock").exists() or process.poll() is not None)
    return process


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_wilga_start_takes_over_and_runs_until_ctrl_c(mac):
    mac.idle_after(1)
    mac.command("on", WILGA_LANGUAGE="pl")
    until(lambda: mac.state() == "ready")
    process = foreground(mac, WILGA_URL=f"http://127.0.0.1:{free_port()}")
    until(lambda: len(mac.starts()) == 2)
    until(lambda: not [line for line in mac.processes().values() if "--service" in line])
    until((mac.base / "play.sock").exists)  # the one in the terminal took over
    assert "in the background" not in mac.command("on")  # it uses the one in the terminal
    time.sleep(2)  # longer than IDLE
    assert process.poll() is None and len(mac.starts()) == 2
    mac.answers("Z terminala.")
    until(lambda: mac.lines("spoken") == ["Z terminala."])
    process.send_signal(signal.SIGINT)
    out, _ = process.communicate(timeout=10)
    assert "Stopping Wilga in the background" in out and "stays off until" in out
    mac.answers("Nie.")  # Ctrl+C means stop, so speech does not start it again
    time.sleep(0.5)
    assert not mac.processes()


def test_wilga_start_runs_again_at_once(mac):
    """The connections of the last run keep the port in TIME_WAIT for about a minute."""
    env = {"WILGA_URL": f"http://127.0.0.1:{free_port()}"}
    for number in (1, 2, 3):
        process = foreground(mac, **env)
        assert process.poll() is None, process.communicate()[0]
        assert mac.wilga("test").stdout.startswith("OK:")
        process.send_signal(signal.SIGINT)
        process.wait(timeout=10)
        assert len(mac.starts()) == number and not mac.processes()


@pytest.mark.parametrize("address", ["127.0.0.1", "0.0.0.0"])
def test_wilga_start_never_shares_the_port_of_another_program(mac, address):
    """macOS lets SO_REUSEADDR bind 127.0.0.1 next to a server on every address."""
    with socket.create_server((address, 0)) as other:
        port = other.getsockname()[1]
        out = foreground(mac, WILGA_URL=f"http://127.0.0.1:{port}").communicate(timeout=10)[0]
        assert f"Another program uses port {port}" in out and "WILGA_URL" in out
    assert not mac.starts() and not mac.processes()


def test_an_existing_server_is_used_and_never_stopped(mac):
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    os.set_inheritable(listener.fileno(), True)
    server = f"{mac.home}/tools/uvx wilga-tts-server==0.4.1"  # it looks like Wilga's own
    script = f"exec 3<&{listener.fileno()}; exec {sys.executable} {server}"
    own = subprocess.Popen(
        ["bash", "-c", script],
        env=mac.env(API_KEY="mine"),
        close_fds=False,
        start_new_session=True,
    )
    listener.close()
    env = {"WILGA_URL": f"http://127.0.0.1:{port}", "WILGA_API_KEY": "mine"}
    process = foreground(mac, "--existing", **env)
    try:
        mac.command("on")
        mac.answers("Własny serwer.")
        until(lambda: mac.lines("spoken") == ["Własny serwer."])
        assert len(mac.starts()) == 1  # only the user's own
        mac.command("shutdown")
        process.wait(timeout=5)
        assert own.poll() is None
        process = foreground(mac, "--existing", **env)  # after a crash as well
        process.kill()
        process.wait()
        until(lambda: not any("--listen" in line for line in mac.processes().values()))
        assert mac.command("test").startswith("OK:")
        mac.command("shutdown")
        assert own.poll() is None
        process = foreground(mac, "--existing", **env)
        assert mac.wilga("uninstall", "--apply").returncode == 0
        process.wait(timeout=5)
        assert own.poll() is None
    finally:
        own.kill()
        own.wait()


def test_a_crashed_receiver_takes_its_server_along_and_is_replaced(mac):
    mac.command("on")
    until(lambda: mac.state() == "ready")
    os.kill(int((mac.base / "receiver.lock").read_text()), signal.SIGKILL)
    assert (mac.base / "play.sock").exists()  # stale
    mac.answers("Po awarii.")  # at once: the old server may still be ending
    until(lambda: mac.lines("spoken") == ["Po awarii."])
    servers = [line for line in mac.processes().values() if "--sd-activate" in line]
    assert len(servers) == 1


def test_wilga_start_waits_for_the_server_of_a_crashed_receiver(mac):
    uvx = mac.home / "tools/uvx"
    slow = "import signal; signal.signal(15, lambda *_: (time.sleep(1), os._exit(0)))\nserver.serve"
    uvx.write_text(uvx.read_text().replace("server.serve", slow))
    mac.command("on")
    until(lambda: mac.state() == "ready")
    crashed = (mac.base / "receiver.lock").read_text()
    os.kill(int(crashed), signal.SIGKILL)
    process = foreground(mac, WILGA_URL=f"http://127.0.0.1:{free_port()}")
    until(lambda: process.poll() is not None or len(mac.starts()) == 2)
    assert process.poll() is None, process.communicate()[0]
    until(lambda: (mac.base / "receiver.lock").read_text() not in ("", crashed))
    assert mac.command("test").startswith("OK:")


@pytest.mark.parametrize("next_step", ["on", "test", "start"])
def test_a_crashed_wilga_start_needs_no_cleaning_by_hand(mac, next_step):
    env = {"WILGA_URL": f"http://127.0.0.1:{free_port()}"}
    process = foreground(mac, **env)
    process.kill()
    process.wait()
    if next_step == "start":
        old = (mac.base / "receiver.lock").read_text()
        process = foreground(mac, **env)
        until(lambda: (mac.base / "receiver.lock").read_text() not in ("", old))
    else:
        until(lambda: not any("--listen" in line for line in mac.processes().values()))
        mac.command(next_step)
        until(lambda: mac.state() == "ready")  # in the background, so it also stops by itself
    assert mac.command("test").startswith("OK:")
    servers = [line for line in mac.processes().values() if "--sd-activate" in line]
    assert len(servers) == 1 and len(mac.starts()) == 2
    if next_step == "start":
        process.send_signal(signal.SIGINT)
        process.wait(timeout=10)
        until(lambda: not mac.processes())


def test_a_server_that_lost_its_supervisor_is_replaced(mac):
    mac.command("on")
    until(lambda: mac.state() == "ready")
    (supervisor,) = [pid for pid, line in mac.processes().items() if "wilga-setup serve" in line]
    os.kill(supervisor, signal.SIGKILL)
    mac.answers("Po awarii.")
    until(lambda: mac.lines("spoken") == ["Po awarii."])
    servers = [line for line in mac.processes().values() if "--sd-activate" in line]
    assert len(servers) == 1


def test_speech_during_a_wilga_start_does_not_get_in_its_way(mac):
    mac.command("on")
    until(lambda: mac.state() == "ready")
    mac.command("shutdown")
    (mac.home / "hold").touch()
    launcher = [str(mac.home / ".local/bin/wilga"), "start"]
    env = mac.env(WILGA_URL=f"http://127.0.0.1:{free_port()}")
    process = subprocess.Popen(launcher, env=env, stdout=subprocess.DEVNULL)
    until(lambda: len(mac.starts()) == 2)
    mac.answers("Za wcześnie.")
    until(lambda: (mac.base / "play.sock").exists())
    (mac.home / "hold").unlink()
    until(lambda: mac.state() is None and (mac.base / "status.json").exists())  # not --service
    assert process.poll() is None
    assert mac.command("test").startswith("OK:")
    servers = [line for line in mac.processes().values() if "--sd-activate" in line]
    assert len(servers) == 1
    process.send_signal(signal.SIGINT)
    process.wait(timeout=10)


def test_a_slow_check_does_not_stop_wilga_start(mac):
    (mac.base / "server.lock").touch(mode=0o600)
    with open(mac.base / "server.lock") as check:
        fcntl.flock(check, fcntl.LOCK_SH)
        threading.Timer(1, fcntl.flock, (check, fcntl.LOCK_UN)).start()
        process = foreground(mac, WILGA_URL=f"http://127.0.0.1:{free_port()}")
    assert process.poll() is None, process.communicate()[0]
    process.send_signal(signal.SIGINT)
    process.wait(timeout=10)


def test_ctrl_c_does_not_write_through_a_link(mac):
    process = foreground(mac, WILGA_URL=f"http://127.0.0.1:{free_port()}")
    (mac.base / "off").symlink_to(mac.home / "outside")
    process.send_signal(signal.SIGINT)
    assert "off is not a file of yours" in process.communicate(timeout=10)[0]
    assert not (mac.home / "outside").exists() and not mac.processes()


def test_a_second_wilga_start_leaves_the_first_alone(mac):
    env = {"WILGA_URL": f"http://127.0.0.1:{free_port()}"}
    first = foreground(mac, **env)
    second = foreground(mac, **env)
    assert "Wilga already runs in another terminal." in second.communicate(timeout=10)[0]
    assert second.returncode != 0 and (mac.base / "server.lock").read_text().isdigit()
    assert mac.command("test").startswith("OK:") and first.poll() is None
    first.send_signal(signal.SIGINT)
    first.wait(timeout=10)


@pytest.mark.parametrize("how", ["background", "terminal", "crash"])
def test_uninstall_stops_wilga(mac, how):
    (mac.home / "child").touch()
    if how == "background":
        mac.command("on")
        until(lambda: mac.state() == "ready")
    else:
        process = foreground(mac, WILGA_URL=f"http://127.0.0.1:{free_port()}")
    before = mac.processes()
    if how == "crash":  # nothing is left to stop the receiver and the server
        process.kill()
        process.wait()
    else:
        plan = mac.wilga("uninstall").stdout
        assert "Stop the receiver (process " in plan
        assert "Stop Wilga's own server (process group " in plan
        assert mac.processes() == before  # only a plan
    assert len([line for line in mac.processes().values() if "--sd-activate" in line]) == 2
    result = mac.wilga("uninstall", "--apply")
    assert result.returncode == 0, result.stderr
    if how == "terminal":
        process.wait(timeout=5)
    until(lambda: not mac.processes())
    assert not mac.base.exists()
    mac.answers("Nie.")
    time.sleep(0.3)
    assert not mac.processes() and not mac.base.exists()


# A remote machine and its tunnel.


def test_nothing_starts_on_a_remote_machine(mac):
    (mac.base / "role").write_text("remote")
    out = mac.command("on")
    assert "this machine plays no sound" in out and "wilga ssh <host>" in out
    mac.answers("Nie.")
    test = mac.command("test")
    assert "no voice connection reaches this machine" in test and "wilga ssh <host>" in test
    assert "computer with the speakers" in mac.command("shutdown")
    time.sleep(0.5)
    assert not mac.processes()


def test_a_tunnel_keeps_the_receiver_and_a_remote_sentence_wakes_the_server(mac):
    mac.idle_after(1)
    mac.command("on")
    until(lambda: mac.state() == "ready")
    # What `wilga ssh` leaves: a file with the process id that ssh keeps.
    forward = f"/home/ada/.wilga/sock/live-0000000a.sock:{mac.base / 'play.sock'}"
    tunnel = subprocess.Popen(["sh", "-c", "sleep 60; :", "ssh", "-R", forward])
    (mac.base / f"tunnel-{tunnel.pid}").touch()
    try:
        until(lambda: mac.state() == "asleep")
        time.sleep(1.5)  # idle again: the receiver stays, the server does not
        assert not [line for line in mac.processes().values() if "tools/uvx" in line]
        assert "asleep" in mac.command("status")
        assert "Wilga runs in the background" in mac.command("on")  # wakes the server as well
        until(lambda: mac.state() == "asleep")
        remote = mac.home / "r/.wilga"
        (remote / "sock").mkdir(parents=True, mode=0o700)
        remote.chmod(0o700)
        (remote / "role").write_text("remote")
        (remote / "on").mkdir(mode=0o700)
        (remote / "on" / SESSION).write_text("normal")
        # The forward itself: the socket on the VPS leads to the one on the Mac.
        os.link(mac.base / "play.sock", remote / "sock/live-0000000a.sock")
        mac.answers("Zdalne zdanie.", WILGA_HOME=str(remote))
        until(lambda: mac.lines("spoken") == ["Zdalne zdanie."])
        assert len(mac.starts()) == 3
        until(lambda: mac.state() == "ready")  # and one that arrives while the server stops
        mac.answers("Wolne łącze.", WILGA_HOME=str(remote), **slow_link(mac))
        until(lambda: len(mac.lines("spoken")) == 2)
        until(lambda: mac.state() == "asleep")
        assert mac.lines("spoken") == ["Zdalne zdanie.", "Wolne łącze."]
    finally:
        tunnel.kill()
        tunnel.wait()
    until(lambda: not mac.processes())  # the tunnel is gone: everything ends
    assert not list(mac.base.glob("tunnel-*"))


def test_wilga_ssh_says_when_wilga_does_not_run(mac):
    result = mac.wilga("ssh", "vps")
    assert result.returncode != 0 and "Wilga is not running here." in result.stderr


def test_wilga_ssh_opens_no_tunnel_to_a_crashed_receiver(mac):
    mac.command("on")
    until(lambda: mac.state() == "ready")
    assert "Remote HOME" in mac.wilga("ssh", "vps").stdout  # it runs: the next step
    os.kill(int((mac.base / "receiver.lock").read_text()), signal.SIGKILL)
    until(lambda: not mac.processes())
    assert (mac.base / "play.sock").exists()  # stale
    result = mac.wilga("ssh", "vps")
    assert result.returncode != 0 and "Wilga is not running here." in result.stderr
    assert result.stdout == "" and not list(mac.base.glob("tunnel-*"))


def test_the_docs_name_the_idle_time():
    text = (PLUGIN / "scripts/wilga-say").read_text()
    (minutes,) = re.findall(r"^IDLE = (\d+) \* 60", text, flags=re.M)
    docs = (PLUGIN.parent / "docs/live-voice.md").read_text()
    assert f"{minutes} minutes without speech" in " ".join(docs.split())

"""Tests for the receiver (`wilga-say --listen`) and the sockets that reach it.

The queue runs in-process with fakes; the socket protocol runs the real script against a fake
server and a fake player, and a thread plays sshd's part for a remote forward. No audio device,
no Wilga, no TCP listener.
"""

# ruff: noqa: F811 (the `server` fixture)
import contextlib
import fcntl
import json
import os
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
from test_wilga_say import WAV, FakeServer, say, server  # noqa: F401

SCRIPT = Path(__file__).parent.parent / "plugin" / "scripts" / "wilga-say"


@pytest.fixture
def home(monkeypatch):
    """A short private ~/.wilga (socket paths must stay under ~100 bytes)."""
    folder = Path(tempfile.mkdtemp(prefix="wr", dir="/tmp"))
    wilga = folder / "w"
    wilga.mkdir(mode=0o700)
    monkeypatch.setattr(say, "HOME", wilga)
    monkeypatch.setattr(say, "STATE", folder / "state")
    for name in ("CLAUDE_CODE_SESSION_ID", "SSH_CONNECTION", "SSH_TTY", "WILGA_MUTE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("WILGA_VOICE", raising=False)
    yield wilga
    shutil.rmtree(folder, ignore_errors=True)


def item(kind="say", text="Mam przyczynę.", source="a", project="shop"):
    return {
        "v": 1,
        "kind": kind,
        "text": text,
        "voice": "marta",
        "project": project,
        "source": source,
    }


# The queue, in-process.


def test_every_time_the_voice_is_on_has_a_source_of_its_own(home):
    """So an "off" that comes late cannot reach what was said after the next /wilga:on."""
    seen = set()
    for _ in range(50):  # faster than the clock of the file system
        say.turn("normal", "mine")
        source = say.source_of("mine")
        for level in ("quiet", "normal", "normal"):
            say.turn(level, "mine")
            assert (say.level("mine"), say.source_of("mine")) == (level, source)
        seen.add(source)
        say.turn(None, "mine")
    assert len(seen) == 50 and say.source_of("mine") not in seen


def test_one_update_per_source_waits_and_the_newest_wins(home):
    receiver = say.Receiver("http://127.0.0.1:1")
    assert receiver.admit(item(text="Pierwsze.")) == "queued"
    assert receiver.admit(item(text="Drugie.")) == "queued"  # replaces the one still waiting
    assert [i["text"] for i in receiver.pending] == ["Drugie."]
    receiver.next()  # it plays now
    assert receiver.admit(item(text="Trzecie.")) == "busy"  # this source spoke a moment ago
    assert receiver.admit(item(text="Inne źródło.", source="b")) == "queued"


def test_urgent_kinds_go_first(home):
    receiver = say.Receiver("http://127.0.0.1:1")
    receiver.admit(item("say", "Odkrycie."))
    receiver.admit(item("stop", "Gotowe."))
    receiver.admit(item("permission", "Potrzebuję zgody."))
    assert [receiver.next()["kind"] for _ in range(3)] == ["permission", "stop", "say"]


def test_the_same_text_is_not_said_twice(home):
    receiver = say.Receiver("http://127.0.0.1:1")
    assert receiver.admit(item("say", "Mam  przyczynę.")) == "queued"
    assert receiver.admit(item("stop", "mam przyczynę.", source="b")) == "duplicate"


def test_bursts_and_a_full_queue_are_refused(home):
    receiver = say.Receiver("http://127.0.0.1:1")
    for n in range(4):
        assert receiver.admit(item("say", f"Zdanie {n}.", source=f"s{n}")) == "queued"
    assert receiver.admit(item("say", "Piąte.", source="s5")) == "busy"  # four wait already
    assert receiver.admit(item("permission", "Zgoda.", source="s6")) == "queued"  # drops a say
    assert receiver.admit(item("stop", "Szóste.", source="s7")) == "queued"
    assert receiver.admit(item("stop", "Siódme.", source="s8")) == "busy"  # six in ten seconds
    assert len(receiver.pending) == 4


def test_muted_refuses_and_drops(home):
    receiver = say.Receiver("http://127.0.0.1:1")
    receiver.admit(item())
    say.STATE.mkdir(parents=True)
    (say.STATE / "muted").touch()
    assert receiver.admit(item(text="Inne.", source="b")) == "muted"
    assert receiver.speak(receiver.next()) == ("muted", "muted")


def test_a_stale_clip_is_dropped_before_synthesis(home, monkeypatch):
    receiver = say.Receiver("http://127.0.0.1:1")
    receiver.admit(item())
    queued = receiver.next()
    queued["at"] -= say.TTL["say"] + 1
    monkeypatch.setattr(say, "fetch", lambda *_: pytest.fail("synthesized a stale clip"))
    assert receiver.speak(queued) == ("failed", "stale")


def test_a_long_clip_is_not_played(home, monkeypatch):
    receiver = say.Receiver("http://127.0.0.1:1")
    receiver.admit(item())
    long_audio = WAV[:44] + bytes(48000 * (say.MAX_CLIP + 1))
    monkeypatch.setattr(say, "fetch", lambda *_: long_audio)
    monkeypatch.setattr(say, "play", lambda *_, **__: pytest.fail("played a long clip"))
    assert receiver.speak(receiver.next()) == ("failed", "long")


def test_another_project_is_named_before_it_speaks(home, monkeypatch):
    spoken = []
    monkeypatch.setattr(say, "fetch", lambda text, voice: spoken.append(text) or WAV)
    monkeypatch.setattr(say, "play", lambda *_, **__: 0)
    receiver = say.Receiver("http://127.0.0.1:1")
    for n, name in enumerate(("shop-api", "shop-api", "blog_app")):
        receiver.admit(item("stop", f"Zdanie {n}.", source=f"s{n}", project=name))
        assert receiver.speak(receiver.next()) == ("played", "")
    assert spoken == ["Zdanie 0.", "Zdanie 1.", "blog app: Zdanie 2."]


def test_expired_updates_are_forgotten_and_active_sources_still_wait(home):
    receiver = say.Receiver("http://127.0.0.1:1")
    for source in ("old", "active"):
        assert receiver.admit(item(text=f"Od {source}.", source=source)) == "queued"
        receiver.next()
    receiver.last_say["old"] -= say.SAY_GAP + 1  # spoke long ago
    assert receiver.admit(item(text="Znowu aktywne.", source="active")) == "busy"
    assert set(receiver.last_say) == {"active"}  # the expired entry is gone
    assert receiver.admit(item(text="Znowu stare.", source="old")) == "queued"


def test_a_test_gets_past_the_burst_limit(home):
    receiver = say.Receiver("http://127.0.0.1:1")
    for n in range(say.BURST[0]):
        assert receiver.admit(item("stop", f"Zdanie {n}.", source=f"s{n}")) == "queued"
        receiver.next()  # played at once: the queue stays short
    assert receiver.admit(item("stop", "Za dużo.", source="x")) == "busy"
    assert receiver.admit(item("test", "Wilga działa.", source="t")) == "queued"


def test_stop_in_a_signal_handler_touches_no_list(home, monkeypatch):
    monkeypatch.setattr(say, "fetch", lambda *_: WAV)
    monkeypatch.setattr(say, "play", lambda *_, **__: 0)
    receiver = say.Receiver("http://127.0.0.1:1")
    receiver.admit(item(text="Przed.", source="a"))
    receiver.admit(item("stop", "Też przed.", source="b"))
    receiver.flush()
    assert len(receiver.pending) == 2  # unchanged by the handler
    assert receiver.speak(receiver.next()) == ("failed", "stopped")
    assert receiver.speak(receiver.next()) == ("failed", "stopped")
    receiver.admit(item(text="Po.", source="c"))
    assert receiver.speak(receiver.next()) == ("played", "")  # a later clip plays as usual


@pytest.mark.parametrize("during", ["start", "synthesis"])
def test_a_source_that_goes_off_loses_its_clips_and_no_other(home, monkeypatch, during):
    receiver = say.Receiver("http://127.0.0.1:1", service=True)
    test = item("test", "Wilga działa.") | {"done": threading.Event()}
    for one in (item(text="Odkrycie."), item("stop", "Czeka."), test, item(source="b")):
        assert receiver.admit(one) == "queued"
    off = lambda *_: receiver.drop("a")  # noqa: E731
    starting = during == "start"
    monkeypatch.setattr(receiver.engine, "ready", lambda *_: starting and off() or True)
    monkeypatch.setattr(say, "fetch", lambda *_: pytest.fail("synthesized") if starting else off())
    monkeypatch.setattr(say, "is_wav", lambda *_: True)
    assert receiver.speak(receiver.next()) == ("failed", "stopped")
    assert test["result"] == ("failed", "stopped") and test["done"].is_set()  # nobody waits on
    assert [i["source"] for i in receiver.pending] == ["b"]
    assert receiver.admit(item(text="Odkrycie.")) == "queued"  # on again: at once, same words


def test_one_bad_clip_never_stops_the_worker(home, monkeypatch):
    receiver = say.Receiver("http://127.0.0.1:1")
    outcomes = iter([RuntimeError("boom"), ("played", "")])

    def speak(_item):
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(receiver, "speak", speak)
    monkeypatch.setattr(receiver, "report", lambda: None)
    first, second = item("test", "Raz."), item("test", "Dwa.", source="b")
    for one in (first, second):
        one["done"] = threading.Event()
        receiver.admit(one)
    threading.Thread(target=receiver.work, daemon=True).start()
    assert first["done"].wait(2) and first["result"] == ("failed", "error")
    assert second["done"].wait(2) and second["result"] == ("played", "")


@pytest.mark.parametrize(
    ("audio", "plays"), [(b"", False), (b"RIFF", False), (b"x" * 60, False), (WAV, True)]
)
def test_only_wav_audio_reaches_the_player(home, monkeypatch, audio, plays):
    monkeypatch.setattr(say, "fetch", lambda *_: audio)
    monkeypatch.setattr(say, "play", lambda *_, **__: 0)
    receiver = say.Receiver("http://127.0.0.1:1")
    receiver.admit(item())
    assert receiver.speak(receiver.next()) == (("played", "") if plays else ("failed", "audio"))


@pytest.mark.parametrize(
    ("code", "reason", "words"),
    [
        (401, "auth", "WILGA_API_KEY"),
        (403, "host", "127.0.0.1"),
        (503, "loading", "loading"),
        (404, "voice", "LANGUAGES"),
        (500, "server", "not running"),
    ],
)
def test_server_refusals_keep_their_reason(home, monkeypatch, code, reason, words):
    def refuse(*_):
        raise say.urllib.error.HTTPError("http://127.0.0.1:1", code, "no", {}, None)

    monkeypatch.setattr(say, "fetch", refuse)
    receiver = say.Receiver("http://127.0.0.1:1")
    receiver.admit(item("test", "Wilga działa."))
    status, why = receiver.speak(receiver.next())
    assert (status, why) == ("unavailable", reason)
    assert words in say.relayed({"status": status, "reason": why}, "the receiver")


def test_a_missing_language_is_said_once_and_shown_in_the_status(home, monkeypatch, capsys):
    """A server with LANGUAGES=pl has no emma: the clip is lost, the reason is not."""

    def fetch(text, voice):
        if voice in say.ENGLISH:
            raise say.urllib.error.HTTPError("http://127.0.0.1:1", 404, "no", {}, None)
        return WAV

    monkeypatch.setattr(say, "fetch", fetch)
    monkeypatch.setattr(say, "play", lambda *_, **__: 0)
    receiver = say.Receiver("http://127.0.0.1:1")
    for text, voice in (("Secret one.", "emma"), ("Secret two.", "james"), ("Trzy.", "marta")):
        receiver.admit(item("stop", text) | {"voice": voice})
        receiver.speak(receiver.next())
    out = capsys.readouterr().out
    assert out.count("has no English voice (404). Start it with LANGUAGES=pl,en") == 1
    assert "Secret" not in out
    receiver.report()
    monkeypatch.setattr(say, "receiver_pid", os.getpid)
    assert "The server has no English voice (404)." in say.status()
    assert "Polish voice (404)" not in say.status()


@pytest.mark.parametrize(
    ("setting", "voices"),
    [
        (None, ["marta", "emma"]),
        ("tomasz", ["tomasz", "emma"]),  # a Polish voice never reads the English text
        ("james", ["marta", "james"]),
        ("tomasz,james", ["tomasz", "james"]),
    ],
)
def test_the_receivers_own_voice_keeps_the_language(home, monkeypatch, setting, voices):
    if setting:
        monkeypatch.setenv("WILGA_VOICE", setting)
    used = []
    monkeypatch.setattr(say, "fetch", lambda text, voice: used.append(voice) or WAV)
    monkeypatch.setattr(say, "play", lambda *_, **__: 0)
    receiver = say.Receiver("http://127.0.0.1:1")
    for text, voice in (("Raz.", "marta"), ("Two.", "emma")):
        receiver.admit(item("stop", text) | {"voice": voice})
        assert receiver.speak(receiver.next()) == ("played", "")
    assert used == voices


@pytest.mark.parametrize(
    "frame",
    [
        b"not json",
        b"\xff\xfe",
        json.dumps(item() | {"extra": 1}).encode(),
        json.dumps(item(text="x" * 161)).encode(),
        json.dumps(item(text="a\x1bb")).encode(),
        json.dumps(item(kind="run")).encode(),
        json.dumps(item() | {"voice": "../bin"}).encode(),
        json.dumps(item(project="a/b")).encode(),
        json.dumps(item() | {"v": 2}).encode(),
        json.dumps(item(text="   ")).encode(),
    ],
)
def test_parse_refuses_anything_but_a_frame(frame):
    assert say.parse(frame) is None


def test_parse_takes_a_frame():
    assert say.parse(json.dumps(item(), ensure_ascii=False).encode()) == item()


def test_an_older_status_never_replaces_a_newer_one(home, monkeypatch):
    """A sender's thread and the worker report at the same time."""
    receiver = say.Receiver("http://127.0.0.1:1", service=True)
    writing, go_on, replace = threading.Event(), threading.Event(), os.replace

    def slow(*paths):
        if threading.current_thread() is older:
            writing.set()
            go_on.wait(2)
        replace(*paths)

    monkeypatch.setattr(os, "replace", slow)
    older = threading.Thread(target=receiver.report)
    older.start()  # it has read "asleep" and is about to write it
    assert writing.wait(2)
    newer = threading.Thread(target=receiver.engine.set, args=("ready",))
    newer.start()
    newer.join(0.3)
    go_on.set()
    older.join(2)
    newer.join(2)
    assert json.loads((home / "status.json").read_text())["state"] == "ready"


# The lock names the receiver. A check of it must not look like a receiver, nor stop one.


@pytest.fixture
def stranger(home):
    """Another program whose process id a crashed receiver left in the lock file."""
    process = subprocess.Popen(["sleep", "60"])
    (home / "receiver.lock").write_text(str(process.pid))
    yield process
    process.kill()
    process.wait()


def test_two_checks_at_once_find_no_receiver(home, stranger):
    with open(home / "receiver.lock") as other:
        fcntl.flock(other, fcntl.LOCK_SH)  # what a check holds
        assert say.receiver_pid() is None


def test_no_signal_goes_to_a_stranger(home, stranger):
    """Also when a new receiver has the lock but has not written its own number yet."""
    with open(home / "receiver.lock") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        assert say.signal_receiver() is False
        time.sleep(0.2)
        assert stranger.poll() is None


# The client side: which socket, and when it may play itself.


def serve_unix(path, frames=None, answer=lambda: {"status": "queued"}):
    """A stand-in receiver at `path` that records frames; returns the listening socket."""
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(8)

    def run():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            with conn, contextlib.suppress(OSError):  # as the real one: a sender may give up
                conn.sendall(b" ")
                if not (data := conn.recv(4096)):
                    continue
                if frames is not None:
                    frames.append(json.loads(data))
                conn.sendall(json.dumps(answer()).encode() + b"\n")

    threading.Thread(target=run, daemon=True).start()
    return server


def test_the_local_receiver_is_the_only_endpoint_without_a_role(home):
    assert say.endpoints() == []
    frames = []
    server = serve_unix(home / "play.sock", frames=frames)
    try:
        assert say.endpoints() == [home / "play.sock"]
        assert say.send(item())["status"] == "queued"
        assert frames == [item()]
    finally:
        server.close()


def test_a_remote_machine_uses_its_newest_forward_and_clears_dead_ones(home):
    (home / "role").write_text("remote\n")
    folder = home / "sock"
    folder.mkdir(mode=0o700)
    frames = []
    alive = serve_unix(folder / "live-0000000a.sock", frames=frames)
    dead = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    dead.bind(str(folder / "live-0000000b.sock"))  # left behind by a dropped connection
    dead.close()
    os.utime(folder / "live-0000000b.sock", (time.time() + 5, time.time() + 5))
    (folder / "other.sock").touch()
    try:
        assert say.endpoints()[0].name == "live-0000000b.sock"
        assert say.send(item())["status"] == "queued"
        assert frames == [item()]
        assert not (folder / "live-0000000b.sock").exists()
        assert (folder / "other.sock").exists()  # not ours to touch
    finally:
        alive.close()


def test_of_two_forwards_the_newest_speaks_and_only_one_gets_the_text(home, monkeypatch):
    monkeypatch.setattr(say, "SEND_TIMEOUT", 1)
    (home / "role").write_text("remote\n")
    folder = home / "sock"
    folder.mkdir(mode=0o700)
    got = {"a": [], "b": []}

    def answer(name, listener, greeting_after, reply):
        with contextlib.suppress(OSError):
            while True:
                conn, _ = listener.accept()
                with conn:
                    time.sleep(greeting_after)
                    conn.sendall(b" ")
                    got[name].append(conn.recv(4096))
                    conn.sendall(reply)

    def forward(name, *how):
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(folder / f"live-0000000{name}.sock"))
        listener.listen(4)
        threading.Thread(target=answer, args=(name, listener, *how), daemon=True).start()
        return listener

    queued = b'{"status": "queued"}\n'
    with forward("a", 0, queued), forward("b", 0.2, b""):  # the newest is slower, and then fails
        os.utime(folder / "live-0000000b.sock", (time.time() + 5, time.time() + 5))
        assert say.send(item())["status"] == "failed"
        time.sleep(0.1)
    assert len(got["b"]) == 1 and got["b"][0] and not any(got["a"])  # not said twice


def test_a_folder_others_can_enter_is_not_used(home):
    (home / "role").write_text("remote")
    folder = home / "sock"
    folder.mkdir(mode=0o755)
    server = serve_unix(folder / "live-0000000a.sock")
    try:
        assert say.endpoints() == []
        assert say.send(item())["status"] == "unavailable"
    finally:
        server.close()


def test_a_symlinked_folder_is_not_used(home):
    (home / "role").write_text("remote")
    real = home / "real"
    real.mkdir(mode=0o700)
    (home / "sock").symlink_to(real)
    server = serve_unix(real / "live-0000000a.sock")
    try:
        assert say.endpoints() == []
    finally:
        server.close()


def test_a_remote_or_unknown_role_never_plays_here(home, monkeypatch):
    assert say.direct_allowed()
    monkeypatch.setenv("SSH_CONNECTION", "10.0.0.1 5000 10.0.0.2 22")
    assert not say.direct_allowed()  # reached over SSH and no role: these are not your speakers
    monkeypatch.delenv("SSH_CONNECTION")
    (home / "role").write_text("remote")
    assert not say.direct_allowed()
    (home / "role").write_text("speakers")
    assert say.role() == "invalid" and not say.direct_allowed() and say.endpoints() == []
    (home / "role").write_text("local")
    assert say.role() == "local"
    (home / "role").unlink()
    (home / "role").symlink_to(home.parent / "elsewhere")
    (home.parent / "elsewhere").write_text("local")
    assert say.role() == "invalid"  # a link is not the setup's file
    (home / "role").unlink()
    (home / "role").write_text("local")
    home.chmod(0o755)
    assert say.role() == "invalid"  # an open ~/.wilga
    home.chmod(0o700)
    assert say.direct_allowed()


def test_no_receiver_answers_at_once(home):
    started = time.monotonic()
    assert say.send(item())["status"] == "unavailable"
    assert time.monotonic() - started < 0.5


def test_text_that_comes_after_the_deadline_is_not_played(receiver, home):
    """The connection stalled between the receiver's first word and the text."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.connect(str(home / "play.sock"))
        assert sock.recv(1) == b" "
        time.sleep(say.READ_DEADLINE + 0.3)
        with contextlib.suppress(BrokenPipeError):
            sock.sendall(json.dumps(item()).encode() + b"\n")
    assert say.send(item(text="Świeże.", source="b"))["status"] == "queued"
    assert lines(receiver[1], 1) == ["played"]
    assert [body["input"] for *_, body in FakeServer.requests] == ["Świeże."]


def test_a_silent_receiver_costs_at_most_the_send_timeout(home, monkeypatch):
    monkeypatch.setattr(say, "SEND_TIMEOUT", 0.3)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(home / "play.sock"))
    server.listen(1)  # accepts, never answers: a stalled tunnel
    try:
        started = time.monotonic()
        assert say.send(item())["status"] == "failed"
        assert time.monotonic() - started < 1
        assert server.accept()[0].recv(100) == b""  # no text stayed there to be played later
    finally:
        server.close()


def test_hints_name_commands_that_exist(home):
    """`wilga-say` is not on PATH: hints name the `wilga` launcher (local), the copy setup
    installs (remote), or a slash command."""
    (home / "role").write_text("remote")  # the speakers are on the computer with `wilga`
    assert "`wilga stop`" in say.stop_playback() and "/wilga:stop" in say.stop_playback()
    say.STATE.mkdir(parents=True)
    (say.STATE / "muted").touch()
    assert "python3 ~/.wilga/bin/wilga-say --mute" in say.check()  # a VPS has no launcher
    (home / "role").write_text("local")
    assert "wilga mute" in say.check()
    assert "`wilga mute`" in say.relayed({"status": "muted"}, "the receiver")


@pytest.fixture
def darwin(monkeypatch):
    """A simulated macOS on this machine: no SO_PEERCRED, a fake libc. Not a real Mac."""
    import ctypes.util  # imported as on Linux, before the platform is faked

    monkeypatch.setattr(ctypes.util, "find_library", lambda name: "/usr/lib/libc.dylib")
    monkeypatch.delattr(socket, "SO_PEERCRED", raising=False)
    monkeypatch.setattr(say.sys, "platform", "darwin")
    say.darwin_getpeereid.cache_clear()
    yield
    say.darwin_getpeereid.cache_clear()


def test_macos_loads_libc_once_for_every_connection(darwin, monkeypatch):
    import ctypes

    loads = []

    def getpeereid(fd, uid, gid):
        uid._obj.value = 4242
        return 0

    def cdll(name, use_errno=False):
        loads.append(name)
        return type("Libc", (), {"getpeereid": staticmethod(getpeereid)})()

    monkeypatch.setattr(ctypes, "CDLL", cdll)
    left, right = socket.socketpair(socket.AF_UNIX)
    with left, right:
        assert [say.peer_uid(left) for _ in range(3)] == [4242, 4242, 4242]
    assert len(loads) == 1


@pytest.mark.parametrize("failure", ["load", "missing", "call"])
def test_macos_refuses_when_libc_fails(darwin, monkeypatch, failure):
    import ctypes

    def cdll(name, use_errno=False):
        if failure == "load":
            raise OSError("no libc")
        if failure == "missing":
            return object()  # no getpeereid
        return type("Libc", (), {"getpeereid": staticmethod(lambda *_: -1)})()

    monkeypatch.setattr(ctypes, "CDLL", cdll)
    left, right = socket.socketpair(socket.AF_UNIX)
    with left, right:
        assert say.peer_uid(left) is None  # unknown: the receiver refuses the connection


def test_grants_and_tickets_are_private_from_the_start(home):
    old = os.umask(0o002)  # a desktop Linux default
    try:
        stale = home / "grant" / f".toolu_01X.{os.getpid()}"
        stale.parent.mkdir(mode=0o700)
        stale.write_text("old")
        os.chmod(stale, 0o666)  # a leftover of a crashed run
        say.leave("grant", "toolu_01X", "session")
        say.leave("test", "session", "1")
    finally:
        os.umask(old)
    for path in (home / "grant" / "toolu_01X", home / "test" / "session"):
        assert oct(os.stat(path).st_mode & 0o777) == "0o600"
    assert not stale.exists()
    assert say.take("grant", "toolu_01X", say.GRANT_TTL) == "session"


def test_peer_uid_is_this_user():
    left, right = socket.socketpair(socket.AF_UNIX)
    with left, right:
        assert say.peer_uid(left) == os.getuid()


def test_printed_urls_keep_no_credentials():
    assert say.shown("http://user:secret@127.0.0.1:8000/x?k=v") == "http://127.0.0.1:8000"
    assert say.shown("http://[::1]:8000") == "http://[::1]:8000"


# The real receiver, end to end.


@pytest.fixture
def receiver(home, server):
    """The real `--listen` with a fake player that logs what it played; (process, log)."""
    folder = home.parent
    bin_dir, log = folder / "bin", folder / "played.log"
    bin_dir.mkdir()
    fake = bin_dir / "afplay"
    fake.write_text(
        f"#!{sys.executable}\n"
        "import os, sys, time\n"
        f"open({str(folder / 'started.log')!r}, 'a').write(f'{{os.getpid()}}\\n')\n"
        "time.sleep(0.4)\n"
        f"while os.path.exists({str(folder / 'hold')!r}): time.sleep(0.05)\n"
        f"open({str(log)!r}, 'a').write('played\\n')\n"
    )
    fake.chmod(0o755)
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "HOME": str(folder),
        "WILGA_HOME": str(home),
        "XDG_STATE_HOME": str(folder / "state"),
        "WILGA_URL": server,
        "WILGA_API_KEY": "server-key",
    }
    process = subprocess.Popen(
        [sys.executable, str(SCRIPT), "--listen"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    first = process.stdout.readline()
    assert first.startswith(f"Wilga: listening on {home / 'play.sock'}, server ")
    assert "server-key" not in first
    yield process, log, env
    process.send_signal(signal.SIGINT)
    process.wait(timeout=5)


def lines(path, count, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if path.exists() and len(path.read_text().splitlines()) >= count:
            return path.read_text().splitlines()
        time.sleep(0.05)
    return path.read_text().splitlines() if path.exists() else []


def test_the_receiver_listens_on_a_private_socket_only(receiver, home):
    process, *_ = receiver
    assert oct(os.stat(home / "play.sock").st_mode & 0o777) == "0o600"
    assert oct(os.stat(home).st_mode & 0o777) == "0o700"
    for name in ("receiver.lock", "status.json"):
        assert oct(os.stat(home / name).st_mode & 0o777) == "0o600"
    if sys.platform.startswith("linux"):  # no TCP or UDP socket of its own
        inodes = {
            os.readlink(f"/proc/{process.pid}/fd/{fd}")
            for fd in os.listdir(f"/proc/{process.pid}/fd")
        }
        for table in ("tcp", "tcp6", "udp", "udp6"):
            rows = Path(f"/proc/net/{table}").read_text().splitlines()[1:]
            assert not {f"socket:[{row.split()[9]}]" for row in rows} & inodes


def test_text_goes_in_and_the_receiver_holds_the_key(receiver, home):
    _, log, _ = receiver
    assert say.send(item(text="Mam przyczynę."))["status"] == "queued"
    assert lines(log, 1) == ["played"]
    _, auth, body = FakeServer.requests[0]
    assert auth == "Bearer server-key"
    assert (body["input"], body["voice"]) == ("Mam przyczynę.", "marta")


def test_test_frames_wait_until_played(receiver):
    answer = say.send(item("test", "Wilga działa."), wait=10)
    assert answer == {"status": "played"}


def test_a_down_server_is_reported_to_the_test(home, server, receiver, monkeypatch):
    process, _, env = receiver
    process.send_signal(signal.SIGINT)
    process.wait(timeout=5)
    down = subprocess.Popen(
        [sys.executable, str(SCRIPT), "--listen"],
        env=env | {"WILGA_URL": "http://127.0.0.1:9"},
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert "DOWN" in down.stdout.readline()
        assert say.send(item("test", "Wilga działa."), wait=10) == {
            "status": "unavailable",
            "reason": "server",
        }
    finally:
        down.send_signal(signal.SIGINT)
        down.wait(timeout=5)


def test_a_broken_answer_does_not_stop_the_receiver(receiver):
    FakeServer.answer = b"RIFF"  # shorter than a WAV header
    assert say.send(item("test", "Wilga działa."), wait=10) == {
        "status": "failed",
        "reason": "audio",
    }
    FakeServer.answer = WAV
    assert say.send(item("test", "Wilga działa.", source="b"), wait=10) == {"status": "played"}


def test_a_refused_key_is_named_in_the_test(receiver):
    FakeServer.status, FakeServer.detail = 401, "Invalid API key"
    answer = say.send(item("test", "Wilga działa."), wait=10)
    assert answer == {"status": "unavailable", "reason": "auth"}
    assert "server-key" not in json.dumps(answer)


def test_sigterm_stops_the_player_with_the_receiver(receiver, home):
    process, log, _ = receiver
    say.send(item(text="Pierwsze."))
    assert lines(home.parent / "started.log", 1)
    process.send_signal(signal.SIGTERM)
    process.wait(timeout=5)
    time.sleep(0.8)  # the fake player would write its log after 0.4 s
    assert not log.exists()
    assert not (home / "play.sock").exists()


def test_a_slow_client_does_not_block_others(receiver, home):
    _, log, _ = receiver
    slow = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    slow.connect(str(home / "play.sock"))
    slow.sendall(b'{"v": 1')  # and nothing more
    try:
        started = time.monotonic()
        assert say.send(item(text="Szybki.", source="b"))["status"] == "queued"
        assert time.monotonic() - started < 1
        slow.settimeout(5)
        assert json.loads(say.read_line(slow, 100, time.monotonic() + 5)) == {
            "status": "invalid"
        }  # after the read deadline
    finally:
        slow.close()


def test_an_oversized_frame_is_invalid(receiver, home):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.connect(str(home / "play.sock"))
        sock.sendall(b"x" * (say.MAX_FRAME + 10) + b"\n")
        sock.settimeout(5)
        assert json.loads(say.read_line(sock, 100, time.monotonic() + 5)) == {"status": "invalid"}


@pytest.mark.parametrize("flag", ["--stop", "--mute"])
def test_stop_and_mute_cut_the_clip_and_drop_the_queue(receiver, home, flag):
    _, log, env = receiver
    (home.parent / "hold").touch()  # the clip plays until this goes away
    say.send(item(text="Pierwsze.", source="a"))
    say.send(item(text="Drugie.", source="b"))
    player = int(lines(home.parent / "started.log", 1, seconds=10)[0])
    command = [sys.executable, str(SCRIPT), flag]
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    assert flag == "--mute" or result.stdout.startswith("Stopped")
    with contextlib.suppress(ProcessLookupError):  # the receiver killed and reaped it
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            os.kill(player, 0)
            time.sleep(0.05)
        pytest.fail("the clip was not cut")
    time.sleep(1)  # time for the second clip to start, had it stayed in the queue
    assert len(lines(home.parent / "started.log", 1)) == 1 and not log.exists()
    assert flag == "--stop" or say.send(item(text="Inne.", source="c"))["status"] == "muted"


def test_off_cuts_the_clip_of_its_conversation(receiver, home):
    _, log, env = receiver
    (home.parent / "hold").touch()  # the clip plays until this goes away
    say.send(item(text="Pierwsze.", source=say.source_of("mine")))
    say.send(item(text="Drugie.", source="b"))
    assert lines(home.parent / "started.log", 1)
    command = [sys.executable, str(SCRIPT), "--off"]
    subprocess.run(command, env=env | {"CLAUDE_CODE_SESSION_ID": "mine"}, check=True)
    assert len(lines(home.parent / "started.log", 2)) == 2  # the next one plays instead
    (home.parent / "hold").unlink()
    time.sleep(1)
    assert lines(log, 1) == ["played"]


def test_off_is_answered_as_done(receiver):
    assert say.send(item("off", "off")) == {"status": "dropped"}


def test_a_slow_check_does_not_stop_a_receiver_from_starting(home, receiver):
    process, _, env = receiver
    process.send_signal(signal.SIGINT)
    process.wait(timeout=5)
    with open(home / "receiver.lock") as check:
        fcntl.flock(check, fcntl.LOCK_SH)
        threading.Timer(1, fcntl.flock, (check, fcntl.LOCK_UN)).start()
        again = subprocess.Popen(
            [sys.executable, str(SCRIPT), "--listen"], env=env, stdout=subprocess.PIPE, text=True
        )
        try:
            assert again.stdout.readline().startswith("Wilga: listening on")
        finally:
            again.send_signal(signal.SIGINT)
            again.wait(timeout=5)


@pytest.mark.parametrize("sent", ["before", "after"])
def test_a_sender_gets_an_answer_from_a_receiver_that_ends(receiver, home, sent):
    """Without one it would not know that the sentence was not taken, and would lose it."""
    process, log, _ = receiver
    data = json.dumps(item()).encode() + b"\n"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.connect(str(home / "play.sock"))
        if sent == "before":
            sock.sendall(data[:20])
        time.sleep(0.3)  # accepted: its thread waits for the rest
        process.send_signal(signal.SIGTERM)
        time.sleep(0.7)
        sock.sendall(data[20:] if sent == "before" else data)
        sock.settimeout(5)
        assert json.loads(say.read_line(sock, 100, time.monotonic() + 5)) == {
            "status": "unavailable"
        }
    process.wait(timeout=5)
    assert not log.exists() and not (home / "status.json").exists()


def test_a_second_receiver_exits(receiver):
    _, _, env = receiver
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--listen"], env=env, capture_output=True, timeout=5
    )
    assert result.returncode == 2


def test_status_shows_counts_and_no_text(receiver):
    _, log, env = receiver
    say.send(item(text="Tajne zdanie."))
    lines(log, 1)
    # The player has logged the clip; the receiver counts it once the player ends.
    status, deadline = Path(env["WILGA_HOME"]) / "status.json", time.monotonic() + 5
    while "played" not in status.read_text() and time.monotonic() < deadline:
        time.sleep(0.05)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--status"], env=env, capture_output=True, text=True
    )
    assert "Receiver: running" in result.stdout and "played 1" in result.stdout
    assert "Tajne" not in result.stdout + (Path(env["WILGA_HOME"]) / "status.json").read_text()


@pytest.mark.parametrize(
    ("line", "voice"),
    [("Zdalnie działa.", say.voice("/srv/shop")), ("The remote side works.", "emma")],
)
def test_a_remote_session_reaches_the_receiver_through_a_forward(receiver, home, line, voice):
    """A thread does what sshd does for `ssh -R remote.sock:play.sock`."""
    _, log, _ = receiver
    remote = home.parent / "r"
    (remote / "sock").mkdir(parents=True, mode=0o700)
    remote.chmod(0o700)
    (remote / "role").write_text("remote")
    forward = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    forward.bind(str(remote / "sock" / "live-1234abcd.sock"))
    forward.listen(4)

    def relay():
        conn, _ = forward.accept()
        with conn, socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as out:
            out.connect(str(home / "play.sock"))
            conn.sendall(out.recv(1))
            out.sendall(conn.recv(4096))
            conn.sendall(out.recv(4096))

    threading.Thread(target=relay, daemon=True).start()
    say.HOME = remote
    try:
        say.turn("normal", "session")
        say.deliver("stop", line, "/srv/shop", "session")
    finally:
        say.HOME = home
        forward.close()
    assert lines(log, 1) == ["played"]
    body = FakeServer.requests[0][2]
    assert (body["input"], body["voice"]) == (line, voice)


@pytest.mark.parametrize(
    ("env", "code"),
    [({"WILGA_URL": "http://user:pw@example.com:8000"}, 4), ({"PATH": "/nonexistent"}, 3)],
)
def test_the_receiver_refuses_a_bad_setup(home, env, code):
    full = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(home.parent),
        "WILGA_HOME": str(home),
        "XDG_STATE_HOME": str(home.parent / "state"),
    }
    bin_dir = home.parent / "bin2"
    bin_dir.mkdir()
    (bin_dir / "afplay").write_text("#!/bin/sh\n")
    (bin_dir / "afplay").chmod(0o755)
    full["PATH"] = f"{bin_dir}:/usr/bin:/bin"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--listen"],
        env=full | env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode == code
    assert "pw" not in result.stdout

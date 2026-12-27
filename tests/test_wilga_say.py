"""Tests for plugin/scripts/wilga-say: parsing, summary, voice, settings and playback end to end.

Playback runs the real script against a local fake server with a fake player on PATH, so no
audio device is needed.
"""

import contextlib
import fcntl
import importlib.machinery
import importlib.util
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "plugin" / "scripts" / "wilga-say"
loader = importlib.machinery.SourceFileLoader("wilga_say", str(SCRIPT))
spec = importlib.util.spec_from_loader("wilga_say", loader)
say = importlib.util.module_from_spec(spec)
loader.exec_module(say)

# What the fake server returns: a streamed WAV, its sizes unknown (0xFFFFFFFF), with 100 frames.
WAV = (
    struct.pack("<4sI4s4sIHHI", b"RIFF", 2**32 - 1, b"WAVE", b"fmt ", 16, 1, 1, 24000)
    + struct.pack("<IHH4sI", 48000, 2, 16, b"data", 2**32 - 1)
    + bytes(200)
)
# Codex `notify` argument as captured from codex-cli 0.178.0 (`codex exec`), paths shortened.
CODEX = {
    "type": "agent-turn-complete",
    "thread-id": "01a2857e-45a2-75a0-a120-e70f34f35c24",
    "turn-id": "01a2857e-4982-71d1-b799-dd70f20fd607",
    "cwd": "/home/me/code/shop-api",
    "client": "codex_exec",
    "input-messages": ["Fix the failing test."],
    "last-assistant-message": "Fixed the test.\n\n🔊 Naprawiłem test, wszystko przechodzi.",
}


@pytest.fixture(autouse=True)
def environment(tmp_path, monkeypatch):
    for name in (
        "WILGA_VOICE",
        "WILGA_LANGUAGE",
        "WILGA_MUTE",
        "WILGA_EVENTS",
        "WILGA_SPEED",
        "WILGA_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    for name in ("CLAUDE_CODE_SESSION_ID", "SSH_CONNECTION", "SSH_TTY"):  # tests run in agents
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(say, "STATE", tmp_path / "state")
    monkeypatch.setattr(say, "HOME", tmp_path / "wilga")


def claude(event, **fields):
    return json.dumps({"session_id": "s", "cwd": "/home/me/code/shop-api", **fields} | event)


def test_codex_notify_argument_is_a_stop_with_the_summary():
    assert say.event([json.dumps(CODEX)], "") == (
        "stop",
        "Naprawiłem test, wszystko przechodzi.",
        "/home/me/code/shop-api",
    )


def test_claude_stop_on_stdin_is_a_stop_with_the_summary():
    stdin = claude({"hook_event_name": "Stop"}, last_assistant_message="Done.\n🔊 Gotowe.")
    assert say.event([], stdin) == ("stop", "Gotowe.", "/home/me/code/shop-api")


def test_claude_permission_prompt_names_the_project():
    stdin = claude({"hook_event_name": "Notification", "notification_type": "permission_prompt"})
    assert say.event([], stdin) == (
        "notification",
        "Potrzebuję Twojej zgody w projekcie shop-api.",
        "/home/me/code/shop-api",
    )


@pytest.mark.parametrize("voice", ["emma", "james", "henry"])
def test_permission_prompt_is_in_english_for_an_english_voice(monkeypatch, voice):
    monkeypatch.setenv("WILGA_VOICE", voice)
    stdin = claude({"hook_event_name": "Notification", "notification_type": "permission_prompt"})
    assert say.event([], stdin)[1] == "I need your permission in the shop-api project."


@pytest.mark.parametrize(
    "stdin",
    [
        claude({"hook_event_name": "Notification", "notification_type": "idle_prompt"}),
        claude({"hook_event_name": "SubagentStop"}),
        json.dumps({"type": "something-else"}),
        "",
    ],
)
def test_other_events_say_nothing(stdin):
    assert say.event([], stdin) is None


def test_plain_arguments_are_spoken_as_they_are():
    assert say.event(["Dzień", "dobry."], "") == ("stop", "Dzień dobry.", os.getcwd())


@pytest.mark.parametrize(
    "message, spoken",
    [
        ("Long reply.\n\n🔊 Dodałem testy i README.", "Dodałem testy i README."),
        ("**🔊** Zrobione.", "Zrobione."),
        ("> 🔊 Pierwsza.\n\nMore.\n\n🔊 Ostatnia linia.", "Ostatnia linia."),
        ("🔊 Zmieniłem `config.py` i [docs](docs/api.md).", "Zmieniłem config.py i docs."),
    ],
)
def test_summary_is_the_last_speaker_line(message, spoken):
    assert say.summary(message) == spoken


@pytest.mark.parametrize(
    "message, spoken",
    [
        ("## Done\n\nI fixed **the bug**. Then more.", "Done"),
        ("I fixed **the bug**. Then more.", "I fixed the bug."),
        ("```sh\nrm -rf build\n```\nCleaned up. Next.", "Cleaned up."),
        ("No full stop here", "No full stop here"),
        ("Version 0.2.0 is out! Enjoy.", "Version 0.2.0 is out!"),
        ("", ""),
    ],
)
def test_summary_falls_back_to_the_first_sentence(message, spoken):
    assert say.summary(message) == spoken


def test_fallback_is_cut_at_a_word_near_200_characters():
    spoken = say.summary("słowo " * 100)
    assert spoken.endswith("słowo…")
    assert len(spoken) <= say.MAX_FALLBACK + 1


def test_voice_is_stable_per_project_folder_and_polish():
    first = say.voice("/a/shop-api")
    assert first == say.voice("/elsewhere/shop-api")
    assert first in say.VOICES
    assert {say.voice(f"/p/project-{n}") for n in range(30)} == set(say.VOICES)


def test_wilga_voice_overrides_the_hash(monkeypatch):
    monkeypatch.setenv("WILGA_VOICE", "emma")
    assert say.voice("/a/shop-api") == "emma"


def test_events_default_to_both_and_can_be_limited(monkeypatch):
    assert say.wanted("stop") and say.wanted("notification")
    monkeypatch.setenv("WILGA_EVENTS", "Stop")
    assert say.wanted("stop") and not say.wanted("notification")


def test_wilga_mute_silences_everything(monkeypatch):
    monkeypatch.setenv("WILGA_MUTE", "1")
    assert not say.wanted("stop") and not say.wanted("notification")


def test_mute_toggles_for_every_session():
    assert "muted" in say.toggle_mute()
    assert not say.wanted("stop")
    assert "on" in say.toggle_mute()
    assert say.wanted("stop")


class FakeServer(BaseHTTPRequestHandler):
    requests: list = []
    delay = 0.0
    answer = WAV
    status, detail = 200, ""  # an error status answers {"detail": detail} as the server does

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).requests.append((self.path, self.headers["Authorization"], body))
        time.sleep(self.delay)
        self.send_response(self.status)
        if self.status != 200:
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"detail": self.detail}).encode())
            return
        self.send_header("Content-Type", "audio/wav")
        self.end_headers()
        self.wfile.write(self.answer)

    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    FakeServer.requests, FakeServer.delay = [], 0.0
    FakeServer.status, FakeServer.detail, FakeServer.answer = 200, "", WAV
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), FakeServer)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


@pytest.fixture
def player(tmp_path):
    """A fake `afplay`, first in the player list, that logs what it played and when."""
    bin_dir, log = tmp_path / "bin", tmp_path / "played.log"
    bin_dir.mkdir()
    fake = bin_dir / "afplay"
    fake.write_text(
        f"#!{sys.executable}\n"
        "import os, sys, time\n"
        "start = time.time()\n"
        f"open({str(tmp_path / 'started.log')!r}, 'a').write(f'{{os.getpid()}}\\n')\n"
        "import wave\n"
        "header = open(sys.argv[1], 'rb').read(44)\n"
        "frames = wave.open(sys.argv[1]).getnframes()\n"
        "magic = f'{header[:4].decode()}-{int.from_bytes(header[4:8], \"little\")}-{frames}'\n"
        "time.sleep(0.5)\n"
        f"while os.path.exists({str(tmp_path / 'hold')!r}): time.sleep(0.05)\n"
        f"open({str(log)!r}, 'a').write(f'{{start}} {{time.time()}} {{magic}}\\n')\n"
    )
    fake.chmod(0o755)
    yield bin_dir, log
    (tmp_path / "hold").unlink(missing_ok=True)  # no clip stays after a failed test


def run(tmp_path, args, stdin="", **env):
    """The script as an agent runs it; returns (exit code, seconds until it returned)."""
    started = time.monotonic()
    result = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
        timeout=10,
        env={"HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "xdg"), **env},
    )
    return result.returncode, time.monotonic() - started


def wait_for(path, lines, seconds=10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if path.exists() and len(path.read_text().splitlines()) >= lines:
            return path.read_text().splitlines()
        time.sleep(0.05)
    raise AssertionError(f"{path} did not get {lines} lines")


def test_speaks_through_the_server_and_a_player(tmp_path, server, player):
    bin_dir, log = player
    code, seconds = run(
        tmp_path,
        [json.dumps(CODEX)],
        PATH=str(bin_dir),
        WILGA_URL=server,
        WILGA_API_KEY="key-1",
        WILGA_SPEED="1.2",
    )
    assert code == 0 and seconds < 2  # returns before playback ends
    assert wait_for(log, 1)[0].endswith(" RIFF-236-100")  # the real sizes, for strict players
    path, auth, body = FakeServer.requests[0]
    assert (path, auth) == ("/v1/audio/speech", "Bearer key-1")
    assert body == {
        "model": "wilga",
        "voice": say.voice("/x/shop-api"),
        "input": "Naprawiłem test, wszystko przechodzi.",
        "response_format": "wav",
        "speed": 1.2,
    }


def test_without_wilga_speed_the_server_chooses_it(tmp_path, server, player):
    bin_dir, log = player
    run(tmp_path, [json.dumps(CODEX)], PATH=str(bin_dir), WILGA_URL=server, WILGA_VOICE="nela")
    wait_for(log, 1)
    body = FakeServer.requests[0][2]
    assert body["voice"] == "nela" and "speed" not in body


def test_parallel_sessions_take_turns(tmp_path, server, player):
    bin_dir, log = player
    stdin = json.dumps(CODEX)  # Claude Code speaks through the receiver; Codex plays here
    procs = [
        subprocess.Popen(
            [sys.executable, str(SCRIPT)],
            stdin=subprocess.PIPE,
            env={"HOME": str(tmp_path), "PATH": str(bin_dir), "WILGA_URL": server},
        )
        for _ in range(3)
    ]
    for proc in procs:
        proc.communicate(stdin.encode(), timeout=10)
    played = sorted(tuple(map(float, line.split()[:2])) for line in wait_for(log, 3))
    for (_, end), (start, _) in zip(played, played[1:], strict=False):
        assert start >= end  # one clip at a time


def test_mute_stops_clips_waiting_for_their_turn(tmp_path, server, player):
    bin_dir, log = player
    stdin = json.dumps(CODEX)  # Claude Code speaks through the receiver; Codex plays here
    env = {"HOME": str(tmp_path), "PATH": str(bin_dir), "WILGA_URL": server}
    (tmp_path / "hold").touch()  # the first clip plays until muting cuts it
    for _ in range(2):
        subprocess.run([sys.executable, str(SCRIPT)], input=stdin.encode(), env=env, timeout=10)
    clip = int(wait_for(tmp_path / "started.log", 1)[0])  # its player; the second clip waits
    deadline = time.monotonic() + 10
    while len(FakeServer.requests) < 2 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert len(FakeServer.requests) == 2  # both passed the first mute check
    say.STATE = tmp_path / ".local" / "state" / "wilga-say"
    say.toggle_mute()
    with contextlib.suppress(ProcessLookupError):  # wilga-say killed and reaped it
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            os.kill(clip, 0)
            time.sleep(0.05)
        pytest.fail("muting did not cut the first clip")
    time.sleep(1)  # time for the second clip to start, had muting not stopped it
    assert len((tmp_path / "started.log").read_text().splitlines()) == 1  # the second never starts
    assert not log.exists()  # no clip played to its end


@pytest.mark.skipif(
    subprocess.run(["uv", "python", "find", "3.9"], capture_output=True).returncode != 0,
    reason="no Python 3.9",
)
def test_starts_on_python_3_9(tmp_path, server, player):
    """macOS still ships Python 3.9 as /usr/bin/python3."""
    python = subprocess.run(
        ["uv", "python", "find", "3.9"], capture_output=True, text=True, check=True
    ).stdout.strip()
    bin_dir, log = player
    env = {"HOME": str(tmp_path), "PATH": str(bin_dir), "WILGA_URL": server}
    for stdin in ("", json.dumps(CODEX) + "garbage", claude({"hook_event_name": "Stop"})):
        result = subprocess.run(
            [python, str(SCRIPT)], input=stdin, capture_output=True, text=True, env=env
        )
        assert (result.returncode, result.stderr) == (0, "")
    result = subprocess.run([python, str(SCRIPT), json.dumps(CODEX)], env=env, timeout=10)
    assert result.returncode == 0
    assert wait_for(log, 1)[0].endswith(" RIFF-236-100")


def test_muted_says_nothing(tmp_path, server, player):
    bin_dir, log = player
    code, _ = run(tmp_path, ["Test."], PATH=str(bin_dir), WILGA_URL=server, WILGA_MUTE="1")
    time.sleep(0.5)
    assert code == 0 and not FakeServer.requests and not log.exists()


@pytest.mark.parametrize("args", [[json.dumps(CODEX)], ["Gotowe."]], ids=["notify", "text"])
@pytest.mark.parametrize(("role", "plays"), [(None, True), ("remote", False), ("speakers", False)])
def test_over_ssh_notify_and_text_play_unless_set_up_as_remote(
    tmp_path, server, player, args, role, plays
):
    """As in v0.4 they play where the script runs; a remote or unreadable role stays silent."""
    bin_dir, log = player
    if role:
        (tmp_path / ".wilga").mkdir(mode=0o700)
        (tmp_path / ".wilga/role").write_text(role)
    ssh = "10.0.0.1 5000 10.0.0.2 22"
    code, _ = run(tmp_path, args, PATH=str(bin_dir), WILGA_URL=server, SSH_CONNECTION=ssh)
    assert code == 0
    if plays:
        wait_for(log, 1)
    else:
        time.sleep(1)
        assert not FakeServer.requests and not log.exists()


def closed_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_server_down_is_silent_and_does_not_block(tmp_path, player):
    bin_dir, log = player
    url = f"http://127.0.0.1:{closed_port()}"
    code, seconds = run(tmp_path, [json.dumps(CODEX)], PATH=str(bin_dir), WILGA_URL=url)
    time.sleep(0.5)
    assert (code, seconds < 2, log.exists()) == (0, True, False)


def test_a_hanging_server_times_out(server, monkeypatch):
    FakeServer.delay = 3
    monkeypatch.setattr(say, "TIMEOUT", 0.5)
    monkeypatch.setenv("WILGA_URL", server)
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        say.fetch("Test.", "dorota")
    assert time.monotonic() - started < 2


def test_a_hanging_server_does_not_block_the_agent(tmp_path, server, player):
    FakeServer.delay = 5
    code, seconds = run(tmp_path, ["Test."], PATH=str(player[0]), WILGA_URL=server)
    assert code == 0 and seconds < 2


def test_bad_input_exits_zero(tmp_path):
    assert run(tmp_path, [], stdin="{not json")[0] == 0
    assert run(tmp_path, [], stdin="")[0] == 0


def test_no_player_is_silent(tmp_path, server):
    empty = tmp_path / "empty"
    empty.mkdir()
    code, _ = run(tmp_path, ["Test."], PATH=str(empty), WILGA_URL=server)
    assert code == 0


def test_mute_command_prints_the_state(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--mute"],
        capture_output=True,
        text=True,
        env={"HOME": str(tmp_path)},
    )
    assert "muted" in result.stdout
    assert (tmp_path / ".local" / "state" / "wilga-say" / "muted").exists()


def test_no_key_sends_no_authorization_header(tmp_path, server, player):
    """A server on 127.0.0.1 without API_KEY needs no key; wilga-say sends no empty `Bearer `."""
    bin_dir, log = player
    code, _ = run(tmp_path, ["Test."], PATH=str(bin_dir), WILGA_URL=server)
    wait_for(log, 1)
    assert code == 0 and FakeServer.requests[0][1] is None


def context(tmp_path, **env):
    """What the plugin's SessionStart hook prints, run from hooks.json as Claude Code runs it."""
    hooks = json.loads((SCRIPT.parent.parent / "hooks" / "hooks.json").read_text())["hooks"]
    (command,) = [hook["command"] for hook in hooks["SessionStart"][0]["hooks"]]
    result = subprocess.run(
        ["sh", "-c", command],
        input=claude({"hook_event_name": "SessionStart", "source": "startup"}),
        capture_output=True,
        text=True,
        timeout=10,
        env={
            "HOME": str(tmp_path),
            "PATH": os.environ["PATH"],
            "CLAUDE_PLUGIN_ROOT": str(SCRIPT.parent.parent),
            **env,
        },
    )
    assert (result.returncode, result.stderr) == (0, "")
    return result.stdout


def test_a_new_session_starts_silent(tmp_path):
    """Since 0.5 the voice is turned on per conversation (/wilga:on); see test_wilga_live.py."""
    (tmp_path / ".wilga").mkdir(mode=0o700)
    (tmp_path / ".wilga" / "role").write_text("local")
    assert context(tmp_path) == ""


def test_the_codex_snippet_asks_for_a_polish_speaker_line():
    out = say.context("/x/shop-api")
    assert out.startswith("## Voice summary\n")
    assert "starts with `🔊 ` and says in Polish, in one or two short sentences" in out


def test_the_codex_snippet_asks_for_english_with_an_english_voice(monkeypatch):
    monkeypatch.setenv("WILGA_VOICE", "emma")
    assert "says in English," in say.context("/x")
    monkeypatch.setenv("WILGA_VOICE", "tomasz")
    assert "says in Polish," in say.context("/x")


def test_codex_and_manual_speech_keep_one_language(monkeypatch):
    """The language follows the conversation only in Claude Code; elsewhere as in v0.4."""
    frames = []
    monkeypatch.setattr(say, "send", lambda item, *_: frames.append(item) or {"status": "queued"})
    say.deliver("stop", "The test is fixed.", "/x/shop-api", None)
    monkeypatch.setenv("WILGA_LANGUAGE", "en")
    say.deliver("stop", "The test is fixed.", "/x/shop-api", None)
    assert [frame["voice"] for frame in frames] == [say.VOICES[zlib_pick("shop-api")], "emma"]


@pytest.mark.parametrize("language", [None, "auto"])
def test_codex_and_manual_speech_use_the_one_voice_for_every_text(monkeypatch, language):
    """As in v0.4.1, also with WILGA_LANGUAGE=auto, which v0.4.1 did not know."""
    frames = []
    monkeypatch.setattr(say, "send", lambda item, *_: frames.append(item) or {"status": "queued"})
    monkeypatch.setenv("WILGA_VOICE", "emma")
    if language:
        monkeypatch.setenv("WILGA_LANGUAGE", language)
    say.deliver("stop", "The test is fixed.", "/x/shop-api", None)
    say.deliver("stop", "Test już przechodzi.", "/x/shop-api", None)
    assert [frame["voice"] for frame in frames] == ["emma", "emma"]


def zlib_pick(folder):
    return zlib.crc32(folder.encode()) % len(say.VOICES)


def test_the_codex_snippet_matches_the_docs():
    docs = (SCRIPT.parent.parent.parent / "docs" / "narrator.md").read_text()
    assert say.context("/x").strip().split("\n")[-1] in docs


def test_the_codex_snippet_is_empty_while_muted_or_without_stop(monkeypatch):
    monkeypatch.setenv("WILGA_EVENTS", "notification")
    assert say.context("/x") == ""
    monkeypatch.setenv("WILGA_MUTE", "1")
    assert say.context("/x") == ""


def check(tmp_path, python=sys.executable, **env):
    """`wilga-say --check` as `/wilga:test` runs it: (output, seconds)."""
    started = time.monotonic()
    result = subprocess.run(
        [python, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        timeout=10,
        env={"HOME": str(tmp_path), **env},
    )
    assert (result.returncode, result.stderr) == (0, "")
    return result.stdout.strip(), time.monotonic() - started


def test_check_speaks_and_waits_for_the_player(tmp_path, server, player):
    bin_dir, log = player
    out, seconds = check(tmp_path, PATH=str(bin_dir), WILGA_URL=server, WILGA_VOICE="emma")
    assert out == f"OK: the voice emma spoke through {server}."
    assert seconds >= 0.5 and log.exists()  # the fake player takes 0.5 s; done by then
    assert FakeServer.requests[0][2]["input"] == "I am working."


def test_check_says_when_the_server_is_not_reachable(tmp_path, player):
    url = f"http://127.0.0.1:{closed_port()}"
    out, _ = check(tmp_path, PATH=str(player[0]), WILGA_URL=url)
    assert out.startswith(f"Silent: no wilga-tts-server at {url} (")
    assert "`uvx wilga-tts-server`" in out


@pytest.mark.parametrize(
    "status, detail, key, reason",
    [
        (401, "Invalid or missing API key", None, "Set WILGA_API_KEY to the same key."),
        (401, "Invalid or missing API key", "wrong", "WILGA_API_KEY is not the server's API_KEY."),
        (403, "Host is not allowed", None, "localhost or a loopback IP in WILGA_URL"),
        (503, "API key is not configured", None, "listens off loopback (such as Docker"),
        (503, "Server is busy, try again", None, "busy or still loading its models."),
        (404, "Not Found", None, "this is not a wilga-tts-server. Check WILGA_URL."),
        (404, "unknown voice 'x'; choose from dorota", None, "choose from dorota)."),
    ],
)
def test_check_explains_what_the_server_refused(
    tmp_path, server, player, status, detail, key, reason
):
    FakeServer.status, FakeServer.detail = status, detail
    env = {"PATH": str(player[0]), "WILGA_URL": server} | ({"WILGA_API_KEY": key} if key else {})
    out, _ = check(tmp_path, **env)
    assert out.startswith(f"Silent: {server} answered {status} ({detail})")
    assert reason in out
    assert not player[1].exists()


def test_check_says_when_muted(tmp_path, server, player):
    out, _ = check(tmp_path, PATH=str(player[0]), WILGA_URL=server, WILGA_MUTE="1")
    assert out == "Silent: WILGA_MUTE=1 is set. Remove it to hear the voice."
    (tmp_path / ".local" / "state" / "wilga-say").mkdir(parents=True)
    (tmp_path / ".local" / "state" / "wilga-say" / "muted").touch()
    out, _ = check(tmp_path, PATH=str(player[0]), WILGA_URL=server)
    assert out.startswith("Silent: the voice is muted. Run /wilga:mute")
    assert not FakeServer.requests


def test_check_says_when_there_is_no_player(tmp_path, server):
    empty = tmp_path / "empty"
    empty.mkdir()
    out, _ = check(tmp_path, PATH=str(empty), WILGA_URL=server)
    assert out.startswith("Silent: no audio player found.")


def test_check_says_when_the_player_fails(tmp_path, server):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "paplay").write_text("#!/bin/sh\nexit 1\n")
    (bin_dir / "paplay").chmod(0o755)
    out, _ = check(tmp_path, PATH=str(bin_dir), WILGA_URL=server)
    assert out == "Silent: the player paplay failed (exit code 1). Check the sound output."


@pytest.mark.skipif(
    subprocess.run(["uv", "python", "find", "3.8"], capture_output=True).returncode != 0,
    reason="no Python 3.8",
)
def test_check_says_when_python_is_too_old(tmp_path):
    python = subprocess.run(
        ["uv", "python", "find", "3.8"], capture_output=True, text=True, check=True
    ).stdout.strip()
    out, _ = check(tmp_path, python)
    assert out.startswith("Silent: wilga-say needs Python 3.9 or newer, this is 3.8.")


def test_check_does_not_wait_while_another_session_speaks(tmp_path, server, player):
    """A session stuck holding the player must not hang /wilga:test; hooks still queue."""
    state = tmp_path / ".local" / "state" / "wilga-say"
    state.mkdir(parents=True)
    with open(state / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        out, seconds = check(tmp_path, PATH=str(player[0]), WILGA_URL=server)
    assert out == "Silent: another session is speaking right now. Run the test again in a moment."
    assert seconds < 5 and not player[1].exists()


def test_check_says_when_the_player_hangs(tmp_path, server, player, monkeypatch):
    monkeypatch.setattr(say, "PLAY_TIMEOUT", 0.1)  # the fake player takes 0.5 s
    monkeypatch.setenv("PATH", str(player[0]))
    monkeypatch.setenv("WILGA_URL", server)
    assert say.check() == (
        "Silent: the player afplay did not finish in 0.1 s. Check the sound output."
    )


def test_check_says_when_the_state_folder_is_unusable(tmp_path, server, player):
    out, _ = check(tmp_path, PATH=str(player[0]), WILGA_URL=server, XDG_STATE_HOME="/dev/null")
    assert out.startswith("Silent: could not play the test sentence (")
    assert "/dev/null/wilga-say" in out and out.endswith(" and afplay.")


def test_check_blames_a_bad_speed_without_asking_the_server(tmp_path, server, player):
    out, _ = check(tmp_path, PATH=str(player[0]), WILGA_URL=server, WILGA_SPEED="fast")
    assert out == (
        "Silent: WILGA_SPEED=fast is not a number. Set it to one, such as 1.1, or unset it."
    )
    assert not FakeServer.requests


def test_check_always_prints_a_line(tmp_path, server, player, monkeypatch, capsys):
    monkeypatch.setattr(say, "check", lambda **_: 1 / 0)
    say.main(["--check"])
    assert capsys.readouterr().out == (
        "Silent: wilga-say --check failed: ZeroDivisionError('division by zero')\n"
    )

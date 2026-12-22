"""`wilga uninstall`: it deletes files and stops processes, so every test has its own HOME."""

import fcntl
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[1] / "plugin/scripts"
SETUP = SCRIPTS / "wilga-setup"
SESSION = "0d3c5a52-1f43-4c1f-9b8e-2f1c7a3e9b10"
# Stands in for uvx: the server on the inherited socket, with a child that shares its group.
UVX = f"""#!{sys.executable}
import http.server, os, socket, sys
if 'hf' in sys.argv:
    open(os.environ['HOME'] + '/hf.log', 'w').write(' '.join(sys.argv[1:]))
    sys.exit(int(os.environ.get('HF_EXIT', '0')))
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{{"status":"ok"}}')
    def log_message(self, *args):
        pass
if os.fork():
    os.wait()
    sys.exit()
server = http.server.HTTPServer(('127.0.0.1', 0), Handler, bind_and_activate=False)
server.socket.close()
server.socket = socket.socket(fileno=3)
server.serve_forever()
"""


@pytest.fixture
def home():
    folder = Path(tempfile.mkdtemp(prefix="wu", dir="/tmp"))  # short: it holds a socket
    (folder / "tools").mkdir()
    (folder / "tools/uvx").write_text(UVX)
    (folder / "tools/afplay").write_text("#!/bin/sh\n")
    for tool in (folder / "tools").iterdir():
        tool.chmod(0o755)
    yield folder
    shutil.rmtree(folder)


def environment(home, **extra):
    return {"HOME": str(home), "PATH": f"{home / 'tools'}:/usr/bin:/bin", **extra}


def wilga(home, *args, **extra):
    env = {key: value for key, value in environment(home, **extra).items() if value is not None}
    return subprocess.run(
        [sys.executable, "-I", str(SETUP), *args],
        env=env,
        cwd="/",
        capture_output=True,
        text=True,
        timeout=30,
    )


def tree(folder):
    return {
        str(path.relative_to(folder)): path.lstat().st_mtime_ns for path in folder.rglob("*")
    } | {str(path.relative_to(folder)): os.readlink(path) for path in links(folder)}


def links(folder):
    return [path for path in folder.rglob("*") if path.is_symlink()]


def used(home, role="both"):
    """An installation after some use, with everything Wilga writes."""
    assert wilga(home, role, "--apply").returncode == 0
    base = home / ".wilga"
    for folder, name, text in [
        ("on", SESSION, "normal"),
        ("lang", SESSION, "pl"),
        ("grant", "toolu_01Abc", SESSION),
        ("grant", ".toolu_01Abc.taken.12.34", SESSION),
        ("test", SESSION, "123"),
    ]:
        (base / folder).mkdir(mode=0o700, exist_ok=True)
        (base / folder / name).write_text(text)
    for name in ("receiver.lock", "server.lock", "status.json", ".status-12", "home-vps"):
        (base / name).write_text("999999")
    bind(base / ("sock/live-0000000a.sock" if role == "remote" else "play.sock"))
    state = home / ".local/state/wilga-say"
    state.mkdir(parents=True)
    (state / "lock").touch()
    (state / "tmpabc123.wav").touch()
    return base


def bind(path):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind(str(path))


def test_the_plan_changes_nothing(home):
    base = used(home)
    before = tree(home)
    result = wilga(home, "uninstall")
    assert result.returncode == 0, result.stderr
    assert tree(home) == before
    for path in ("bin/wilga-say", "role", "play.sock", f"on/{SESSION}", "home-vps"):
        assert f"Remove {base / path}\n" in result.stdout
    assert f"Remove {home / '.local/bin/wilga'}\n" in result.stdout
    assert "repeat with --apply" in result.stdout and "Removed" not in result.stdout


@pytest.mark.parametrize("role", ["both", "remote"])
def test_apply_removes_all_of_wilga_and_can_be_repeated(home, role):
    base = used(home, role)
    other = home / ".local/bin/other"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.touch()
    result = wilga(home, "uninstall", "--apply")
    assert result.returncode == 0, result.stderr
    assert not base.exists() and not (home / ".local/state/wilga-say").exists()
    assert not os.path.lexists(home / ".local/bin/wilga")
    assert other.exists()
    assert "Remote accounts used from here: vps." in result.stdout
    assert ("On the computer with the speakers" in result.stdout) == (role == "remote")
    assert ("uv cache prune" in result.stdout) == (role != "remote")
    again = wilga(home, "uninstall", "--apply")
    assert again.returncode == 0 and "Nothing of Wilga to remove here." in again.stdout


def test_an_interrupted_uninstall_can_be_finished(home):
    base = used(home)
    for name in ("role", "receiver.lock", "play.sock", "bin/wilga-ssh", "bin/wilga-say"):
        (base / name).unlink()
    launcher = home / ".local/bin/wilga"  # the commands go last, so this still works
    result = subprocess.run(
        [str(launcher), "uninstall", "--apply"],
        env=environment(home),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert not base.exists() and not os.path.lexists(launcher)


def test_a_dangling_link_is_removed_after_the_folder_is_gone(home):
    shutil.rmtree(used(home))
    assert wilga(home, "uninstall", "--apply").returncode == 0
    assert not os.path.lexists(home / ".local/bin/wilga")


def test_unknown_files_and_links_stay_and_are_listed(home):
    base = used(home)
    precious = home / "precious"
    precious.mkdir()
    for name in ("normal", "wilga-say", "live-0000000b.sock"):
        (precious / name).write_text("normal")
    keep = {
        base / "notes.txt": "mine",
        base / "on/notes": "my own notes",  # a session's name, not its content
        base / "home-": "x",
        base / "sock": "not a folder",
        base / "bin/helper": "mine",
    }
    for path, text in keep.items():
        path.write_text(text)
    (base / "bin/wilga-say").write_text("#!/bin/sh\n# someone else's\n")
    (base / "lang" / SESSION).unlink()
    (base / "lang" / SESSION).symlink_to(precious / "normal")
    shutil.rmtree(base / "grant")
    (base / "grant").symlink_to(precious)
    (base / "status.json").unlink()
    (base / "status.json").symlink_to(precious / "normal")
    left = [*keep, base / "bin/wilga-say", base / "lang" / SESSION, base / "grant"]
    left += [base / "status.json"]
    result = wilga(home, "uninstall", "--apply")
    assert result.returncode == 0, result.stderr
    for path in left:
        assert os.path.lexists(path), path
        assert f"Keep {path}: not recognised as Wilga's." in result.stdout
    assert sorted(path.name for path in precious.iterdir()) == [
        "live-0000000b.sock",
        "normal",
        "wilga-say",
    ]
    assert not (base / "role").exists() and not (base / "bin/wilga").exists()


ROOT = pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file, so chmod 0000 hides none")


@ROOT
def test_unreadable_files_do_not_stop_the_uninstall(home):
    """A file known by its content stays and is listed; one known by its name goes."""
    base = used(home)
    checked = [base / "on" / SESSION, base / "lang" / SESSION, base / "bin/wilga-say"]
    named = [base / name for name in ("status.json", "role", "home-vps", "play.sock")]
    named.append(home / ".local/state/wilga-say/lock")
    folder = base / "grant"
    for path in [*checked, *named, folder]:
        path.chmod(0)
    try:
        plan = wilga(home, "uninstall")
        assert plan.returncode == 0, plan.stderr
        for path in [*checked, folder]:
            assert f"Keep {path}: not recognised as Wilga's." in plan.stdout
        for path in named:
            assert f"Remove {path}\n" in plan.stdout
        result = wilga(home, "uninstall", "--apply")
        assert result.returncode == 0, result.stderr
        assert all(os.path.lexists(path) for path in [*checked, folder])
        assert not any(os.path.lexists(path) for path in named)
    finally:
        folder.chmod(0o700)


@ROOT
@pytest.mark.parametrize("name", ["receiver.lock", "server.lock"])
def test_an_unreadable_lock_stops_apply_before_it_changes_anything(home, name):
    """Without the lock nobody can tell whether Wilga runs, so nothing is removed."""
    base = used(home)
    (base / name).chmod(0)
    plan = wilga(home, "uninstall")
    assert plan.returncode == 0, plan.stderr
    assert f"Cannot read {base / name}" in plan.stdout and "repeat with --apply" in plan.stdout
    before = tree(home)
    result = wilga(home, "uninstall", "--apply")
    assert result.returncode == 1 and tree(home) == before
    assert f"Cannot read {base / name}" in result.stderr and "Nothing was changed" in result.stderr


@pytest.mark.parametrize("target", ["elsewhere", None])
def test_a_launcher_that_is_not_ours_stays(home, target):
    used(home)
    link = home / ".local/bin/wilga"
    link.unlink()
    link.symlink_to(home / target) if target else link.write_text("a program")
    result = wilga(home, "uninstall", "--apply")
    assert result.returncode == 0 and os.path.lexists(link)
    assert f"Keep {link}: it does not point to" in result.stdout


def test_a_linked_wilga_folder_is_not_followed(home):
    base = used(home)
    base.rename(home / "real")
    base.symlink_to(home / "real")
    before = tree(home / "real")
    result = wilga(home, "uninstall", "--apply")
    assert result.returncode != 0 and "Nothing was changed" in result.stderr
    assert tree(home / "real") == before and base.is_symlink()


@pytest.mark.parametrize("value", [None, "", ".", "/nonexistent-home", "/"])
def test_without_a_home_of_ones_own_nothing_happens(home, value):
    """Python would fall back to the real home folder of the account."""
    result = wilga(home, "uninstall", "--apply", HOME=value)
    assert result.returncode != 0
    assert result.stderr.strip() == "HOME must be your own home folder. Nothing was changed."
    assert result.stdout == ""


def test_the_mute_stays_for_the_stable_plugin(home):
    used(home)
    mute = home / ".local/state/wilga-say/muted"
    mute.touch()
    result = wilga(home, "uninstall", "--apply")
    assert [path.name for path in mute.parent.iterdir()] == ["muted"]
    assert f"Keep {mute}: without it the stable plugin would speak." in result.stdout


def test_the_lock_of_a_speaking_narrator_stays(home):
    used(home)
    with open(home / ".local/state/wilga-say/lock") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert wilga(home, "uninstall", "--apply").returncode == 0
    assert (home / ".local/state/wilga-say/lock").exists()


# The models.


def weights(home):
    folder = home / ".cache/huggingface/hub/models--lion-ai--wilga"
    folder.mkdir(parents=True)
    (folder.parent / "models--other--model").mkdir()
    return folder


def test_models_stay_unless_asked(home):
    used(home)
    folder = weights(home)
    result = wilga(home, "uninstall", "--apply")
    assert folder.exists() and not (home / "hf.log").exists()
    assert f"Keep the models in {folder}." in result.stdout and "--models" in result.stdout


def test_models_go_through_hugging_faces_own_tool(home):
    folder = weights(home)
    assert "Remove the Wilga models" in wilga(home, "uninstall", "--models").stdout
    assert not (home / "hf.log").exists()  # only a plan
    result = wilga(home, "uninstall", "--models", "--apply")
    assert result.returncode == 0, result.stderr
    assert (home / "hf.log").read_text() == (
        "--python 3.12 --from wilga-tts-server==0.4.1 hf cache rm model/lion-ai/wilga --yes"
    )
    failed = wilga(home, "uninstall", "--models", "--apply", HF_EXIT="1")
    assert failed.returncode != 0 and "the models were not removed" in failed.stderr
    (home / "tools/uvx").unlink()
    result = wilga(home, "uninstall", "--models", "--apply")
    assert "hf cache rm model/lion-ai/wilga" in result.stdout and folder.exists()


# What stays for the user.


def test_steps_for_both_marketplaces_with_and_without_claude(home):
    out = wilga(home, "uninstall").stdout
    for market in ("wilga-live-beta", "wilga-tts-server"):
        assert f'"$CLAUDE_CODE_EXECPATH" plugin uninstall wilga@{market}\n' in out
        assert f'"$CLAUDE_CODE_EXECPATH" plugin marketplace remove {market}\n' in out
    assert "mcp__plugin_wilga_live__wilga_say in /permissions" in out
    (home / "tools/claude").write_text("#!/bin/sh\ntouch ran\n")
    (home / "tools/claude").chmod(0o755)
    out = wilga(home, "uninstall").stdout
    assert "    claude plugin uninstall wilga@wilga-tts-server\n" in out
    assert "CLAUDE_CODE_EXECPATH" not in out


# The processes.


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def answers(number):
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", number)) == 0


def until(condition, seconds=10):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert condition()


@pytest.fixture
def started(home):
    """A running `wilga start` (receiver and server); (process, port)."""
    assert wilga(home, "local", "--apply").returncode == 0
    number = port()
    process = subprocess.Popen(
        [str(home / ".local/bin/wilga"), "start"],
        env=environment(home, WILGA_URL=f"http://127.0.0.1:{number}"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    until((home / ".wilga/play.sock").exists)
    receiver = int((home / ".wilga/receiver.lock").read_text())
    group = int((home / ".wilga/server.lock").read_text())
    yield process, number
    for stop, target in ((os.kill, process.pid), (os.kill, receiver), (os.killpg, group)):
        try:
            stop(target, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def test_uninstall_stops_wilga_start(home, started):
    process, number = started
    plan = wilga(home, "uninstall")
    assert "Stop the receiver (process " in plan.stdout
    assert "Stop Wilga's own server (process group " in plan.stdout
    assert process.poll() is None and answers(number)  # only a plan
    result = wilga(home, "uninstall", "--apply")
    assert result.returncode == 0, result.stderr
    process.wait(timeout=5)
    assert not answers(number) and not (home / ".wilga").exists()


def test_uninstall_stops_what_a_crash_left_behind(home, started):
    process, number = started
    process.kill()  # nothing is left to stop the receiver and the server
    process.wait()
    assert answers(number)
    result = wilga(home, "uninstall", "--apply")
    assert result.returncode == 0, result.stderr
    assert not answers(number) and not (home / ".wilga").exists()


def test_a_second_start_does_not_take_over_the_lock(home, started):
    result = wilga(home, "start", WILGA_URL=f"http://127.0.0.1:{port()}")
    assert result.returncode != 0 and "already runs in another terminal" in result.stderr
    assert (home / ".wilga/server.lock").read_text().isdigit()


def test_an_existing_server_keeps_running(home):
    assert wilga(home, "local", "--apply").returncode == 0
    listener = socket.create_server(("127.0.0.1", 0))
    number = listener.getsockname()[1]

    def own_server():
        os.dup2(listener.fileno(), 3)

    server = subprocess.Popen(
        [str(home / "tools/uvx"), "wilga-tts-server==0.4.1"],
        preexec_fn=own_server,
        close_fds=False,
        start_new_session=True,
    )
    listener.close()
    receiver = subprocess.Popen(
        [str(home / ".local/bin/wilga"), "start", "--existing"],
        env=environment(home, WILGA_URL=f"http://127.0.0.1:{number}"),
        stdout=subprocess.DEVNULL,
    )
    try:
        until((home / ".wilga/play.sock").exists)
        result = wilga(home, "uninstall", "--apply")
        assert result.returncode == 0, result.stderr
        receiver.wait(timeout=5)
        assert server.poll() is None and answers(number)
    finally:
        os.killpg(server.pid, signal.SIGKILL)
        server.wait()


@pytest.mark.parametrize("args", [["uninstall", "--apply"], ["shutdown"]])
@pytest.mark.parametrize("exists", [True, False])
def test_a_linked_off_is_not_followed(home, args, exists):
    base, target = used(home), home / "outside"
    if exists:
        target.write_text("mine")
        os.utime(target, (1, 1))
    (base / "off").symlink_to(target)
    result = wilga(home, *args)
    assert result.returncode != 0 and f"{base / 'off'} is not a file of yours" in result.stderr
    assert target.exists() == exists and (not exists or target.stat().st_mtime == 1)
    assert (base / "role").exists()


@pytest.mark.parametrize("args", [["uninstall", "--apply"], ["shutdown"]])
@pytest.mark.parametrize("before", [True, False])
def test_a_failed_stop_does_not_keep_wilga_off(home, args, before):
    base = used(home)
    if before:  # shut down earlier: that stays
        (base / "off").touch()
    with open(base / "receiver.lock") as lock:  # held by a process nobody can name
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert "Cannot tell which process to stop." in wilga(home, *args).stderr
    assert (base / "off").exists() == before


@pytest.mark.parametrize("name", ["receiver.lock", "server.lock"])
def test_a_check_is_not_a_running_process(home, name):
    base = used(home)
    with open(base / name) as other:
        fcntl.flock(other, fcntl.LOCK_SH)  # what a check holds
        assert "Stop " not in wilga(home, "uninstall").stdout
        result = wilga(home, "uninstall", "--apply")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name", ["receiver.lock", "server.lock"])
@pytest.mark.parametrize("is_held", [True, False])
def test_a_stranger_with_a_recorded_number_is_never_stopped(home, name, is_held):
    """A number left in a lock file may belong to another process by now."""
    base = used(home)
    stranger = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        (base / name).write_text(str(stranger.pid))
        with open(base / name) as lock:
            if is_held:
                fcntl.flock(lock, fcntl.LOCK_EX)
            result = wilga(home, "uninstall", "--apply")
        assert stranger.poll() is None
        assert (result.returncode != 0) == is_held
        assert (base / "role").exists() == is_held  # cannot tell: nothing was removed
    finally:
        stranger.kill()
        stranger.wait()

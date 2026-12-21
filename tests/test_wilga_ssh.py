"""Contract of the voice-only OpenSSH wrapper, independent of user SSH settings."""

import os
import runpy
import socket
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "plugin/scripts/wilga-ssh"


@pytest.fixture
def ssh(tmp_path, monkeypatch, request):
    monkeypatch.setenv("HOME", str(tmp_path))
    old = os.umask(0o077)
    request.addfinalizer(lambda: os.umask(old))
    base = tmp_path / ".wilga"
    base.mkdir(mode=0o700)
    (base / "role").write_text("local")
    (base / "role").chmod(0o600)
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(base / "play.sock"))
        (base / "play.sock").chmod(0o600)
        listener.listen()
        yield runpy.run_path(str(SCRIPT))["command"]


def test_reconnect_uses_fresh_paths_and_remembers_home(ssh, monkeypatch, tmp_path):
    answers = iter(["/home/ada", "yes"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    first = ssh("vps")
    again = ssh("vps")
    assert first[0] == "/usr/bin/ssh"
    assert first[-1] == "vps"
    assert {"-N", "-T", "ExitOnForwardFailure=yes", "ServerAliveInterval=15"} <= set(first)
    path = first[first.index("-R") + 1]
    assert path.startswith("/home/ada/.wilga/sock/live-")
    assert path.endswith(f".sock:{tmp_path}/.wilga/play.sock")
    assert path != again[again.index("-R") + 1]
    assert not (tmp_path / ".ssh").exists()


@pytest.mark.parametrize("host", ["-oProxyCommand=x", "a;id", "vps ls", "../dev", "vps\n"])
def test_only_a_host_alias(ssh, host):
    with pytest.raises(SystemExit):
        ssh(host)


@pytest.mark.parametrize("home", ["../tmp", "/home/../tmp", "/a:b", "/home/a\n", "/" + "a" * 100])
def test_bad_forward_paths(ssh, home, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: home)
    with pytest.raises(SystemExit):
        ssh("vps")


def test_no_start_for_wrong_role_or_exposed_socket(ssh, tmp_path):
    base = tmp_path / ".wilga"
    (base / "role").write_text("remote")
    with pytest.raises(SystemExit):
        ssh("vps")
    (base / "role").write_text("local")
    (base / "role").chmod(0o600)
    os.chmod(base / "play.sock", 0o666)
    with pytest.raises(SystemExit):
        ssh("vps")


def test_saved_home_must_be_private_and_regular(ssh, tmp_path):
    saved = tmp_path / ".wilga/home-vps"
    saved.symlink_to(tmp_path / ".wilga/role")
    with pytest.raises(SystemExit):
        ssh("vps")


def test_decline_storage_still_connects_once(ssh, monkeypatch, tmp_path):
    answers = iter(["/home/ada", "no"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert ssh("vps")[-1] == "vps"
    assert not (tmp_path / ".wilga/home-vps").exists()

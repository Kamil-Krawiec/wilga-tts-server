"""Exercise the plugin as installed, with an isolated home and no shell profile."""

import os
import runpy
import socket
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "plugin/scripts/wilga-setup"


@pytest.fixture
def run(tmp_path):
    def invoke(*args, script=SCRIPT, **extra):
        return subprocess.run(
            [sys.executable, str(script), *args],
            env={"HOME": str(tmp_path), "PATH": os.defpath, **extra},
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=5,
        )

    return invoke


def test_plan_only_until_consent(run, tmp_path):
    assert run("remote").returncode == 0
    assert not list(tmp_path.iterdir())
    result = run("remote", "--apply")
    assert result.returncode == 0
    assert str(tmp_path) in result.stdout
    base = tmp_path / ".wilga"
    assert (base / "role").read_text().strip() == "remote"
    assert (base / "sock").stat().st_mode & 0o777 == 0o700
    assert [f.name for f in (base / "bin").iterdir()] == ["wilga-say"]
    assert run("start").returncode != 0
    assert run("local", "--apply").returncode != 0


@pytest.mark.parametrize("role", ["both", "local"])
def test_install_and_repeat(run, tmp_path, role):
    for _ in range(2):
        result = run(role, "--apply")
        assert result.returncode == 0, result.stderr
    base = tmp_path / ".wilga"
    assert (base / "role").read_text().strip() == "local"
    assert os.access(tmp_path / ".local/bin/wilga", os.X_OK)
    assert (base / "bin/wilga-say").read_bytes() == (SCRIPT.parent / "wilga-say").read_bytes()
    assert not (tmp_path / ".ssh").exists()
    assert run("start", "--existing", WILGA_URL="http://example.org").returncode != 0


def test_refuse_foreign_files_and_symlinks(run, tmp_path):
    link = tmp_path / ".local/bin/wilga"
    link.parent.mkdir(parents=True)
    link.write_text("unrelated")
    assert run("both", "--apply").returncode != 0
    assert link.read_text() == "unrelated"
    assert not (tmp_path / ".wilga/role").exists()


@pytest.mark.parametrize("unsafe", ["permission", "symlink"])
def test_refuse_unsafe_state(run, tmp_path, unsafe):
    base = tmp_path / ".wilga"
    if unsafe == "symlink":
        base.symlink_to(tmp_path)
    else:
        base.mkdir()
        base.chmod(0o755)
    assert run("remote", "--apply").returncode != 0
    assert not (base / "role").exists()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_one_start_owns_both_children_and_keeps_api_key_private(run, tmp_path, host):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    uvx = tmp_path / "uvx"
    uvx.write_text(f"""#!{sys.executable}
import http.server, os, socket, sys
assert sys.argv[1:] == ['--python','3.12','wilga-tts-server==0.4.1','--sd-activate']
assert os.environ['HOST'] == '127.0.0.1'
assert os.environ['API_KEY'] != 'ambient'
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/healthz':
            assert self.headers['Authorization'] == 'Bearer ' + os.environ['API_KEY']
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{{"status":"ok"}}')
server = http.server.HTTPServer(('127.0.0.1', 0), Handler, bind_and_activate=False)
server.socket.close()
server.socket = socket.socket(fileno=3)
server.serve_forever()
""")
    uvx.chmod(0o700)
    assert run("both", "--apply").returncode == 0
    (tmp_path / ".wilga/bin/wilga-say").write_text("""
import http.client, os, sys
assert sys.argv[1:] == ['--listen', '--child']
conn = http.client.HTTPConnection('127.0.0.1', int(os.environ['WILGA_URL'].split(':')[-1]))
conn.request('GET', '/voices', headers={'Authorization': 'Bearer ' + os.environ['WILGA_API_KEY']})
assert conn.getresponse().status == 200
print('authenticated')
""")
    wrapper = tmp_path / "inherited.py"
    wrapper.write_text(f"""
import os, sys
os.dup2(0, 3)
os.execv(sys.executable, [sys.executable, {str(SCRIPT)!r}, "start"])
""")
    result = run(
        "start",
        script=wrapper if host == "localhost" else SCRIPT,
        PATH=str(tmp_path),
        HOST="0.0.0.0",
        API_KEY="ambient",
        WILGA_URL=f"http://{host}:{port}",
    )
    assert result.returncode == 0, result.stderr
    assert "authenticated" in result.stdout
    assert "ambient" not in result.stdout + result.stderr
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", port), timeout=1)


def test_refuse_socket_redirect_or_credential_in_url(run):
    assert run("local", "--apply").returncode == 0
    for url in [
        "http://private@127.0.0.1:8000",
        "http://localhost:8000/?private",
        "file:///private",
    ]:
        result = run("start", "--existing", WILGA_URL=url)
        assert result.returncode != 0
        assert "private" not in result.stdout + result.stderr


def test_preserve_unknown_files_on_first_install(run, tmp_path):
    base = tmp_path / ".wilga"
    base.mkdir(mode=0o700)
    folder = base / "bin"
    folder.mkdir(mode=0o700)
    other = folder / "wilga-say"
    other.write_text("unrelated")
    assert run("remote", "--apply").returncode != 0
    assert other.read_text() == "unrelated"


def test_reject_symlinked_install_directory(run, tmp_path):
    (tmp_path / ".local").mkdir()
    (tmp_path / ".local/bin").symlink_to(tmp_path)
    assert run("both", "--apply").returncode != 0
    assert not (tmp_path / "wilga").exists()


@pytest.mark.parametrize("action", ["stop", "mute", "test", "status"])
def test_launcher_routes_only_fixed_commands(run, tmp_path, action):
    assert run("local", "--apply").returncode == 0
    (tmp_path / ".wilga/bin/wilga-say").write_text("import sys; print(sys.argv[1:])")
    result = run(action)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(["--check" if action == "test" else "--" + action])


def test_private_group_only(tmp_path, monkeypatch):
    import grp
    import pwd
    from types import SimpleNamespace

    directory = tmp_path / "bin"
    directory.mkdir()
    directory.chmod(0o775)
    user = pwd.getpwuid(os.getuid())
    group = SimpleNamespace(gr_mem=[user.pw_name], gr_name=user.pw_name)
    monkeypatch.setattr(grp, "getgrgid", lambda _: group)
    monkeypatch.setattr(pwd, "getpwall", lambda: [user])
    safe = runpy.run_path(str(SCRIPT))["safe_launcher_dir"]
    with monkeypatch.context() as acl:
        acl.setattr(os, "listxattr", lambda _: ["system.posix_acl_access"], raising=False)
        assert not safe(directory)
    assert safe(directory)
    group.gr_mem.append("other")
    assert not safe(directory)
    group.gr_mem.clear()
    other = SimpleNamespace(pw_uid=user.pw_uid + 1, pw_gid=user.pw_gid)
    monkeypatch.setattr(pwd, "getpwall", lambda: [user, other])
    assert not safe(directory)
    directory.chmod(0o777)
    assert not safe(directory)


def test_ipv6_existing_server_uses_numeric_loopback(monkeypatch):
    setup = runpy.run_path(str(SCRIPT))
    server = setup["server"]
    seen = []
    monkeypatch.setitem(
        server.__wrapped__.__globals__,
        "healthy",
        lambda host, port: seen.append((host, port)) or True,
    )
    env = {"WILGA_URL": "http://[::1]:8080/"}
    with server(True, env):
        assert env["WILGA_URL"] == "http://[::1]:8080"
    assert seen == [("::1", 8080)]


def test_reject_writable_role(run, tmp_path):
    assert run("local", "--apply").returncode == 0
    role = tmp_path / ".wilga/role"
    role.chmod(0o664)
    result = run("local", "--apply")
    assert result.returncode != 0
    assert "Unsafe role" in result.stderr

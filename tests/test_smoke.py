import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx2
import pytest
import uvicorn

import wilga_tts_server
from wilga_tts_server import __main__
from wilga_tts_server.api import RequireApiKey


def test_version_is_set():
    assert wilga_tts_server.__version__


def test_main_serves_the_api_on_port(monkeypatch):
    served = []
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.setenv("PORT", "9123")
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: served.append((app, options)))
    __main__.main([])
    [(app, options)] = served
    assert options == {"host": "127.0.0.1", "port": 9123}  # this machine only, by default
    assert any(route.path == "/v1/audio/speech" for route in app.routes)


@pytest.mark.parametrize(
    ("host", "api_key", "keyless"),
    [
        ("127.0.0.1", "", True),
        ("::1", "", True),
        ("localhost", "", True),
        ("127.0.0.1", "secret-key", False),
        ("0.0.0.0", "", False),
        ("::", "", False),
        ("192.168.1.10", "", False),
        ("wilga.lan", "", False),
    ],
)
def test_main_listens_on_host_and_needs_no_key_only_on_loopback(
    monkeypatch, host, api_key, keyless
):
    served = []
    monkeypatch.setenv("HOST", host)
    monkeypatch.setenv("API_KEY", api_key)
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: served.append((app, options)))
    __main__.main([])
    [(app, options)] = served
    assert options == {"host": host, "port": 8000}
    [auth] = [entry for entry in app.user_middleware if entry.cls is RequireApiKey]
    assert auth.kwargs["keyless"] is keyless


def test_docker_image_listens_on_all_interfaces():
    # Inside the container only the published port reaches it, and compose publishes 127.0.0.1.
    dockerfile = (Path(__file__).parent.parent / "Dockerfile").read_text()
    assert "    HOST=0.0.0.0\n" in dockerfile.split("ENV PATH=", 1)[1]


# The server with the stubbed engine; puts the inherited socket on fd 3, as systemd does.
SD_ACTIVATED_SERVER = """
import os, sys
sys.path.insert(0, sys.argv[2])
from stub import make_engine
from wilga_tts_server import __main__
os.dup2(int(sys.argv[1]), 3)
__main__.Engine = lambda settings: make_engine(load=False, api_key=settings.api_key)[0]
__main__.main(["--sd-activate"])
"""


def sd_activated(address, env, request):
    """Start the server on a socket bound to `address`, as systemd does; `request(url)`'s result."""
    listener = socket.create_server((address, 0))
    url = f"http://127.0.0.1:{listener.getsockname()[1]}"
    env = {**os.environ, "PORT": "1", **env}  # PORT is not used
    env.pop("HOST", None)  # the socket's address decides, not HOST
    command = [sys.executable, "-c", SD_ACTIVATED_SERVER, str(listener.fileno())]
    server = subprocess.Popen(
        [*command, str(Path(__file__).parent)], pass_fds=[listener.fileno()], env=env
    )
    listener.close()  # the server owns it now
    try:
        deadline = time.monotonic() + 30
        while httpx2.get(f"{url}/healthz", timeout=30).status_code != 200:
            assert time.monotonic() < deadline and server.poll() is None
            time.sleep(0.1)
        return request(url)
    finally:
        server.terminate()
        server.wait(timeout=10)


def test_sd_activate_serves_on_the_socket_from_systemd():
    body = {"model": "tts-1", "voice": "dorota", "input": "Raz."}
    headers = {"Authorization": "Bearer test-key"}
    speech = sd_activated(
        "127.0.0.1",
        {"API_KEY": "test-key"},
        lambda url: httpx2.post(f"{url}/v1/audio/speech", json=body, headers=headers),
    )
    assert speech.status_code == 200
    assert speech.content.startswith(b"RIFF")


def test_sd_activate_without_key_is_keyless_only_on_a_loopback_socket():
    def voices(url):
        return httpx2.get(f"{url}/v1/audio/voices").status_code

    assert sd_activated("127.0.0.1", {"API_KEY": ""}, voices) == 200
    assert sd_activated("0.0.0.0", {"API_KEY": ""}, voices) == 503


def test_install_doc_compose_block_is_compose_yaml():
    root = Path(__file__).parent.parent
    install = (root / "docs" / "install.md").read_text()
    assert f"```yaml\n{(root / 'compose.yaml').read_text()}```" in install


def test_docs_never_make_the_output_folder_writable_by_everyone():
    root = Path(__file__).parent.parent
    for doc in [root / "README.md", *(root / "docs").glob("*.md")]:
        text = doc.read_text().replace("(`chmod a+w`)", "")  # the warning against it
        assert "chmod a+w" not in text and "chmod 777" not in text, doc

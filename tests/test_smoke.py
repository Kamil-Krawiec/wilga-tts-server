import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx2
import uvicorn

import wilga_tts_server
from wilga_tts_server import __main__


def test_version_is_set():
    assert wilga_tts_server.__version__


def test_main_serves_the_api_on_port(monkeypatch):
    served = []
    monkeypatch.setenv("PORT", "9123")
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: served.append((app, options)))
    __main__.main([])
    [(app, options)] = served
    assert options == {"host": "0.0.0.0", "port": 9123}
    assert any(route.path == "/v1/audio/speech" for route in app.routes)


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


def test_sd_activate_serves_on_the_socket_from_systemd():
    listener = socket.create_server(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{listener.getsockname()[1]}"
    env = {**os.environ, "API_KEY": "test-key", "PORT": "1"}  # PORT is not used
    command = [sys.executable, "-c", SD_ACTIVATED_SERVER, str(listener.fileno())]
    server = subprocess.Popen(
        [*command, str(Path(__file__).parent)], pass_fds=[listener.fileno()], env=env
    )
    listener.close()  # the server owns it now
    try:
        deadline = time.monotonic() + 30
        while (health := httpx2.get(f"{url}/healthz", timeout=30)).status_code != 200:
            assert time.monotonic() < deadline and server.poll() is None
            time.sleep(0.1)
        body = {"model": "tts-1", "voice": "dorota", "input": "Raz."}
        headers = {"Authorization": "Bearer test-key"}
        speech = httpx2.post(f"{url}/v1/audio/speech", json=body, headers=headers)
    finally:
        server.terminate()
        server.wait(timeout=10)
    assert health.json() == {"status": "ok"}
    assert speech.status_code == 200
    assert speech.content.startswith(b"RIFF")


def test_install_doc_compose_block_is_compose_yaml():
    root = Path(__file__).parent.parent
    install = (root / "docs" / "install.md").read_text()
    assert f"```yaml\n{(root / 'compose.yaml').read_text()}```" in install


def test_docs_never_make_the_output_folder_writable_by_everyone():
    root = Path(__file__).parent.parent
    for doc in [root / "README.md", *(root / "docs").glob("*.md")]:
        text = doc.read_text().replace("(`chmod a+w`)", "")  # the warning against it
        assert "chmod a+w" not in text and "chmod 777" not in text, doc

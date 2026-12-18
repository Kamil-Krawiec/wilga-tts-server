"""Smoke test of the built Docker image.

Runs only when WILGA_IMAGE names an image:

    docker build -t wilga-tts-server:smoke .
    WILGA_IMAGE=wilga-tts-server:smoke uv run pytest -m image

The first start downloads the models into a fresh volume, so it needs the internet.
"""

import asyncio
import json
import os
import subprocess
import time
import uuid

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

IMAGE = os.environ.get("WILGA_IMAGE", "")
KEY = "smoke-test-key"
AUTH = {"Authorization": f"Bearer {KEY}"}
STARTUP_SECONDS = 600  # the first start downloads the models

pytestmark = [pytest.mark.image, pytest.mark.skipif(not IMAGE, reason="WILGA_IMAGE is not set")]


def docker(*args):
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True, timeout=120
    ).stdout.strip()


def wait_until_ready(container, is_ready):
    deadline = time.monotonic() + STARTUP_SECONDS
    while time.monotonic() < deadline:
        if docker("inspect", "--format", "{{.State.Running}}", container) != "true":
            break
        if is_ready():
            return
        time.sleep(2)
    logs = subprocess.run(["docker", "logs", container], capture_output=True, text=True)
    pytest.fail(f"{container} did not become ready:\n{logs.stdout}{logs.stderr}")


def http_ready(url):
    try:
        return httpx2.get(f"{url}/healthz", timeout=5).status_code == 200
    except httpx2.TransportError:
        return False


@pytest.fixture(scope="module")
def volumes():
    names = {path: f"wilga-smoke-{path}-{uuid.uuid4().hex[:8]}" for path in ("data", "output")}
    yield names
    subprocess.run(["docker", "volume", "rm", "-f", *names.values()], capture_output=True)


def run(volumes, *options):
    mounts = [arg for path, name in volumes.items() for arg in ("-v", f"{name}:/{path}")]
    return docker("run", "-d", "-e", f"API_KEY={KEY}", *mounts, *options, IMAGE)


@pytest.fixture(scope="module")
def server(volumes):
    """(base URL, container id) of the image serving on a random local port."""
    container = run(volumes, "-p", "127.0.0.1::8000")
    try:
        url = "http://" + docker("port", container, "8000/tcp").splitlines()[0]
        wait_until_ready(container, lambda: http_ready(url))
        yield url, container
    finally:
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)


def test_server_runs_as_uid_1000(server):
    _, container = server
    status = docker("exec", container, "cat", "/proc/1/status")
    uids = next(line for line in status.splitlines() if line.startswith("Uid:")).split()[1:]
    assert uids == ["1000"] * 4


def test_health_and_playground_are_public_and_the_api_needs_the_key(server):
    url, _ = server  # reached through the published port, so the server listens on 0.0.0.0
    assert httpx2.get(f"{url}/healthz").json() == {"status": "ok"}
    assert httpx2.get(f"{url}/playground").text.startswith("<!DOCTYPE html>")
    assert httpx2.get(f"{url}/v1/models").status_code == 401
    assert httpx2.get(f"{url}/v1/models", headers=AUTH).status_code == 200


def test_without_a_key_the_image_fails_closed(server, volumes):
    # HOST=0.0.0.0 is not loopback, so no key means 503, even from this machine.
    mounts = [arg for path, name in volumes.items() for arg in ("-v", f"{name}:/{path}")]
    container = docker("run", "-d", *mounts, "-p", "127.0.0.1::8000", IMAGE)
    try:
        url = "http://" + docker("port", container, "8000/tcp").splitlines()[0]
        wait_until_ready(container, lambda: http_ready(url))
        assert httpx2.get(f"{url}/v1/models").status_code == 503
    finally:
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)


@pytest.mark.parametrize(
    ("voice", "response_format", "magic"),
    [("dorota", "wav", b"RIFF"), ("emma", "mp3", b"ID3"), ("kuba", "opus", b"OggS")],
)
def test_speaks_every_format(server, voice, response_format, magic):
    url, _ = server
    body = {"model": "tts-1", "voice": voice, "input": "Dzień dobry.", "format": response_format}
    response = httpx2.post(f"{url}/v1/audio/speech", json=body, headers=AUTH, timeout=60)
    assert response.status_code == 200
    assert response.content.startswith(magic)
    assert len(response.content) > 1000


def test_mcp_speak_saves_to_the_output_volume(server):
    url, container = server

    async def speak():
        http = httpx2.AsyncClient(headers=AUTH, timeout=60)
        async with http, Client(streamable_http_client(f"{url}/mcp", http_client=http)) as c:
            return await c.call_tool("speak", {"text": "Dzień dobry.", "filename": "smoke"})

    result = asyncio.run(speak())
    assert not result.is_error
    path = json.loads(result.content[0].text)["path"]
    assert path == "/output/wilga-smoke.wav"  # no OUTPUT_HOST_DIR: the path in the container
    assert docker("exec", container, "stat", "-c", "%u %s", path).startswith("1000 ")


def test_restarts_offline_from_the_data_volume(server, volumes):
    container = run(volumes, "--network", "none")
    probe = "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=5)"
    command = ["docker", "exec", container, "python", "-c", probe]
    try:
        wait_until_ready(
            container, lambda: subprocess.run(command, capture_output=True).returncode == 0
        )
    finally:
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)

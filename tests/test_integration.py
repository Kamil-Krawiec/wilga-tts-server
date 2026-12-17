"""Integration tests with the real Wilga models.

The first run downloads the models (about 24 MB per language) into the Hugging Face cache, or
into DATA_DIR if set. Select with `pytest -m integration`, skip with `-m "not integration"`.
"""

import asyncio
import io
import os
import subprocess
import sys
import wave

import pytest
from fastapi.testclient import TestClient

from wilga_tts_server.api import create_app
from wilga_tts_server.config import Settings
from wilga_tts_server.synthesis import Engine

pytestmark = pytest.mark.integration

RATE = 24000
# Our settings other than DATA_DIR (the model cache) come from the test, never the caller's shell.
SETTINGS = (
    "LANGUAGES",
    "DEFAULT_VOICE",
    "WILGA_THREADS",
    "MAX_CONCURRENT_SYNTHESIS",
    "MAX_QUEUE",
    "MAX_INPUT_CHARS",
    "API_KEY",
    "PORT",
)


def isolated_env(**overrides):
    env = {name: value for name, value in os.environ.items() if name not in SETTINGS}
    return {**env, "WILGA_THREADS": "2", **overrides}


@pytest.fixture(scope="module")
def engine():
    engine = Engine(Settings.from_env(isolated_env(LANGUAGES="pl,en")))
    engine.load()
    yield engine
    engine.close()


def synthesize(engine, text, voice, **options):
    async def collect():
        return [chunk async for chunk in engine.synthesize(text, voice, **options)]

    return asyncio.run(collect())


def read_wav(data):
    """(frames, sample rate). The streaming header has no length, so count the bytes."""
    with wave.open(io.BytesIO(data)) as f:
        assert (f.getnchannels(), f.getsampwidth()) == (1, 2)
        return (len(data) - 44) // 2, f.getframerate()


def test_loaded_all_voices(engine):
    assert engine.sample_rate == RATE
    assert engine.default_voice == "dorota"
    assert engine.voices == {
        **dict.fromkeys(["dorota", "marta", "zosia", "nela", "tomasz", "kuba", "jerzy"], "pl"),
        **dict.fromkeys(["emma", "james", "henry"], "en"),
    }


@pytest.mark.parametrize(
    ("voice", "text"),
    [("dorota", "Dzień dobry! Jak się masz?"), ("emma", "Good morning! How are you?")],
)
def test_speaks_polish_and_english(engine, voice, text):
    chunks = synthesize(engine, text, voice)
    assert len(chunks) == 2  # one per sentence
    frames, rate = read_wav(b"".join(chunks))
    assert rate == RATE
    assert 0.5 < frames / RATE < 5  # the stub-free audio has a plausible length


def test_speed_shortens_speech(engine):
    normal = len(synthesize(engine, "Dzień dobry.", "marta", response_format="pcm")[0])
    fast = len(synthesize(engine, "Dzień dobry.", "marta", response_format="pcm", speed=2)[0])
    assert fast < normal * 0.75


def test_works_offline_from_cache(engine):
    """With the cache filled by the fixture, a fresh process loads with HF_HUB_OFFLINE=1."""
    code = """
import asyncio
from wilga_tts_server.config import Settings
from wilga_tts_server.synthesis import Engine

async def first_chunk():
    engine = Engine(Settings.from_env())
    engine.load()
    return await anext(engine.synthesize("Hello.", "james", response_format="pcm"))

print(len(asyncio.run(first_chunk())))
"""
    env = isolated_env(HF_HUB_OFFLINE="1", LANGUAGES="en")
    result = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr
    assert int(result.stdout) > 0


@pytest.fixture(scope="module")
def client():
    engine = Engine(Settings.from_env(isolated_env(LANGUAGES="pl,en", API_KEY="test-key")))
    with TestClient(create_app(engine), headers={"Authorization": "Bearer test-key"}) as client:
        yield client


def seconds_of_audio(data):
    """Decode any format with ffmpeg; the length of the result in seconds."""
    pcm = subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-i",
            "pipe:0",
            "-f",
            "s16le",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-",
        ],
        input=data,
        capture_output=True,
        check=True,
    ).stdout
    return len(pcm) / 2 / RATE


@pytest.mark.parametrize(
    ("voice", "text", "response_format", "media_type"),
    [
        ("dorota", "Dzień dobry! Jak się masz?", "wav", "audio/wav"),
        ("emma", "Good morning! How are you?", "mp3", "audio/mpeg"),
        ("kuba", "Dzień dobry! Jak się masz?", "opus", "audio/ogg"),
    ],
)
def test_api_speaks_every_format(client, voice, text, response_format, media_type):
    body = {"model": "tts-1", "voice": voice, "input": text, "response_format": response_format}
    response = client.post("/v1/audio/speech", json=body)
    assert response.status_code == 200
    assert response.headers["content-type"] == media_type
    assert 0.5 < seconds_of_audio(response.content) < 5


def test_api_rejects_aac(client):
    body = {"model": "tts-1", "voice": "alloy", "input": "Hello.", "response_format": "aac"}
    assert client.post("/v1/audio/speech", json=body).status_code == 400

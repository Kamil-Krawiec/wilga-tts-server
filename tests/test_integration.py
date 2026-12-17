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

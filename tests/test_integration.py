"""Integration tests with the real Wilga models.

The first run downloads the models (about 24 MB per language) into the Hugging Face cache, or
into DATA_DIR if set. Select with `pytest -m integration`, skip with `-m "not integration"`.
"""

import asyncio
import base64
import io
import json
import os
import subprocess
import sys
import wave

import httpx2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from wilga_tts_server import sounds
from wilga_tts_server.api import create_app
from wilga_tts_server.config import Settings
from wilga_tts_server.synthesis import Engine, Line, pcm16

pytestmark = pytest.mark.integration

RATE = 24000
# Our settings other than DATA_DIR (the model cache) come from the test, never the caller's shell.
SETTINGS = (
    "LANGUAGES",
    "DEFAULT_VOICE",
    "WILGA_THREADS",
    "DEFAULT_SPEED",
    "MAX_CONCURRENT_SYNTHESIS",
    "MAX_QUEUE",
    "MAX_INPUT_CHARS",
    "MAX_DIALOGUE_CHARS",
    "API_KEY",
    "PORT",
    "OUTPUT_DIR",
    "OUTPUT_HOST_DIR",
    "OUTPUT_RETENTION_HOURS",
    "MCP_AUDIO_MODE",
    "VOICE_ALIASES",
    "ALLOWED_ORIGINS",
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
    assert engine.default_voice == "marta"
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


def raw_and_trimmed(engine, text, voice):
    """Wilga's own audio for one sentence at the default speed, and ours (16-bit, trimmed)."""
    model = engine._models[engine.voices[voice]]
    raw = model.speak(text, voice=voice, speed=1.1, sentence_gap=0.15)
    [pcm] = synthesize(engine, text, voice, response_format="pcm")
    return raw, np.frombuffer(pcm, dtype="<i2") / 32767


@pytest.mark.parametrize(("voice", "text"), [("dorota", "Dzień dobry."), ("emma", "Good morning.")])
def test_wilga_padding_is_trimmed(engine, voice, text):
    raw, trimmed = raw_and_trimmed(engine, text, voice)
    assert len(trimmed) <= len(raw) - 0.1 * RATE  # Wilga pads with about 0.2 s at each end


@pytest.mark.parametrize(("voice", "text"), [("emma", "Safe."), ("tomasz", "Szef.")])
def test_quiet_final_consonant_is_kept(engine, voice, text):
    # The final /f/ is 0.1 to 0.15 s long at about -50 dBFS, after a vowel at about -17 dBFS.
    raw, trimmed = raw_and_trimmed(engine, text, voice)
    after_vowel = len(trimmed) - 1 - np.flatnonzero(np.abs(trimmed) > 10 ** (-30 / 20))[-1]
    assert after_vowel > 0.12 * RATE


@pytest.mark.parametrize(
    ("voice", "text", "skipped"),
    [
        ("dorota", "Gotowe 🙂, 2 + 2 = 4, 50% i 10 €. 中文 → koniec.", ["→", "中", "文", "🙂"]),
        ("emma", "Done 🎉, 2 + 2 = 4.", ["=", "🎉"]),  # English does not read `=`
        ("dorota", "Zażółć gęślą jaźń.", []),
        ("dorota", "Gotowe🎉 i Gotowe中文.", ["中", "文", "🎉"]),  # attached to a read word
    ],
)
def test_skipped_names_only_characters_left_out(engine, voice, text, skipped):
    assert engine.skipped(text, voice) == skipped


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


def test_api_model_id_without_voice_speaks_the_default_voice(client):
    body = {"model": "wilga", "input": "Dzień dobry.", "response_format": "wav"}
    response = client.post("/v1/audio/speech", json=body)
    assert response.status_code == 200
    assert 0.3 < seconds_of_audio(response.content) < 5


def test_api_rejects_aac(client):
    body = {"model": "tts-1", "voice": "alloy", "input": "Hello.", "response_format": "aac"}
    assert client.post("/v1/audio/speech", json=body).status_code == 400


def test_dialogue_mixes_languages_with_pauses_where_the_cues_say(engine):
    lines = [
        Line("dorota", "Dzień dobry. Dziś mówimy o głosach."),
        Line("james", "Hello from the other side.", 1200),
        Line("tomasz", "Dziękuję, do usłyszenia!"),
    ]
    result = asyncio.run(engine.dialogue(lines, pause_ms=700))
    with wave.open(io.BytesIO(result.audio)) as f:
        assert f.getframerate() == RATE
        audio = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2")
    assert len(audio) / RATE == pytest.approx(result.seconds)
    cues = result.cues
    assert [cue.voice for cue in cues] == ["dorota", "dorota", "james", "tomasz"]
    assert result.line_starts == [cues[0].start, cues[2].start, cues[3].start]
    for cue in cues:  # every cue has speech
        assert np.abs(audio[round(cue.start * RATE) : round(cue.end * RATE)]).max() > 1000
    for before, after, pause in [(cues[1], cues[2], 0.7), (cues[2], cues[3], 1.2)]:
        assert after.start - before.end == pytest.approx(pause, abs=1 / RATE)
        assert not audio[round(before.end * RATE) : round(after.start * RATE)].any()  # silence
    assert cues[-1].end == pytest.approx(result.seconds)  # no pause after the last line


def test_mcp_speak_saves_and_returns_audio(tmp_path):
    env = isolated_env(LANGUAGES="pl,en", API_KEY="test-key", MCP_AUDIO_MODE="both")
    app = create_app(Engine(Settings.from_env({**env, "OUTPUT_DIR": str(tmp_path)})))

    async def scenario():
        async with app.router.lifespan_context(app):
            http = httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                headers={"Authorization": "Bearer test-key"},
            )
            url = "http://test/mcp"
            async with http, Client(streamable_http_client(url, http_client=http)) as client:
                voices = await client.call_tool("list_voices", {})
                spoken = await client.call_tool(
                    "speak", {"text": "Dzień dobry! Jak się masz?", "voice": "jerzy"}
                )
                return voices, spoken

    voices, spoken = asyncio.run(scenario())
    assert len(voices.structured_content["voices"]) == 10
    assert not spoken.is_error
    text, audio = spoken.content
    info = json.loads(text.text)
    assert (info["voice"], info["format"]) == ("jerzy", "wav")
    data = (tmp_path / info["path"]).read_bytes()
    assert base64.b64decode(audio.data) == data
    with wave.open(io.BytesIO(data)) as f:  # a saved wav has its real length in the header
        assert f.getframerate() == RATE
        assert f.getnframes() / RATE == pytest.approx(info["duration_seconds"], abs=0.01)
    assert 0.5 < info["duration_seconds"] < 5


def median_f0(pcm):
    """Median pitch in Hz of the voiced 40 ms frames, by autocorrelation."""
    x = np.frombuffer(pcm, dtype="<i2") / 32767
    size, low, high = RATE // 25, RATE // 400, RATE // 100
    pitches = []
    for start in range(0, len(x) - size, size // 4):
        frame = x[start : start + size] - x[start : start + size].mean()
        if np.sqrt(np.mean(frame**2)) < 0.02:
            continue
        power = np.fft.irfft(np.abs(np.fft.rfft(frame, 2 * size)) ** 2)[:size]
        lag = low + int(np.argmax(power[low:high]))
        if power[lag] > 0.5 * power[0]:
            pitches.append(RATE / lag)
    return float(np.median(pitches))


@pytest.mark.parametrize("speed", [1.2, 1.35])
def test_speed_changes_tempo_not_pitch(engine, speed):
    text = "Sprawdziłam logi i znalazłam przyczynę, to był zwykły przecinek w konfiguracji."
    [normal] = synthesize(engine, text, "nela", response_format="pcm", speed=1.0)
    [fast] = synthesize(engine, text, "nela", response_format="pcm", speed=speed)
    assert len(normal) / len(fast) == pytest.approx(speed, rel=0.1)
    # a resampled recording would be `speed` times higher
    assert median_f0(fast) == pytest.approx(median_f0(normal), rel=0.07)


def test_tags_put_sounds_between_unchanged_speech(engine):
    def pcm(text, **options):
        return b"".join(synthesize(engine, text, "nela", response_format="pcm", **options))

    first, second = pcm("Wszystko działa."), pcm("Możemy wdrażać.")
    tagged = pcm("Wszystko działa. [śmiech] Możemy wdrażać.")
    [clip] = [c for c in map(pcm16, sounds.takes("smiech")) if c in tagged]
    pause = bytes(6720 * 2)
    before, after = tagged.split(clip)
    assert before.endswith(pause) and after.startswith(pause)
    # Wilga's samples differ a little from run to run, its lengths do not. The edge next to the
    # sound may be up to 50 ms shorter.
    for part, alone in ((before[: -len(pause)], first), (after[len(pause) :], second)):
        assert len(alone) - RATE // 20 * 2 <= len(part) <= len(alone)


@pytest.mark.parametrize(("voice", "speed"), [("nela", 1.35), ("marta", 1.1)])
def test_voices_have_their_default_speed(engine, voice, speed):
    text = "Sprawdziłam logi i znalazłam przyczynę, to był zwykły przecinek w konfiguracji."
    [default] = synthesize(engine, text, voice, response_format="pcm")
    [chosen] = synthesize(engine, text, voice, response_format="pcm", speed=speed)
    # Wilga's lengths are the same from run to run, give or take a trimmed frame.
    assert len(default) == pytest.approx(len(chosen), rel=0.01)

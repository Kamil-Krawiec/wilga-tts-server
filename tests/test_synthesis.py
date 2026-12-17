"""Unit tests for synthesis.py with a stubbed Wilga model."""

import asyncio
import io
import struct
import threading
import time
import wave

import numpy as np
import pytest
import wilga

from wilga_tts_server import synthesis
from wilga_tts_server.config import ConfigError, Settings
from wilga_tts_server.synthesis import Engine, InvalidInput, QueueFull, UnknownVoice

RATE = 24000
VOICES = {"pl": ("dorota", "marta"), "en": ("emma",)}


class StubModel:
    """Returns 0.1 s of a constant tone per sentence and records what it was asked."""

    def __init__(self, language, delay=0.0):
        self.language = language
        self.voices = VOICES[language]
        self.default_voice = self.voices[0]
        self.sample_rate = RATE
        self.delay = delay
        self.calls = []
        self.running = 0
        self.max_running = 0
        self._lock = threading.Lock()

    def speak(self, text, voice=None, **options):
        with self._lock:
            self.running += 1
            self.max_running = max(self.max_running, self.running)
        try:
            time.sleep(self.delay)
            self.calls.append((text, voice, options))
            if text.startswith("!"):
                raise wilga.NothingToPronounce("nothing")
            if text.startswith("Long"):
                raise ValueError(f"one word is too long to speak: {text!r}")
            return np.full(RATE // 10, 0.5, dtype=np.float32)
        finally:
            with self._lock:
                self.running -= 1


def make_engine(delay=0.0, **settings):
    models = {}

    def load(language, _settings):
        models[language] = StubModel(language, delay)
        return models[language]

    engine = Engine(Settings(wilga_threads=1, **settings), load_model=load)
    engine.load()
    return engine, models


async def collect(stream):
    return [chunk async for chunk in stream]


def run(coro):
    return asyncio.run(coro)


# Encoding


def test_pcm16_scales_and_clips():
    audio = np.array([0.0, 0.5, -0.5, 1.0, -1.0, 2.0, -2.0], dtype=np.float32)
    samples = struct.unpack("<7h", synthesis.pcm16(audio))
    assert samples == (0, 16384, -16384, 32767, -32767, 32767, -32767)


def test_wav_header_with_size_is_a_valid_wav():
    data = synthesis.pcm16(np.zeros(100, dtype=np.float32))
    with wave.open(io.BytesIO(synthesis.wav_header(RATE, len(data)) + data)) as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, RATE)
        assert f.getnframes() == 100


def test_streaming_wav_header_has_unknown_length():
    header = synthesis.wav_header(RATE)
    assert len(header) == 44
    assert struct.unpack_from("<I", header, 4)[0] == 0xFFFFFFFF
    assert struct.unpack_from("<I", header, 40)[0] == 0xFFFFFFFF


# Loading


def test_load_warms_up_and_lists_voices():
    engine, models = make_engine()
    assert engine.ready
    assert engine.voices == {"dorota": "pl", "marta": "pl", "emma": "en"}
    assert engine.default_voice == "dorota"
    assert engine.sample_rate == RATE
    assert [call[0] for call in models["pl"].calls] == [synthesis.WARM_UP["pl"]]
    assert [call[0] for call in models["en"].calls] == [synthesis.WARM_UP["en"]]


def test_default_voice_follows_first_language():
    engine, _ = make_engine(languages=("en", "pl"))
    assert engine.default_voice == "emma"


def test_default_voice_must_be_loaded():
    with pytest.raises(ConfigError, match="DEFAULT_VOICE"):
        make_engine(languages=("pl",), default_voice="emma")


def test_load_wilga_passes_data_dir_and_threads(monkeypatch, tmp_path):
    import huggingface_hub

    downloads, opened = [], []

    def download(repo_id, filename, cache_dir=None):
        downloads.append((repo_id, filename, cache_dir))
        return f"{cache_dir}/snapshot/{filename}"

    monkeypatch.setattr(huggingface_hub, "hf_hub_download", download)
    monkeypatch.setattr(wilga, "Wilga", lambda *args, **kwargs: opened.append((args, kwargs)))
    synthesis.load_wilga("en", Settings(data_dir=tmp_path, wilga_threads=3))
    assert downloads == [
        (wilga.REPO_ID, "en/model.onnx", str(tmp_path)),
        (wilga.REPO_ID, "en/config.json", str(tmp_path)),
    ]
    assert opened == [(("en",), {"model_dir": f"{tmp_path}/snapshot/en", "threads": 3})]


def test_close_makes_engine_not_ready():
    engine, _ = make_engine()
    engine.close()
    assert not engine.ready
    with pytest.raises(RuntimeError, match="not loaded"):
        engine.synthesize("Hello.")


def test_not_ready_before_load():
    engine = Engine(Settings(), load_model=lambda *_: pytest.fail("loaded"))
    assert not engine.ready
    with pytest.raises(RuntimeError):
        engine.synthesize("Hello.")


# Synthesis


def test_one_chunk_per_sentence_with_wav_header_first():
    engine, models = make_engine()
    chunks = run(collect(engine.synthesize("Dzień dobry. Jak się masz? Dobrze!")))
    assert len(chunks) == 3
    assert chunks[0][:4] == b"RIFF"
    assert len(chunks[0]) == 44 + RATE // 10 * 2
    assert all(len(chunk) == RATE // 10 * 2 for chunk in chunks[1:])
    spoken = [call[0] for call in models["pl"].calls[1:]]
    assert spoken == ["Dzień dobry.", "Jak się masz?", "Dobrze!"]


def test_pcm_has_no_header():
    engine, _ = make_engine()
    chunks = run(collect(engine.synthesize("Dzień dobry.", response_format="pcm")))
    assert chunks == [synthesis.pcm16(np.full(RATE // 10, 0.5, dtype=np.float32))]


def test_voice_picks_model_and_options_pass_through():
    engine, models = make_engine()
    run(collect(engine.synthesize("Hello.", "emma", speed=2, pitch_shift=0.1, pitch_range=0.5)))
    text, voice, options = models["en"].calls[-1]
    assert (text, voice) == ("Hello.", "emma")
    assert options == {"speed": 2.0, "pitch_shift": 0.1, "pitch_range": 0.5, "sentence_gap": 0.0}


def test_sentence_gap_adds_silence_between_sentences():
    engine, _ = make_engine()
    chunks = run(collect(engine.synthesize("Raz. Dwa.", response_format="pcm", sentence_gap=0.5)))
    assert len(chunks[0]) == RATE // 10 * 2
    assert len(chunks[1]) == (RATE // 2 + RATE // 10) * 2
    assert chunks[1][: RATE // 2 * 2] == bytes(RATE // 2 * 2)


def test_unpronounceable_sentence_is_skipped():
    engine, _ = make_engine()
    chunks = run(collect(engine.synthesize("!Nic. Coś.")))
    assert len(chunks) == 1 and chunks[0][:4] == b"RIFF"


def test_nothing_pronounceable_at_all_is_invalid():
    engine, _ = make_engine()
    with pytest.raises(InvalidInput):
        run(collect(engine.synthesize("!Nic.")))


def test_word_too_long_is_invalid_without_echoing_text():
    engine, _ = make_engine()
    with pytest.raises(InvalidInput) as error:
        run(collect(engine.synthesize("Longsecretword.")))
    assert "secret" not in str(error.value)


def test_unknown_voice():
    engine, _ = make_engine()
    with pytest.raises(UnknownVoice):
        engine.synthesize("Hello.", "alloy")


@pytest.mark.parametrize(
    ("text", "options"),
    [
        ("", {}),
        ("  ...  ", {}),
        ("x" * 4097, {}),
        ("Hello.", {"response_format": "mp3"}),
        ("Hello.", {"speed": 0.2}),
        ("Hello.", {"speed": 4.5}),
        ("Hello.", {"speed": float("nan")}),
        ("Hello.", {"speed": "fast"}),
        ("Hello.", {"speed": True}),
        ("Hello.", {"sentence_gap": True}),
        ("Hello.", {"pitch_shift": 1.5}),
        ("Hello.", {"pitch_range": -0.1}),
        ("Hello.", {"sentence_gap": 6}),
    ],
)
def test_invalid_input_is_rejected_eagerly(text, options):
    engine, models = make_engine()
    with pytest.raises(InvalidInput):
        engine.synthesize(text, **options)
    assert len(models["pl"].calls) == 1  # only the warm-up


def test_input_limit_is_inclusive():
    engine, _ = make_engine(max_input_chars=10)
    assert run(collect(engine.synthesize("Raz dwa 3.")))


# Concurrency and queue


def test_queue_full_on_first_chunk_and_slots_are_released():
    engine, _ = make_engine(max_queue=1)

    async def scenario():
        first = engine.synthesize("Raz. Dwa.")
        await anext(first)  # holds the only slot
        second = engine.synthesize("Trzy.")  # validation still passes
        with pytest.raises(QueueFull):
            await anext(second)
        await first.aclose()  # e.g. client disconnected
        assert await collect(engine.synthesize("Cztery."))  # slot is free again

    run(scenario())


def test_slot_released_after_error():
    engine, _ = make_engine(max_queue=1)

    async def scenario():
        with pytest.raises(InvalidInput):
            await collect(engine.synthesize("!Nic."))
        assert await collect(engine.synthesize("Raz."))

    run(scenario())


def test_requests_interleave_sentence_by_sentence():
    engine, _ = make_engine(delay=0.02)
    finished = []

    async def request(name, text):
        await collect(engine.synthesize(text))
        finished.append(name)

    async def scenario():
        long = asyncio.create_task(request("long", "Raz. Dwa. Trzy. Cztery. Pięć. Sześć."))
        await asyncio.sleep(0.01)  # the long request is inside its first sentence
        await request("short", "Siedem.")
        await long

    run(scenario())
    assert finished == ["short", "long"]


@pytest.mark.parametrize("limit", [1, 2])
def test_concurrent_inference_is_bounded(limit):
    engine, models = make_engine(delay=0.01, max_concurrent_synthesis=limit)

    async def scenario():
        texts = ["Raz. Dwa. Trzy."] * 4
        await asyncio.gather(*(collect(engine.synthesize(text)) for text in texts))

    run(scenario())
    assert models["pl"].max_running == limit


def test_cancelled_request_does_not_exceed_bound():
    engine, models = make_engine(delay=0.05)

    async def scenario():
        victim = asyncio.create_task(collect(engine.synthesize("Raz.")))
        await asyncio.sleep(0.01)  # victim's sentence is running in the executor
        victim.cancel()
        await collect(engine.synthesize("Dwa."))

    run(scenario())
    assert models["pl"].max_running == 1


def test_engine_survives_several_event_loops():
    """One loaded engine, used by several asyncio.run() calls with contention (tests, bench)."""
    engine, _ = make_engine(delay=0.01)

    async def two_at_once():
        await asyncio.gather(*(collect(engine.synthesize("Raz. Dwa.")) for _ in range(2)))

    run(two_at_once())
    run(two_at_once())

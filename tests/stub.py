"""A stubbed Wilga model and an engine built on it, shared by the unit tests."""

import threading
import time

import numpy as np
import wilga

from wilga_tts_server.config import Settings
from wilga_tts_server.synthesis import Engine

RATE = 24000
GAP = RATE * 15 // 100  # samples of the default silence between two sentences
VOICES = {"pl": ("dorota", "marta"), "en": ("emma",)}


class StubFrontend:
    """Reads words with an ASCII letter or digit; writes `+` out, like Wilga's normalizer."""

    def normalize(self, text):
        return text.replace("+", "plus")

    def phonemize(self, text):
        if not any(char.isascii() and char.isalnum() for char in text):
            raise wilga.NothingToPronounce("nothing")
        return text


# Like Wilga, a sentence with "~" in it is padded: 0.2 s of quiet (-66 dBFS) before its 0.1 s
# of tone and 0.25 s after, below the trimming threshold, so 0.02 s of it is left on each side.
PADDED = np.concatenate(
    [np.full(RATE // 5, 0.0005), np.full(RATE // 10, 0.5), np.full(RATE // 4, -0.0005)]
).astype(np.float32)
PADDED_TRIMMED = RATE // 10 + 2 * (RATE // 50)  # samples left of PADDED after trimming


class StubModel:
    """Returns 0.1 s of a constant tone per sentence and records what it was asked."""

    def __init__(self, language, delay=0.0):
        self.language = language
        self.voices = VOICES[language]
        self.default_voice = self.voices[0]
        self.sample_rate = RATE
        self.frontend = StubFrontend()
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
            if "~" in text:
                return PADDED
            return np.full(RATE // 10, 0.5, dtype=np.float32)
        finally:
            with self._lock:
                self.running -= 1


def make_engine(delay=0.0, load=True, **settings):
    models = {}

    def load_model(language, _settings):
        models[language] = StubModel(language, delay)
        return models[language]

    engine = Engine(Settings(wilga_threads=1, **settings), load_model=load_model)
    if load:
        engine.load()
    return engine, models

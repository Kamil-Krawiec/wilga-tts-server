"""Speech synthesis: the only module that touches Wilga.

`Engine.load()` loads one model per configured language and warms each up. `Engine.synthesize()`
splits text into sentences and synthesizes them one at a time, each under a semaphore, so
concurrent requests take turns sentence by sentence. Each sentence loses most of the silence
Wilga pads it with (`trim()`), and sentences are joined with a short gap of our own. A bounded
number of requests may be in progress at once; one more raises `QueueFull`. `mp3` and `opus`
are encoded by an ffmpeg process fed through a pipe, so they stream too. `Engine.dialogue()`
joins lines in several voices into one file, with a subtitle cue per sentence (`srt()`). Tags
such as `[śmiech]` become short recorded sounds for the voice nela (`sounds.py`), with their own
pauses in place of the gap; other voices leave them out.
"""

import asyncio
import contextlib
import functools
import math
import os
import struct
import unicodedata
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple, Protocol

import anyio
import numpy as np
import wilga

from wilga_tts_server import sounds
from wilga_tts_server.config import SPEED, ConfigError, Settings

FORMATS = ("wav", "pcm", "mp3", "opus")
MEDIA_TYPES = {"wav": "audio/wav", "pcm": "audio/pcm", "mp3": "audio/mpeg", "opus": "audio/ogg"}
# ffmpeg output options per encoded format; the input is our 16-bit mono PCM on stdin.
# mp3 has a constant bitrate: written to a pipe, a variable one gets no header with the length,
# and players would guess the length (and seek) from the first frames' bitrate.
FFMPEG_OUTPUT = {
    "mp3": ("-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3"),
    "opus": ("-c:a", "libopus", "-b:a", "32k", "-page_duration", "100000", "-f", "ogg"),
}
SAMPLE_WIDTH = 2  # bytes per sample: 16-bit signed little-endian mono
DIALOGUE_FORMATS = ("wav", "mp3", "opus")  # a file to keep with its subtitles; no raw pcm

# Inclusive bounds for the tuning parameters (SPEED is in config). Wilga does not check them.
# These are the ranges tried with both models (finite audio for every tested point); wider ones
# are unconfirmed.
PITCH_SHIFT = (-1.0, 1.0)
PITCH_RANGE = (0.0, 2.0)
SENTENCE_GAP = (0.0, 5.0)  # seconds; also bounds the silence we allocate
PAUSE_MS = (0.0, 5000.0)  # silence after a dialogue line, bounded like SENTENCE_GAP
DEFAULT_SENTENCE_GAP = 0.15  # seconds between the sentences of one text or dialogue line
DEFAULT_PAUSE_MS = 300.0  # between dialogue lines
# Wilga starts and ends every sentence with up to about 0.25 s of silence, which made sentence
# boundaries drag. `trim()` cuts it down to SILENCE_MARGIN around the 10 ms frames (SILENCE_FRAME)
# whose RMS is above SILENCE_THRESHOLD. Wilga's padding is quieter than -60 dBFS, while quiet
# consonants (a final /f/, /s/ or /h/) sit at about -45 to -55 dBFS. A sample-peak threshold of
# -30 dBFS cut those; on 446 sentences in all ten voices this one removed nothing above -58 dBFS.
SILENCE_THRESHOLD = 10 ** (-60 / 20)  # RMS of a frame
SILENCE_FRAME = 0.01  # seconds
SILENCE_MARGIN = 0.02  # seconds
# Where speech meets a recorded sound (`sounds.py`), that edge is cut a little closer, so the
# pause heard there is the one the sound was made for. Other edges keep SILENCE_THRESHOLD.
SOUND_SILENCE_THRESHOLD = 10 ** (-55 / 20)
# Audio of one dialogue, pauses included. The character limits do not bound it: speed 0.25 or
# many short lines with long pauses make much more. One hour is 173 MB of PCM held in memory,
# far below the 4 GiB a WAV header can describe, and above 20,000 characters read at speed 0.5.
MAX_DIALOGUE_SECONDS = 3600.0

WARM_UP = {"pl": "Dzień dobry.", "en": "Good morning."}
# The voice of a language when DEFAULT_VOICE is not set (the first of LANGUAGES decides).
DEFAULT_VOICES = {"pl": "marta", "en": "emma"}


class InvalidInput(ValueError):
    """The request cannot be synthesized as given (the API maps this to 400)."""


class UnknownVoice(LookupError):
    """No loaded model has this voice (the API maps this to 404)."""


class QueueFull(RuntimeError):
    """Too many requests in progress (the API maps this to 503 with Retry-After)."""


class Line(NamedTuple):
    """One line of a dialogue; `pause_after_ms` None means the dialogue's default pause."""

    voice: str
    text: str
    pause_after_ms: float | None = None


class Cue(NamedTuple):
    """A subtitle: one sentence and when it is heard, in seconds from the start."""

    start: float
    end: float
    voice: str
    text: str


class Dialogue(NamedTuple):
    audio: bytes | bytearray  # the whole file in the requested format
    seconds: float
    line_starts: list[float]  # seconds, one per line
    cues: list[Cue]


def srt(cues: Sequence[Cue]) -> str:
    """SubRip subtitles, one numbered cue per sentence, labelled with its voice."""

    def time(seconds: float) -> str:
        minutes, millis = divmod(round(seconds * 1000), 60000)
        return f"{minutes // 60:02}:{minutes % 60:02}:{millis // 1000:02},{millis % 1000:03}"

    return "\n".join(
        f"{number}\n{time(cue.start)} --> {time(cue.end)}\n[{cue.voice}] {cue.text}\n"
        for number, cue in enumerate(cues, 1)
    )


@functools.lru_cache(maxsize=4096)
def readable(frontend: wilga.Frontend, char: str) -> bool:
    """Whether the frontend gives `char` on its own any sound."""
    try:
        frontend.phonemize(frontend.normalize(char))
    except wilga.NothingToPronounce:
        return False
    return True


class Model(Protocol):
    """The part of `wilga.Wilga` this module uses; unit tests pass a stub."""

    language: str
    frontend: wilga.Frontend  # normalize() writes numbers and symbols out; phonemize()
    voices: tuple[str, ...]
    sample_rate: int

    def speak(
        self,
        text: str,
        voice: str | None = None,
        speed: float = 1.0,
        pitch_shift: float = 0.0,
        pitch_range: float = 1.0,
        sentence_gap: float = 0.0,
    ) -> np.ndarray: ...


def load_wilga(language: str, settings: Settings) -> Model:
    """Download (or find in the cache) and open the Wilga model for `language`.

    We fetch the files ourselves only to honour DATA_DIR; Wilga's own download has no cache
    directory argument. HF_HUB_OFFLINE=1 makes this use the cache only.
    """
    from huggingface_hub import hf_hub_download

    cache_dir = str(settings.data_dir) if settings.data_dir else None
    model = hf_hub_download(wilga.REPO_ID, f"{language}/model.onnx", cache_dir=cache_dir)
    hf_hub_download(wilga.REPO_ID, f"{language}/config.json", cache_dir=cache_dir)
    return wilga.Wilga(language, model_dir=os.path.dirname(model), threads=settings.wilga_threads)


def trim(
    audio: np.ndarray,
    sample_rate: int,
    start_threshold: float = SILENCE_THRESHOLD,
    end_threshold: float = SILENCE_THRESHOLD,
) -> np.ndarray:
    """`audio` without leading and trailing silence, keeping SILENCE_MARGIN around the sound.

    Each edge has its own RMS threshold. An edge with no frame above its threshold is left
    whole: the audio is too quiet to tell silence from speech.
    """
    frame = round(SILENCE_FRAME * sample_rate)
    count = len(audio) // frame  # a last partial frame is covered by the margin
    power = np.mean(np.square(audio[: count * frame].reshape(count, frame)), axis=1)
    margin = round(SILENCE_MARGIN * sample_rate)
    start, end = 0, len(audio)
    if (loud := np.flatnonzero(power > start_threshold**2)).size:
        start = max(loud[0] * frame - margin, 0)
    if (loud := np.flatnonzero(power > end_threshold**2)).size:
        end = (loud[-1] + 1) * frame + margin
    return audio if (start, end) == (0, len(audio)) else audio[start:end]


def pcm16(audio: np.ndarray) -> bytes:
    """Float samples in [-1, 1] -> 16-bit signed little-endian PCM (as wilga.write_wav does)."""
    return (np.clip(audio, -1.0, 1.0) * 32767).round().astype("<i2").tobytes()


def wav_header(sample_rate: int, data_size: int | None = None) -> bytes:
    """A 44-byte header for 16-bit mono PCM.

    Without `data_size` (streaming, length unknown) both sizes are 0xFFFFFFFF, which players
    and ffmpeg read as "until the end of the stream".
    """
    riff_size = 0xFFFFFFFF if data_size is None else 36 + data_size
    data_size = 0xFFFFFFFF if data_size is None else data_size
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        riff_size,
        b"WAVE",
        b"fmt ",
        16,  # fmt chunk size
        1,  # PCM
        1,  # mono
        sample_rate,
        sample_rate * SAMPLE_WIDTH,  # byte rate
        SAMPLE_WIDTH,  # block align
        8 * SAMPLE_WIDTH,  # bits per sample
        b"data",
        data_size,
    )


def _check_format(response_format: str) -> None:
    if response_format not in FORMATS:
        raise InvalidInput(f"response_format must be one of {', '.join(FORMATS)}")


def _check_range(name: str, value: float, bounds: tuple[float, float]) -> float:
    low, high = bounds
    if isinstance(value, bool):  # a bool is an int, so float(True) would pass as 1.0
        raise InvalidInput(f"{name} must be a number")
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise InvalidInput(f"{name} must be a number") from None
    if not math.isfinite(value) or not low <= value <= high:
        raise InvalidInput(f"{name} must be between {low:g} and {high:g}")
    return value


class Engine:
    def __init__(
        self,
        settings: Settings,
        load_model: Callable[[str, Settings], Model] = load_wilga,
    ) -> None:
        self.settings = settings
        self._load_model = load_model
        self._models: dict[str, Model] = {}  # language -> model
        self._voices: dict[str, str] = {}  # voice -> language
        self.default_voice = ""
        self.sample_rate = 0
        # Created per event loop (see `_turn`): an asyncio.Semaphore binds to the first loop
        # that waits on it, and one loaded engine may outlive a loop (tests, benchmarks).
        self._semaphore: asyncio.Semaphore | None = None
        self._semaphore_loop: asyncio.AbstractEventLoop | None = None
        # Inference runs only on these threads. Sized like the semaphore, so a request cancelled
        # mid-sentence (which releases the semaphore while its sentence still runs) cannot push
        # the number of concurrent inferences over the limit. Thread safety of a shared Wilga
        # model is unconfirmed, so this bound matters.
        self._executor = ThreadPoolExecutor(
            settings.max_concurrent_synthesis, thread_name_prefix="wilga"
        )
        self._in_progress = 0

    @property
    def ready(self) -> bool:
        return bool(self._models)

    @property
    def voices(self) -> dict[str, str]:
        """Voice name -> language, in model order."""
        return dict(self._voices)

    def load(self) -> None:
        """Load and warm up every configured language. Blocking; call once at startup."""
        models, voices = {}, {}
        for language in self.settings.languages:
            model = self._load_model(language, self.settings)
            model.speak(WARM_UP[language])
            models[language] = model
            voices.update(dict.fromkeys(model.voices, language))
        rates = {model.sample_rate for model in models.values()}
        if len(rates) != 1:
            raise RuntimeError(f"models disagree on the sample rate: {sorted(rates)}")
        default = self.settings.default_voice or DEFAULT_VOICES[self.settings.languages[0]]
        if default not in voices:
            raise ConfigError(
                f"DEFAULT_VOICE {default!r} is not a voice of LANGUAGES; "
                f"choose from {', '.join(voices)}"
            )
        for name, target in self.settings.voice_aliases.items():
            if target not in voices:
                raise ConfigError(
                    f"VOICE_ALIASES: {name}={target}: {target!r} is not a voice of LANGUAGES; "
                    f"choose from {', '.join(voices)}"
                )
        rate = rates.pop()
        if sounds.VOICE in voices:
            if rate != sounds.SAMPLE_RATE:
                raise RuntimeError(f"the sounds are {sounds.SAMPLE_RATE} Hz, the model {rate} Hz")
            for stem in sounds.TAGS.values():
                sounds.takes(stem)  # a broken install fails at startup, not mid-stream
        self._voices, self.default_voice, self.sample_rate = voices, default, rate
        self._models = models  # last: `ready` turns true only when everything is set

    def close(self) -> None:
        self._models = {}  # not ready any more; streams in progress keep their own model
        self._executor.shutdown(wait=False, cancel_futures=True)

    def synthesize(
        self,
        text: str,
        voice: str | None = None,
        *,
        response_format: str = "wav",
        speed: float | None = None,
        pitch_shift: float = 0.0,
        pitch_range: float = 1.0,
        sentence_gap: float = DEFAULT_SENTENCE_GAP,
        sound_seed: int | None = None,
    ) -> AsyncIterator[bytes]:
        """Audio for `text`, one chunk per sentence; `speed` None means the default of the voice
        (`Settings.speed_for`).

        Arguments are checked here, eagerly (`InvalidInput`, `UnknownVoice`). Admission happens
        when the first chunk is awaited (`QueueFull`), so a caller that awaits it before sending
        response headers can still turn every error into a status code. A `wav` stream starts
        with a header of unknown length (see `wav_header`). `sound_seed` repeats the choice of
        takes for the tags of `sounds.py`.
        """
        if not self.ready:
            raise RuntimeError("models are not loaded yet")
        voice = voice or self.default_voice
        if voice not in self._voices:
            raise UnknownVoice(f"unknown voice {voice!r}; choose from {', '.join(self._voices)}")
        _check_format(response_format)
        if len(text) > self.settings.max_input_chars:
            raise InvalidInput(f"input is longer than {self.settings.max_input_chars} characters")
        options = {
            "speed": self._speed(speed, voice),
            "pitch_shift": _check_range("pitch_shift", pitch_shift, PITCH_SHIFT),
            "pitch_range": _check_range("pitch_range", pitch_range, PITCH_RANGE),
            "sentence_gap": _check_range("sentence_gap", sentence_gap, SENTENCE_GAP),
        }
        model = self._models[self._voices[voice]]
        parts = self._parts(model, voice, text, sounds.Picker(sound_seed))
        if not parts:
            raise InvalidInput(f"input has nothing to pronounce{self._no_sounds(voice, text)}")
        header = wav_header(self.sample_rate) if response_format == "wav" else b""
        stream = self._stream(model, voice, parts, options, header)
        if response_format in FFMPEG_OUTPUT:
            return _encode(stream, self.sample_rate, FFMPEG_OUTPUT[response_format])
        return stream

    async def render(
        self, text: str, voice: str | None = None, *, response_format: str = "wav", **options
    ) -> tuple[bytes, float]:
        """The whole audio as one file, and its length in seconds; for callers that cannot stream.

        Takes the arguments of `synthesize` and raises the same errors. Unlike the stream, `wav`
        has a header with the real sizes. `mp3` and `opus` are encoded once synthesis is done,
        so the length is that of the synthesized audio.
        """
        _check_format(response_format)
        stream = self.synthesize(text, voice, response_format="pcm", **options)
        async with contextlib.aclosing(stream):
            pcm = b"".join([chunk async for chunk in stream])
        seconds = len(pcm) / SAMPLE_WIDTH / self.sample_rate
        return await self._file(pcm, response_format), seconds

    async def dialogue(
        self,
        lines: Sequence[Line],
        *,
        pause_ms: float = DEFAULT_PAUSE_MS,
        speed: float | None = None,
        response_format: str = "wav",
        on_line: Callable[[int, int], Awaitable[None]] | None = None,
        sound_seed: int | None = None,
    ) -> Dialogue:
        """Lines in several voices, one after another with a pause between, as one file.

        The sentences of a line are DEFAULT_SENTENCE_GAP apart; `speed` None means that each line
        has the default speed of its voice (`Settings.speed_for`).

        Voices, lengths, pauses, speed and format are checked before anything is synthesized
        (`InvalidInput`, `UnknownVoice`); a line with nothing a voice can read, or audio over
        `MAX_DIALOGUE_SECONDS`, is found while rendering. Errors about one line name it, never
        its text. The whole dialogue holds one queue slot (`QueueFull`),
        while each sentence still waits its turn at the semaphore, so other requests interleave.
        `on_line(done, total)` is awaited after each line. `mp3` and `opus` are encoded once,
        at the end. Sounds inserted for tags get no subtitle cue.
        """
        if not self.ready:
            raise RuntimeError("models are not loaded yet")
        if response_format not in DIALOGUE_FORMATS:
            raise InvalidInput(f"format must be one of {', '.join(DIALOGUE_FORMATS)}")
        if not lines:
            raise InvalidInput("a dialogue needs at least one line")
        default_pause = _check_range("pause_ms", pause_ms, PAUSE_MS)
        limit = self.settings.max_dialogue_chars
        if (total := sum(len(line.text) for line in lines)) > limit:
            raise InvalidInput(f"the lines have {total} characters together, more than {limit}")
        plan = []
        picker = sounds.Picker(sound_seed)
        for number, line in enumerate(lines, 1):
            if line.voice not in self._voices:
                raise UnknownVoice(
                    f"line {number}: unknown voice {line.voice!r}; this server loads "
                    f"LANGUAGES: {', '.join(self.settings.languages)}, "
                    f"so choose from {', '.join(self._voices)}"
                )
            if len(line.text) > self.settings.max_input_chars:
                raise InvalidInput(
                    f"line {number} is longer than {self.settings.max_input_chars} characters"
                )
            pause = default_pause
            if line.pause_after_ms is not None:
                pause = _check_range(f"line {number} pause_after_ms", line.pause_after_ms, PAUSE_MS)
            model = self._models[self._voices[line.voice]]
            if not (parts := self._parts(model, line.voice, line.text, picker)):
                why = self._no_sounds(line.voice, line.text)
                raise InvalidInput(f"line {number} has nothing to pronounce{why}")
            options = {
                "speed": self._speed(speed, line.voice),
                "sentence_gap": DEFAULT_SENTENCE_GAP,
            }
            plan.append((model, line.voice, options, parts, round(pause / 1000 * self.sample_rate)))
        ceiling = round(MAX_DIALOGUE_SECONDS * self.sample_rate)  # in samples
        too_long = f"longer than {MAX_DIALOGUE_SECONDS / 60:g} minutes of audio"
        if sum(pause for *_, pause in plan[:-1]) > ceiling:
            raise InvalidInput(f"the pauses alone are {too_long}")

        # A wav keeps room for its header in the same buffer, so the file is never copied.
        header = len(wav_header(self.sample_rate)) if response_format == "wav" else 0
        pcm, starts, cues = bytearray(header), [], []
        position = gap = 0  # in samples
        with self._slot():
            for number, (model, voice, options, parts, pause) in enumerate(plan, 1):
                pcm += bytes(gap * SAMPLE_WIDTH)
                position += gap
                starts.append(position / self.sample_rate)
                heard = None  # the last part of this line that made a sound
                for part, following in zip(parts, [*parts[1:], None], strict=True):
                    try:
                        audio = await self._audio(model, heard, part, following, voice, options)
                    except InvalidInput:
                        raise InvalidInput(f"line {number} has a word too long to speak") from None
                    if audio is None:
                        continue
                    if heard is not None:
                        between = self._gap(heard, part, options["sentence_gap"])
                        pcm += bytes(between * SAMPLE_WIDTH)
                        position += between
                    end = position + len(audio)
                    if end > ceiling:  # checked before the audio is kept, so memory stays bounded
                        raise InvalidInput(f"the dialogue would be {too_long}")
                    if isinstance(part, str):
                        cues.append(
                            Cue(position / self.sample_rate, end / self.sample_rate, voice, part)
                        )
                    pcm += pcm16(audio)
                    position, heard = end, part
                if heard is None:
                    raise InvalidInput(f"line {number} has nothing to pronounce")
                gap = pause  # silence after the last line would only pad the file
                if on_line:
                    await on_line(number, len(plan))
        if header:
            pcm[:header] = wav_header(self.sample_rate, len(pcm) - header)
            audio = pcm
        else:
            audio = await self._file(pcm, response_format)
        return Dialogue(audio, position / self.sample_rate, starts, cues)

    def _parts(
        self, model: Model, voice: str, text: str, picker: sounds.Picker
    ) -> list[str | sounds.Sound]:
        """What to play for `text`, in order: sentences to synthesize and recorded sounds."""
        pieces = sounds.split(text)
        if not any(isinstance(piece, sounds.Tag) for piece in pieces):
            return wilga.sentences(text, model.language)
        if voice != sounds.VOICE:
            return wilga.sentences(sounds.strip(text), model.language)
        parts: list[str | sounds.Sound] = []
        for piece in pieces:
            if isinstance(piece, sounds.Tag):
                parts.append(picker(piece.stem))
            else:
                parts += wilga.sentences(piece, model.language)
        return parts

    def _no_sounds(self, voice: str, text: str) -> str:
        """The end of a "nothing to pronounce" error when tags were left out for `voice`."""
        if voice == sounds.VOICE or sounds.strip(text) == text:
            return ""
        return f": only the voice {sounds.VOICE} has sounds for tags"

    async def _audio(
        self,
        model: Model,
        heard: str | sounds.Sound | None,
        part: str | sounds.Sound,
        following: str | sounds.Sound | None,
        voice: str,
        options: dict,
    ) -> np.ndarray | None:
        """The samples of `part`, which comes after `heard` and before `following`."""
        if isinstance(part, sounds.Sound):
            return part.audio
        edges = [
            SOUND_SILENCE_THRESHOLD if isinstance(other, sounds.Sound) else SILENCE_THRESHOLD
            for other in (heard, following)
        ]
        return await self._speak(model, part, voice, options, edges)

    def _gap(self, heard: str | sounds.Sound, part: str | sounds.Sound, sentence_gap: float) -> int:
        """Samples of silence between two parts; next to a sound, its own pause."""
        pauses = [
            *([heard.after] if isinstance(heard, sounds.Sound) else []),
            *([part.before] if isinstance(part, sounds.Sound) else []),
        ]
        return round(max(pauses, default=sentence_gap) * self.sample_rate)

    def _speed(self, speed: float | None, voice: str) -> float:
        return _check_range(
            "speed", self.settings.speed_for(voice) if speed is None else speed, SPEED
        )

    async def _file(self, pcm: bytes | bytearray, response_format: str) -> bytes:
        """Whole 16-bit PCM as a file in `response_format`."""
        if response_format == "wav":
            return wav_header(self.sample_rate, len(pcm)) + pcm
        if response_format in FFMPEG_OUTPUT:
            encoded = _encode(_pieces(pcm), self.sample_rate, FFMPEG_OUTPUT[response_format])
            async with contextlib.aclosing(encoded):
                return b"".join([chunk async for chunk in encoded])
        return pcm

    def skipped(self, text: str, voice: str | None = None) -> list[str]:
        """Characters of `text` that are left out of the audio: emoji, symbols, other scripts.

        Checked one character at a time after the language's normalizer has written out what it
        can read in context (`2 + 2`, `50%`, `€`), so a character the voice has no sound for is
        reported also when it is attached to a word that is read (`Gotowe🎉`). Sound tags are not
        read in any voice, so their letters are not checked.
        """
        frontend = self._models[self._voices[voice or self.default_voice]].frontend
        return sorted(
            char
            for char in set(frontend.normalize(sounds.strip(text)))
            if unicodedata.category(char)[0] in "LNS" and not readable(frontend, char)
        )

    async def _stream(
        self,
        model: Model,
        voice: str,
        parts: list[str | sounds.Sound],
        options: dict,
        header: bytes,
    ) -> AsyncIterator[bytes]:
        with self._slot():
            heard = None  # the last part that made a sound
            for part, following in zip(parts, [*parts[1:], None], strict=True):
                audio = await self._audio(model, heard, part, following, voice, options)
                if audio is None:
                    continue
                if heard is None:
                    yield header + pcm16(audio)
                else:
                    gap = self._gap(heard, part, options["sentence_gap"])
                    yield bytes(gap * SAMPLE_WIDTH) + pcm16(audio)
                heard = part
            if heard is None:
                raise InvalidInput("input has nothing to pronounce")

    @contextlib.contextmanager
    def _slot(self) -> Iterator[None]:
        """A place in the bounded queue for one request, held until it is done."""
        if self._in_progress >= self.settings.max_queue:
            raise QueueFull(f"{self._in_progress} requests in progress")
        self._in_progress += 1
        try:
            yield
        finally:
            self._in_progress -= 1

    def _turn(self, loop: asyncio.AbstractEventLoop) -> asyncio.Semaphore:
        """The semaphore of the running event loop."""
        if self._semaphore_loop is not loop:
            self._semaphore = asyncio.Semaphore(self.settings.max_concurrent_synthesis)
            self._semaphore_loop = loop
        return self._semaphore

    async def _speak(
        self, model: Model, sentence: str, voice: str, options: dict, edges: list[float]
    ) -> np.ndarray | None:
        """One sentence under the semaphore, trimmed; None if it has nothing Wilga can pronounce."""
        loop = asyncio.get_running_loop()
        async with self._turn(loop):
            try:
                return await loop.run_in_executor(
                    self._executor,
                    lambda: trim(
                        model.speak(sentence, voice=voice, **options), model.sample_rate, *edges
                    ),
                )
            except wilga.NothingToPronounce:
                return None
            except ValueError:
                # The only one left after our checks: a word too long to speak. Wilga's message
                # quotes the word; ours does not, so request text cannot reach a log.
                raise InvalidInput("input contains a word too long to speak") from None


async def _pieces(data: bytes | bytearray, size: int = 1 << 20) -> AsyncIterator[memoryview]:
    """`data` in views of `size` bytes: one write of all of it would be copied whole into the
    pipe's buffer."""
    view = memoryview(data)
    for start in range(0, len(view), size):
        yield view[start : start + size]


async def _encode(
    pcm: AsyncIterator[bytes], sample_rate: int, output: tuple[str, ...]
) -> AsyncIterator[bytes]:
    """Pipe `pcm` through ffmpeg and yield its output as it comes.

    The first PCM chunk is awaited before ffmpeg starts, so `QueueFull` and the first
    sentence's errors surface on the first chunk, as with `wav` and `pcm`. Cleanup waits for the
    feeder and ffmpeg, so the queue slot is free and ffmpeg reaped once `aclose()` returns.
    """
    try:
        first = await anext(pcm)
        process = await asyncio.create_subprocess_exec(
            "ffmpeg",
            *("-hide_banner", "-loglevel", "error"),
            *("-probesize", "32", "-analyzeduration", "0"),
            *("-f", "s16le", "-ar", str(sample_rate), "-ac", "1", "-i", "pipe:0"),
            *("-flush_packets", "1", *output, "pipe:1"),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
    except BaseException:
        await pcm.aclose()  # a suspended generator closes without awaiting: frees the slot
        raise
    feeder = asyncio.create_task(_feed(process.stdin, first, pcm))
    try:
        while chunk := await process.stdout.read(65536):
            yield chunk
        if await process.wait():
            raise RuntimeError(f"ffmpeg exited with code {process.returncode}")
        await feeder  # re-raises a synthesis error from a later sentence
    finally:
        feeder.cancel()  # the feeder closes `pcm` itself
        if process.returncode is None:
            process.kill()
        # Shielded: a cancelled caller (a client gone under ASGI < 2.4) still frees the slot
        # and reaps ffmpeg before this returns. Both steps finish quickly after cancel/kill.
        with anyio.CancelScope(shield=True):
            await asyncio.wait([feeder])
            await process.wait()


async def _feed(stdin: asyncio.StreamWriter, first: bytes, pcm: AsyncIterator[bytes]) -> None:
    try:
        stdin.write(first)
        await stdin.drain()
        async for chunk in pcm:
            stdin.write(chunk)
            await stdin.drain()
    finally:
        stdin.close()
        await pcm.aclose()

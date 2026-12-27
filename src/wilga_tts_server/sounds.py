"""Non-verbal sounds that Polish tags such as `[śmiech]` insert into the speech of `nela`.

The clips in `sounds/` are AI generated (NOTICE.md), for non-commercial use. Each is 24 kHz
16-bit mono with its cut, fades and level already done: it is inserted as it is, so `speed`,
`pitch_shift` and `pitch_range` do not change it. Silence of a fixed length separates it from the
speech (PAUSES).
"""

import functools
import random
import re
import unicodedata
import wave
from pathlib import Path
from typing import NamedTuple

import numpy as np

VOICE = "nela"  # the only voice the clips sound like
SAMPLE_RATE = 24000
DIRECTORY = Path(__file__).parent / "sounds"
# Tag as written in the docs -> stem of its takes, `<stem>_<number>.wav`.
TAGS = {
    "śmiech": "smiech",
    "chichot": "chichot",
    "westchnienie": "westchnienie",
    "ulga": "ulga",
}
ALIASES = {"westchnięcie": "westchnienie"}  # also a Polish word for it
# Seconds of silence before and after a sound, in place of the gap between sentences. There is
# none at the start or end of the text. Between two sounds the longer of their pauses is used.
PAUSES = {"smiech": (0.28, 0.28)}
DEFAULT_PAUSE = (0.14, 0.10)
BRACKETS = re.compile(r"\[([^\[\]]{1,40})\]")
PUNCTUATION = ",.;:!?…)"


class Tag(NamedTuple):
    stem: str


class Sound(NamedTuple):
    """One take to play, and the silence around it in seconds."""

    audio: np.ndarray
    before: float
    after: float


def _fold(name: str) -> str:
    """`name` without case, Polish diacritics and extra spaces."""
    name = unicodedata.normalize("NFKD", name.casefold().replace("ł", "l"))
    return " ".join("".join(c for c in name if not unicodedata.combining(c)).split())


STEMS = {_fold(tag): stem for tag, stem in TAGS.items()}
STEMS |= {_fold(alias): STEMS[_fold(tag)] for alias, tag in ALIASES.items()}


def _known(text: str) -> list[tuple[re.Match, str]]:
    """The tags of `text`; other bracketed text is not one."""
    return [(m, STEMS[_fold(m[1])]) for m in BRACKETS.finditer(text) if _fold(m[1]) in STEMS]


def split(text: str) -> list[str | Tag]:
    """`text` as its stretches of speech and its tags, in order; `[text]` if it has no tag."""
    parts: list[str | Tag] = []
    end = 0
    for match, stem in _known(text):
        parts += [text[end : match.start()], Tag(stem)]
        end = match.end()
    parts.append(text[end:])
    return [part for part in parts if part] or [text]


def strip(text: str) -> str:
    """`text` without its tags, for voices that have no sounds."""
    for match, _ in reversed(_known(text)):
        before, after = text[: match.start()].rstrip(" \t"), text[match.end() :].lstrip(" \t")
        joint = "" if not before or not after or after[0] in PUNCTUATION else " "
        text = before + joint + after
    return text


def drop_cut_tag(cut: str, text: str) -> str:
    """`cut`, a prefix of `text`, without the start of a tag it was cut inside of."""
    for match, _ in _known(text):
        if match.start() < len(cut) < match.end():
            return cut[: match.start()].rstrip()
    return cut


@functools.cache
def takes(stem: str) -> tuple[np.ndarray, ...]:
    """The takes of one tag as float samples, in file name order."""
    clips = []
    for path in sorted(DIRECTORY.glob(f"{stem}_[0-9][0-9].wav")):
        with wave.open(str(path)) as file:
            data = file.readframes(file.getnframes())
        clip = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32767
        clip.flags.writeable = False  # shared by every request
        clips.append(clip)
    if not clips:
        raise RuntimeError(f"no sound files for {stem} in {DIRECTORY}")
    return tuple(clips)


class Picker:
    """Chooses the takes for one request: every take of a tag once, in a random order, before
    any comes again, and never the same one twice in a row. The same `seed` and text give the
    same choice."""

    def __init__(self, seed: int | None = None) -> None:
        self._random = random.Random(seed)
        self._left: dict[str, list[np.ndarray]] = {}
        self._last: dict[str, np.ndarray] = {}

    def __call__(self, stem: str) -> Sound:
        left = self._left.get(stem)
        if not left:
            left = self._left[stem] = self._random.sample(takes(stem), len(takes(stem)))
            # `pop` takes from the end: keep the take just played away from it.
            if len(left) > 1 and left[-1] is self._last.get(stem):
                left[0], left[-1] = left[-1], left[0]
        self._last[stem] = left.pop()
        return Sound(self._last[stem], *PAUSES.get(stem, DEFAULT_PAUSE))

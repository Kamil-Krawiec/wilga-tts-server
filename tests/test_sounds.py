"""Sound tags: parsing, and what the engine, the API and MCP do with them (stubbed Wilga)."""

import asyncio
import io
import shutil
import wave

import numpy as np
import pytest
import stub
from fastapi.testclient import TestClient
from stub import GAP, RATE, make_engine

from wilga_tts_server import sounds, synthesis
from wilga_tts_server.api import create_app
from wilga_tts_server.synthesis import InvalidInput, Line

TONE = RATE // 10  # samples of one stubbed sentence


@pytest.fixture(autouse=True)
def nela(monkeypatch):
    monkeypatch.setitem(stub.VOICES, "pl", ("dorota", "marta", "nela"))


def pcm(engine, text, voice="nela", **options):
    async def collect():
        stream = engine.synthesize(text, voice, response_format="pcm", **options)
        return b"".join([chunk async for chunk in stream])

    return asyncio.run(collect())


def clips(stem):
    return [synthesis.pcm16(clip) for clip in sounds.takes(stem)]


def silence(samples):
    return bytes(samples * 2)


# One take of each tag, of its own length and level, so a test knows which bytes to expect.
FAKE = {
    stem: np.full(100 + number, 0.1 * (number + 1), dtype=np.float32)
    for number, stem in enumerate(sounds.TAGS.values())
}


@pytest.fixture
def one_take(monkeypatch):
    monkeypatch.setattr(sounds, "takes", lambda stem: (FAKE[stem],))
    return {stem: synthesis.pcm16(clip) for stem, clip in FAKE.items()}


SPEECH = synthesis.pcm16(np.full(TONE, 0.5, dtype=np.float32))


@pytest.mark.parametrize(
    ("tag", "stem"),
    [
        ("[śmiech]", "smiech"),
        ("[SMIECH]", "smiech"),
        ("[ chichot ]", "chichot"),
        ("[Westchnienie]", "westchnienie"),
        ("[westchnięcie]", "westchnienie"),
        ("[WESTCHNIECIE]", "westchnienie"),
        ("[Ulga]", "ulga"),
    ],
)
def test_tags_without_case_and_diacritics(tag, stem):
    assert sounds.split(tag) == [sounds.Tag(stem)]


@pytest.mark.parametrize(
    "text", ["[ziewnięcie] Cześć.", "[hmm] Cześć.", "Tablica [1] i [TODO]", "śmiech", "[] a"]
)
def test_other_bracketed_text_is_left_alone(text):
    assert sounds.split(text) == [text]
    assert sounds.strip(text) == text
    engine, models = make_engine()
    pcm(engine, text)
    spoken = [call[0] for call in models["pl"].calls[1:]]
    assert spoken == synthesis.wilga.sentences(text, "pl")


def test_shipped_clips():
    assert {stem: len(sounds.takes(stem)) for stem in sounds.TAGS.values()} == {
        "smiech": 2,
        "chichot": 4,
        "westchnienie": 3,
        "ulga": 3,
    }
    for path in sounds.DIRECTORY.glob("*.wav"):
        with wave.open(str(path)) as file:
            assert (file.getframerate(), file.getnchannels(), file.getsampwidth()) == (RATE, 1, 2)
            samples = np.frombuffer(file.readframes(file.getnframes()), dtype="<i2")
        # faded in and out, so joining it makes no click, and not clipped
        assert abs(int(samples[0])) < 100 and abs(int(samples[-1])) < 100, path.name
        assert np.abs(samples.astype(int)).max() < 32000, path.name


# Samples of silence: around a laugh, before and after the other sounds, between sentences.
LAUGH, BEFORE, AFTER = 6720, 3360, 2400


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # start, middle, end, alone
        ("[śmiech] Cześć.", ["smiech", LAUGH, "S"]),
        ("Cześć. [śmiech] Pa.", ["S", LAUGH, "smiech", LAUGH, "S"]),
        ("Cześć [śmiech]", ["S", LAUGH, "smiech"]),
        ("[śmiech]", ["smiech"]),
        ("[śmiech].", ["smiech"]),
        ("[chichot] Cześć.", ["chichot", AFTER, "S"]),
        ("Cześć [chichot] pa.", ["S", BEFORE, "chichot", AFTER, "S"]),
        ("Cześć, [westchnienie] a pa.", ["S", BEFORE, "westchnienie", AFTER, "S"]),
        ("Cześć. [ulga]", ["S", BEFORE, "ulga"]),
        # two sounds: the longer of their pauses
        ("[śmiech][śmiech]", ["smiech", LAUGH, "smiech"]),
        ("[śmiech] [chichot]", ["smiech", LAUGH, "chichot"]),
        ("[chichot], [śmiech]", ["chichot", LAUGH, "smiech"]),
        ("[chichot][ulga]", ["chichot", BEFORE, "ulga"]),
        # sentences keep their gap away from a sound
        ("Raz. Dwa. [ulga]", ["S", GAP, "S", BEFORE, "ulga"]),
    ],
)
def test_the_pauses_of_a_sound_replace_the_sentence_gap(one_take, text, expected):
    engine, _ = make_engine()
    audio = b"".join(
        silence(part) if isinstance(part, int) else SPEECH if part == "S" else one_take[part]
        for part in expected
    )
    assert pcm(engine, text) == audio


def test_sentence_gap_does_not_change_the_pauses_of_a_sound(one_take):
    engine, _ = make_engine()
    laugh = one_take["smiech"]
    audio = pcm(engine, "Raz. Dwa [śmiech] trzy.", sentence_gap=1.0)
    assert (
        audio == SPEECH + silence(RATE) + SPEECH + silence(LAUGH) + laugh + silence(LAUGH) + SPEECH
    )


def test_stream_sends_each_pause_with_what_follows_it(one_take):
    engine, _ = make_engine()

    async def chunks():
        stream = engine.synthesize("Raz [ulga] dwa.", "nela", response_format="pcm")
        return [chunk async for chunk in stream]

    assert asyncio.run(chunks()) == [
        SPEECH,
        silence(BEFORE) + one_take["ulga"],
        silence(AFTER) + SPEECH,
    ]


def test_speech_is_trimmed_closer_only_next_to_a_sound(one_take):
    # 0.1 s at -57.7 dBFS on both sides of 0.1 s of speech: sound at -60, silence at -55.
    engine, models = make_engine()
    edge, voiced, margin = RATE // 10, RATE // 10, RATE // 50
    quiet = np.full(edge, 0.0013, dtype=np.float32)
    padded = np.concatenate([quiet, np.full(voiced, 0.5, dtype=np.float32), quiet])
    models["pl"].speak = lambda text, **options: padded
    whole = synthesis.pcm16(padded)
    cut_end = whole[: (edge + voiced + margin) * 2]
    cut_start = whole[(edge - margin) * 2 :]
    laugh = one_take["smiech"]
    assert pcm(engine, "Raz. Dwa.") == whole + silence(GAP) + whole
    assert pcm(engine, "Raz [śmiech] dwa.") == (
        cut_end + silence(LAUGH) + laugh + silence(LAUGH) + cut_start
    )
    # the other edge of the same sentence stays as ordinary speech
    assert (
        pcm(engine, "Raz. Dwa. [śmiech]") == whole + silence(GAP) + cut_end + silence(LAUGH) + laugh
    )


def test_speed_and_pitch_reach_the_speech_and_not_the_sounds(one_take):
    engine, models = make_engine()
    assert pcm(engine, "[śmiech]", speed=2.0, pitch_range=2.0) == one_take["smiech"]
    pcm(engine, "Cześć [śmiech]", speed=1.35)
    assert models["pl"].calls[-1][2]["speed"] == 1.35


@pytest.mark.parametrize("voice", ["marta", "emma"])
def test_other_voices_drop_tags(voice):
    engine, models = make_engine()
    text = "[śmiech] Tak [ulga], nie [chichot] wiem [westchnięcie]"
    assert pcm(engine, text, voice) == pcm(engine, "Tak, nie wiem", voice)
    model = models[engine.voices[voice]]
    assert all("[" not in call[0] for call in model.calls)
    only_nela = "nothing to pronounce: only the voice nela has sounds for tags"
    with pytest.raises(InvalidInput, match=only_nela):
        pcm(engine, "[śmiech]", voice)
    with pytest.raises(InvalidInput, match=f"line 1 has {only_nela}"):
        asyncio.run(engine.dialogue([Line(voice, "[śmiech]")]))
    with pytest.raises(InvalidInput, match="nothing to pronounce$"):
        pcm(engine, "🎉", voice)


def test_takes_vary_and_a_seed_repeats_them():
    engine, _ = make_engine()
    text = "[chichot]" * 4
    for seed in range(5):
        audio = pcm(engine, text, sound_seed=seed)
        assert audio == pcm(engine, text, sound_seed=seed)
        # every take once before any comes again
        assert all(audio.count(clip) == 1 for clip in clips("chichot"))
    assert len({pcm(engine, "[chichot]") for _ in range(100)}) == 4


@pytest.mark.parametrize("stem", sounds.TAGS.values())
def test_no_take_twice_in_a_row_also_when_every_take_was_used(stem):
    count = len(sounds.takes(stem))
    for seed in range(200):
        pick = sounds.Picker(seed)
        played = [id(pick(stem).audio) for _ in range(count * 6)]
        assert all(one != next_ for one, next_ in zip(played, played[1:], strict=False))
        # and still every take once in each round
        rounds = [played[at : at + count] for at in range(0, len(played), count)]
        assert all(len(set(round_)) == count for round_ in rounds)


def test_dialogue_places_sounds_and_gives_them_no_cue(one_take):
    engine, _ = make_engine()
    laugh, sigh, relief = (one_take[stem] for stem in ("smiech", "westchnienie", "ulga"))
    script = [Line("nela", "[śmiech] Cześć. [westchnienie]"), Line("nela", "[ulga] Hej.")]
    result = asyncio.run(engine.dialogue(script, pause_ms=0))
    first = laugh + silence(LAUGH) + SPEECH + silence(BEFORE) + sigh
    assert result.audio[44:] == first + relief + silence(AFTER) + SPEECH
    assert [(cue.voice, cue.text) for cue in result.cues] == [("nela", "Cześć."), ("nela", "Hej.")]
    starts = [len(laugh) // 2 + LAUGH, len(first + relief) // 2 + AFTER]
    assert [cue.start for cue in result.cues] == pytest.approx([at / RATE for at in starts])
    assert [cue.end for cue in result.cues] == pytest.approx([(at + TONE) / RATE for at in starts])
    assert result.line_starts == pytest.approx([0, len(first) // 2 / RATE])


def test_cut_tag_is_not_read():
    text = "Ala ma kota [westchnienie] i psa"
    assert sounds.drop_cut_tag("Ala ma kota [west", text) == "Ala ma kota"
    assert sounds.drop_cut_tag("Ala ma", text) == "Ala ma"


@pytest.mark.parametrize("response_format", ["wav", "pcm", "mp3", "opus"])
def test_api_formats(one_take, response_format):
    if response_format in synthesis.FFMPEG_OUTPUT and not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is not installed")
    engine, _ = make_engine(load=False, api_key="k")
    body = {
        "model": "wilga",
        "voice": "nela",
        "input": "Cześć [śmiech]",
        "response_format": response_format,
        "sound_seed": 1,
    }
    with TestClient(create_app(engine)) as client:
        response = client.post("/v1/audio/speech", json=body, headers={"Authorization": "Bearer k"})
    assert response.status_code == 200
    expected = SPEECH + silence(LAUGH) + one_take["smiech"]
    if response_format == "pcm":
        assert response.content == expected
    elif response_format == "wav":
        with wave.open(io.BytesIO(response.content)) as file:
            assert file.readframes(10**7) == expected
    else:
        assert response.content[:4] in (b"OggS", b"ID3\x04") or response.content[0] == 0xFF

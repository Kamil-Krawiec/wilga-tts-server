"""Unit tests for synthesis.py with a stubbed Wilga model."""

import asyncio
import io
import shutil
import struct
import subprocess
import wave

import numpy as np
import pytest
import wilga
from stub import GAP, PADDED_TRIMMED, RATE, make_engine

from wilga_tts_server import synthesis
from wilga_tts_server.config import ConfigError, Settings
from wilga_tts_server.synthesis import Engine, InvalidInput, QueueFull, UnknownVoice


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


def test_voice_aliases_must_name_loaded_voices():
    engine, _ = make_engine(voice_aliases={"alloy": "marta", "echo": "emma"})
    assert engine.ready
    with pytest.raises(ConfigError, match=r"VOICE_ALIASES: alloy=emma"):
        make_engine(languages=("pl",), voice_aliases={"alloy": "emma"})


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
    assert all(len(chunk) == (GAP + RATE // 10) * 2 for chunk in chunks[1:])  # gap, sentence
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
    assert options == {"speed": 2.0, "pitch_shift": 0.1, "pitch_range": 0.5, "sentence_gap": 0.15}


def test_default_speed_applies_when_none_is_given():
    engine, models = make_engine()
    run(collect(engine.synthesize("Raz.")))
    assert models["pl"].calls[-1][2]["speed"] == 1.1
    run(collect(engine.synthesize("Raz.", speed=1.0)))  # a speed given is kept as given
    assert models["pl"].calls[-1][2]["speed"] == 1.0
    engine, models = make_engine(default_speed=0.9)
    run(collect(engine.synthesize("Raz.")))
    assert models["pl"].calls[-1][2]["speed"] == 0.9


def test_sentence_gap_adds_silence_between_sentences():
    engine, _ = make_engine()
    chunks = run(collect(engine.synthesize("Raz. Dwa.", response_format="pcm", sentence_gap=0.5)))
    assert len(chunks[0]) == RATE // 10 * 2
    assert len(chunks[1]) == (RATE // 2 + RATE // 10) * 2
    assert chunks[1][: RATE // 2 * 2] == bytes(RATE // 2 * 2)


def test_sentence_gap_zero_joins_sentences_directly():
    engine, _ = make_engine()
    chunks = run(collect(engine.synthesize("Raz. Dwa.", response_format="pcm", sentence_gap=0)))
    assert [len(chunk) for chunk in chunks] == [RATE // 10 * 2] * 2


def test_each_sentence_is_trimmed_before_it_is_sent():
    engine, _ = make_engine()
    chunks = run(collect(engine.synthesize("Raz~. Dwa~.", response_format="pcm")))
    assert [len(chunk) for chunk in chunks] == [PADDED_TRIMMED * 2, (GAP + PADDED_TRIMMED) * 2]


# Trimming

FRAME = RATE // 100  # samples per 10 ms frame, whose RMS is compared with -60 dBFS
MARGIN = RATE // 50  # samples of silence kept on each side


def test_trim_keeps_a_margin_around_the_sound():
    audio = np.zeros(RATE, dtype=np.float32)
    audio[RATE // 4 : RATE // 2] = 0.3
    trimmed = synthesis.trim(audio, RATE)
    assert len(trimmed) == RATE // 4 + 2 * MARGIN
    assert not trimmed[:MARGIN].any() and not trimmed[-MARGIN:].any()
    assert (trimmed[MARGIN:-MARGIN] == 0.3).all()


def test_trim_keeps_a_quiet_ending_after_loud_speech():
    # Like a final /f/ (Wilga's emma, "Safe."): a vowel, then 0.15 s near -50 dBFS, then silence.
    tone = np.sin(np.arange(RATE) * 0.3).astype(np.float32)  # RMS 0.71 at amplitude 1
    audio = np.concatenate(
        [0.3 * tone[: RATE // 10], 0.0045 * tone[: RATE * 15 // 100], np.zeros(RATE // 4)]
    ).astype(np.float32)
    trimmed = synthesis.trim(audio, RATE)
    assert len(trimmed) == RATE // 4 + MARGIN  # the quiet part is kept whole
    assert (trimmed[: RATE // 4] == audio[: RATE // 4]).all()


def test_trim_leaves_silence_only_audio_whole():
    audio = np.full(RATE // 2, 0.0005, dtype=np.float32)
    assert synthesis.trim(audio, RATE) is audio
    assert len(synthesis.trim(np.zeros(0, dtype=np.float32), RATE)) == 0


def test_trim_keeps_sound_that_touches_the_edges():
    audio = np.full(RATE // 2, 0.3, dtype=np.float32)
    assert len(synthesis.trim(audio, RATE)) == RATE // 2
    audio[:10] = 0  # less silence than the margin at the start: nothing to cut there
    audio[RATE // 10 :] = 0  # more at the end: cut down to the margin
    assert len(synthesis.trim(audio, RATE)) == RATE // 10 + MARGIN


def test_trim_of_a_very_short_sound_keeps_its_frame_and_both_margins():
    audio = np.zeros(RATE, dtype=np.float32)
    audio[RATE // 2] = -0.5  # one sample, negative: its frame's RMS is about -30 dBFS
    trimmed = synthesis.trim(audio, RATE)
    assert len(trimmed) == FRAME + 2 * MARGIN and trimmed[MARGIN] == -0.5


def test_trim_threshold_is_minus_60_dbfs_rms():
    assert synthesis.SILENCE_THRESHOLD == pytest.approx(0.001)
    audio = np.zeros(RATE, dtype=np.float32)
    audio[RATE // 2 : RATE // 2 + FRAME] = 0.00099  # one frame just below: all silence
    assert len(synthesis.trim(audio, RATE)) == RATE
    audio[RATE // 2 : RATE // 2 + FRAME] = 0.00101  # just above: cut down to it
    assert len(synthesis.trim(audio, RATE)) == FRAME + 2 * MARGIN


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
        ("Hello.", {"response_format": "aac"}),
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


# Whole files (render)


def test_render_wav_has_real_sizes_and_duration():
    engine, models = make_engine()
    data, seconds = run(engine.render("Raz. Dwa.", "marta", speed=2))
    with wave.open(io.BytesIO(data)) as f:
        assert f.getnframes() == 2 * RATE // 10 + GAP
    assert struct.unpack_from("<I", data, 40)[0] == len(data) - 44
    assert seconds == pytest.approx(0.35)
    assert models["pl"].calls[-1][1] == "marta"
    assert models["pl"].calls[-1][2]["speed"] == 2.0


def test_render_pcm_is_raw():
    engine, _ = make_engine()
    data, seconds = run(engine.render("Raz.", response_format="pcm"))
    assert len(data) == RATE // 10 * 2
    assert seconds == pytest.approx(0.1)


@pytest.mark.parametrize(("response_format", "magic"), [("mp3", b"ID3"), ("opus", b"OggS")])
def test_render_encoded(response_format, magic):
    engine, _ = make_engine()
    data, seconds = run(engine.render("Raz. Dwa.", response_format=response_format))
    assert data.startswith(magic) and len(data) > 100
    assert seconds == pytest.approx(0.35)


@pytest.mark.parametrize(
    ("args", "error"),
    [
        ({"response_format": "aac"}, InvalidInput),
        ({"voice": "nobody"}, UnknownVoice),
        ({"text": "x" * 4097}, InvalidInput),
        ({"speed": 0}, InvalidInput),
    ],
)
def test_render_errors(args, error):
    engine, models = make_engine()
    with pytest.raises(error):
        run(engine.render(**{"text": "Raz.", **args}))
    assert not models["pl"].calls[1:]  # only the warm-up: rejected before synthesis


def test_render_queue_full_and_slot_released():
    engine, _ = make_engine(max_queue=1)

    async def scenario():
        first = engine.synthesize("Raz. Dwa.")
        await anext(first)
        with pytest.raises(QueueFull):
            await engine.render("Trzy.")
        await first.aclose()
        assert (await engine.render("Cztery."))[1] > 0

    run(scenario())


@pytest.mark.parametrize("response_format", ["wav", "mp3"])
def test_render_error_in_later_sentence_frees_the_slot(response_format):
    engine, models = make_engine(max_queue=1)

    async def scenario():
        with pytest.raises(InvalidInput):
            await engine.render("Raz. Longword.", response_format=response_format)
        assert engine._in_progress == 0
        assert (await engine.render("Dwa.", response_format=response_format))[1] > 0

    run(scenario())
    assert [call[0] for call in models["pl"].calls[1:]] == ["Raz.", "Longword.", "Dwa."]


@pytest.mark.parametrize("response_format", ["wav", "mp3"])
def test_cancelled_render_frees_the_slot(response_format):
    engine, models = make_engine(delay=0.05, max_queue=1)

    async def scenario():
        task = asyncio.create_task(
            engine.render("Raz. Dwa. Trzy. Cztery.", response_format=response_format)
        )
        await asyncio.sleep(0.08)  # mid-way through the second sentence
        assert engine._in_progress == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert engine._in_progress == 0
        assert (await engine.render("Pięć.", response_format=response_format))[1] > 0

    run(scenario())
    assert "Cztery." not in [call[0] for call in models["pl"].calls]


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


# ffmpeg pipe (mp3, opus)


@pytest.mark.parametrize(("response_format", "magic"), [("mp3", b"ID3"), ("opus", b"OggS")])
def test_encoded_formats_stream_through_ffmpeg(response_format, magic):
    engine, _ = make_engine()
    chunks = run(collect(engine.synthesize("Raz. Dwa.", response_format=response_format)))
    assert b"".join(chunks).startswith(magic)
    assert engine._in_progress == 0


def test_encoded_queue_full_on_first_chunk():
    engine, _ = make_engine(delay=0.05, max_queue=1)

    async def scenario():
        first = engine.synthesize("Raz. Dwa. Trzy. Cztery.", response_format="mp3")
        await anext(first)
        with pytest.raises(QueueFull):
            await anext(engine.synthesize("Trzy.", response_format="mp3"))
        await first.aclose()
        assert engine._in_progress == 0  # freed when aclose() returns

    run(scenario())


def test_encoded_error_in_later_sentence_is_raised_and_slot_freed():
    engine, _ = make_engine()
    with pytest.raises(InvalidInput):
        run(collect(engine.synthesize("Raz. Longword.", response_format="mp3")))
    assert engine._in_progress == 0


def test_ffmpeg_failure_is_raised_and_slot_freed(monkeypatch):
    monkeypatch.setitem(synthesis.FFMPEG_OUTPUT, "mp3", ("-c:a", "no-such-codec", "-f", "mp3"))
    engine, _ = make_engine()
    with pytest.raises(RuntimeError, match="ffmpeg"):
        run(collect(engine.synthesize("Raz.", response_format="mp3")))
    assert engine._in_progress == 0


def test_missing_ffmpeg_frees_slot(monkeypatch):
    engine, _ = make_engine()
    monkeypatch.setenv("PATH", "")
    with pytest.raises(FileNotFoundError):
        run(collect(engine.synthesize("Raz.", response_format="mp3")))
    assert engine._in_progress == 0


@pytest.mark.parametrize("response_format", ["mp3", "opus"])
def test_ffmpeg_output_streams_before_input_ends(response_format):
    fed = 0

    async def pcm():
        nonlocal fed
        for seed in range(4):  # 4 x 0.5 s of noise, like speech it does not compress to nothing
            fed += 1
            yield np.random.default_rng(seed).integers(-8000, 8000, RATE // 2, "<i2").tobytes()
            await asyncio.sleep(0.2)

    async def scenario():
        early = 0
        async for chunk in synthesis._encode(pcm(), RATE, synthesis.FFMPEG_OUTPUT[response_format]):
            if fed < 4:
                early += len(chunk)
        return early

    assert run(scenario()) > 1000


# Dialogues

SENTENCE = RATE // 10  # samples the stub gives each sentence


def dialogue(engine, lines, **options):
    return run(engine.dialogue([synthesis.Line(*line) for line in lines], **options))


def samples(wav):
    with wave.open(io.BytesIO(wav)) as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, RATE)
        return np.frombuffer(f.readframes(f.getnframes()), dtype="<i2")


def test_dialogue_joins_lines_with_pauses_between_them():
    engine, models = make_engine()
    result = dialogue(engine, [("dorota", "Raz. Dwa."), ("emma", "One.")], pause_ms=200)
    audio = samples(result.audio)
    pause = RATE // 5
    assert len(audio) == 3 * SENTENCE + GAP + pause  # no pause after the last line
    assert result.seconds == pytest.approx(len(audio) / RATE)
    assert audio[:SENTENCE].all() and audio[-SENTENCE:].all()
    assert not audio[SENTENCE : SENTENCE + GAP].any()  # between the sentences of one line
    assert audio[SENTENCE + GAP : 2 * SENTENCE + GAP].all()
    assert not audio[2 * SENTENCE + GAP : 2 * SENTENCE + GAP + pause].any()
    assert [call[:2] for call in models["pl"].calls[1:]] == [("Raz.", "dorota"), ("Dwa.", "dorota")]
    assert [call[:2] for call in models["en"].calls[1:]] == [("One.", "emma")]


def test_dialogue_pause_after_a_line_overrides_the_default():
    engine, _ = make_engine()
    lines = [("dorota", "Raz.", 0), ("marta", "Dwa.", 1000), ("dorota", "Trzy.", 3000)]
    result = dialogue(engine, lines, pause_ms=500)
    assert len(samples(result.audio)) == 3 * SENTENCE + RATE  # 0 + 1 s; the last is dropped
    assert result.line_starts == [0, 0.1, 1.2]


def test_dialogue_cues_one_per_sentence_with_times():
    engine, _ = make_engine()
    result = dialogue(engine, [("dorota", "!Nic. Raz. Dwa."), ("emma", "One.")], pause_ms=300)
    assert result.cues == [
        synthesis.Cue(0.0, 0.1, "dorota", "Raz."),  # "!Nic." has nothing to say: no cue
        synthesis.Cue(0.25, 0.35, "dorota", "Dwa."),  # 0.15 s after the line's first sentence
        synthesis.Cue(0.65, 0.75, "emma", "One."),
    ]
    assert result.line_starts == [0.0, 0.65]


def test_dialogue_cues_follow_the_trimmed_audio():
    engine, _ = make_engine()
    result = dialogue(engine, [("dorota", "Raz~. Dwa~."), ("emma", "One~.")], pause_ms=300)
    sentence, gap, pause = PADDED_TRIMMED / RATE, GAP / RATE, 0.3
    starts = [0, sentence + gap, 2 * sentence + gap + pause]
    assert [cue.start for cue in result.cues] == pytest.approx(starts)
    assert [cue.end - cue.start for cue in result.cues] == pytest.approx([sentence] * 3)
    assert result.seconds == pytest.approx(starts[-1] + sentence)
    assert len(samples(result.audio)) == round(result.seconds * RATE)
    assert result.line_starts == pytest.approx([0, starts[-1]])


def test_dialogue_defaults_are_a_300_ms_pause_and_default_speed():
    engine, models = make_engine()
    result = dialogue(engine, [("dorota", "Raz."), ("marta", "Dwa.")])
    assert result.line_starts == pytest.approx([0, 0.4])
    assert models["pl"].calls[-1][2] == {"speed": 1.1, "sentence_gap": 0.15}


def test_srt_numbers_cues_and_writes_times():
    cues = [synthesis.Cue(0, 1.25, "dorota", "Raz."), synthesis.Cue(3723.5, 3724, "emma", "One.")]
    assert synthesis.srt(cues) == (
        "1\n00:00:00,000 --> 00:00:01,250\n[dorota] Raz.\n\n"
        "2\n01:02:03,500 --> 01:02:04,000\n[emma] One.\n"
    )


def test_dialogue_reports_progress_after_each_line():
    engine, _ = make_engine()
    progress = []

    async def on_line(done, total):
        progress.append((done, total))

    dialogue(engine, [("dorota", "Raz."), ("emma", "One."), ("marta", "Dwa.")], on_line=on_line)
    assert progress == [(1, 3), (2, 3), (3, 3)]


@pytest.mark.parametrize(
    ("response_format", "magic"), [("mp3", (b"ID3", b"\xff")), ("opus", b"OggS")]
)
def test_dialogue_encodes_once(response_format, magic):
    engine, _ = make_engine()
    result = dialogue(
        engine, [("dorota", "Raz."), ("emma", "One.")], response_format=response_format
    )
    assert result.audio.startswith(magic)
    assert result.seconds == pytest.approx(0.5)  # the default pause is 300 ms


@pytest.mark.parametrize(
    ("lines", "options", "error", "message"),
    [
        ([], {}, InvalidInput, "at least one line"),
        ([("dorota", "Raz."), ("alloy", "Dwa.")], {}, UnknownVoice, "line 2"),
        ([("dorota", "Raz."), ("dorota", "  ...  ")], {}, InvalidInput, "line 2"),
        ([("dorota", "x" * 4097)], {}, InvalidInput, "line 1"),
        ([("dorota", "Raz.", -1)], {}, InvalidInput, "pause_after_ms"),
        ([("dorota", "Raz.")], {"pause_ms": 5001}, InvalidInput, "pause_ms"),
        ([("dorota", "Raz.")], {"speed": 5}, InvalidInput, "speed"),
        ([("dorota", "Raz.")], {"response_format": "pcm"}, InvalidInput, "wav, mp3, opus"),
    ],
)
def test_dialogue_is_checked_before_anything_is_rendered(lines, options, error, message):
    engine, models = make_engine()
    with pytest.raises(error, match=message):
        dialogue(engine, lines, **options)
    assert len(models["pl"].calls) == 1  # only the warm-up


def test_dialogue_voice_of_a_language_not_loaded_is_unknown():
    engine, models = make_engine(languages=("pl",))
    with pytest.raises(UnknownVoice, match="line 2.*'emma'.*LANGUAGES: pl"):
        dialogue(engine, [("dorota", "Raz."), ("emma", "One.")])
    assert len(models["pl"].calls) == 1


def test_dialogue_total_is_limited_and_the_limit_is_inclusive():
    engine, models = make_engine(max_dialogue_chars=11)
    assert dialogue(engine, [("dorota", "Raz dwa."), ("emma", "Hi.")]).seconds > 0  # 8 + 3
    calls = len(models["pl"].calls)
    with pytest.raises(InvalidInput, match="11"):
        dialogue(engine, [("dorota", "Raz dwa."), ("emma", "Hey.")])
    assert len(models["pl"].calls) == calls


def test_dialogue_word_too_long_names_the_line_not_the_text():
    engine, _ = make_engine()
    with pytest.raises(InvalidInput, match="line 2") as error:
        dialogue(engine, [("dorota", "Raz."), ("dorota", "Longsecretword.")])
    assert "secret" not in str(error.value)


def test_dialogue_line_with_nothing_to_say_is_invalid():
    engine, _ = make_engine()
    with pytest.raises(InvalidInput, match="line 2"):
        dialogue(engine, [("dorota", "Raz."), ("dorota", "!Nic.")])


def test_dialogue_takes_one_slot_and_frees_it():
    engine, _ = make_engine(max_queue=1)

    async def scenario():
        first = engine.synthesize("Raz. Dwa.")
        await anext(first)  # holds the only slot
        with pytest.raises(QueueFull):
            await engine.dialogue([synthesis.Line("dorota", "Trzy.")])
        await first.aclose()
        with pytest.raises(InvalidInput):
            await engine.dialogue([synthesis.Line("dorota", "Longword.")])
        assert engine._in_progress == 0
        lines = [synthesis.Line("dorota", "Raz."), synthesis.Line("emma", "One.")]
        assert (await engine.dialogue(lines)).seconds > 0

    run(scenario())


def test_dialogue_and_a_short_request_take_turns_sentence_by_sentence():
    engine, _ = make_engine(delay=0.02)
    finished = []

    async def scenario():
        lines = [synthesis.Line("dorota", "Raz. Dwa. Trzy."), synthesis.Line("marta", "Cztery.")]
        task = asyncio.create_task(engine.dialogue(lines))
        task.add_done_callback(lambda _: finished.append("dialogue"))
        await asyncio.sleep(0.01)  # the dialogue is inside its first sentence
        await collect(engine.synthesize("Pięć."))
        finished.append("short")
        await task

    run(scenario())
    assert finished == ["short", "dialogue"]


@pytest.mark.skipif(not shutil.which("ffprobe"), reason="needs ffprobe")
def test_dialogue_mp3_tells_players_its_real_length(tmp_path):
    # A pipe gives ffmpeg no way to write a VBR length header, so players estimate the length
    # from the bitrate; it is right only for a constant bitrate.
    engine, _ = make_engine()
    lines = [("dorota", "Raz. " * 20), ("emma", "One. " * 40)]
    result = dialogue(engine, lines, pause_ms=0, response_format="mp3")
    (tmp_path / "a.mp3").write_bytes(result.audio)
    probe = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0"]
    seconds = float(subprocess.run([*probe, tmp_path / "a.mp3"], capture_output=True).stdout)
    assert seconds == pytest.approx(result.seconds, abs=0.1)  # 6 s of audio


def test_dialogue_pauses_alone_over_the_audio_ceiling_are_rejected_up_front(monkeypatch):
    monkeypatch.setattr(synthesis, "MAX_DIALOGUE_SECONDS", 1.0)
    engine, models = make_engine()
    lines = [("dorota", "Raz."), ("marta", "Dwa."), ("dorota", "Trzy.")]
    with pytest.raises(InvalidInput, match="pauses"):
        dialogue(engine, lines, pause_ms=600)  # 1.2 s of pauses
    assert len(models["pl"].calls) == 1  # only the warm-up


def test_dialogue_audio_ceiling_is_checked_before_each_sentence(monkeypatch):
    monkeypatch.setattr(synthesis, "MAX_DIALOGUE_SECONDS", 0.7)
    engine, models = make_engine(max_queue=1)
    lines = [("dorota", "Raz. Dwa."), ("marta", "Trzy. Cztery.")]
    assert dialogue(engine, lines, pause_ms=0).seconds == pytest.approx(0.7)  # inclusive
    with pytest.raises(InvalidInput, match="longer than"):
        dialogue(engine, [*lines, ("dorota", "Pięć. Sześć.")], pause_ms=0)
    assert "Sześć." not in [call[0] for call in models["pl"].calls]  # stopped at the ceiling
    assert engine._in_progress == 0


@pytest.mark.parametrize("response_format", ["wav", "mp3"])
def test_dialogue_holds_its_audio_about_once(response_format):
    import tracemalloc

    engine, _ = make_engine()
    lines = [("dorota", "Raz."), ("marta", "Dwa.")] * 60  # about 10 minutes, mostly pauses
    tracemalloc.start()
    result = dialogue(engine, lines, pause_ms=5000, response_format=response_format)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    pcm = round(result.seconds * RATE) * 2
    assert peak < 1.5 * pcm  # the PCM once, plus the (smaller) encoded file

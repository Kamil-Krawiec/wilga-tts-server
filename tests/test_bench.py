"""Unit tests for scripts/bench.py: everything but the measuring itself, which runs on a stub."""

import asyncio
import importlib.util
from pathlib import Path

import pytest
from stub import StubModel, make_engine

from wilga_tts_server.config import ConfigError, Settings
from wilga_tts_server.synthesis import Engine

SCRIPT = Path(__file__).parent.parent / "scripts" / "bench.py"
spec = importlib.util.spec_from_file_location("bench", SCRIPT)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

Run = bench.Run


def test_texts_are_fixed_and_the_long_one_is_the_input_limit():
    assert list(bench.TEXTS) == ["short", "paragraph", "long"]
    assert len(bench.TEXTS["short"]) < 100
    assert 300 < len(bench.TEXTS["paragraph"]) < 600
    assert len(bench.TEXTS["long"]) == Settings().max_input_chars
    assert "\n\n" in bench.TEXTS["long"]  # paragraphs survive the line wrapping in the source
    assert "  " not in bench.TEXTS["long"]


def test_quick_skips_the_long_text_and_repeats_less():
    full, quick = bench.plan(quick=False), bench.plan(quick=True)
    assert full.texts == ("short", "paragraph", "long")
    assert quick.texts == ("short", "paragraph")
    assert quick.repeats < full.repeats
    assert quick.rounds < full.rounds
    assert full.concurrency == quick.concurrency == (1, 2, 4)


def test_parse_args():
    assert bench.parse_args([]).quick is False
    assert bench.parse_args(["--quick"]).quick is True
    assert bench.parse_args([]).engine == "wilga"
    assert bench.parse_args(["--engine", "piper"]).engine == "piper"


def test_cpu_model_from_proc_cpuinfo():
    x86 = "processor\t: 0\nvendor_id\t: AuthenticAMD\nmodel name\t: AMD EPYC 7B13\nflags\t: fpu\n"
    assert bench.cpu_model(x86) == "AMD EPYC 7B13"
    assert bench.cpu_model("processor\t: 0\nBogoMIPS\t: 50.00\n") is None


def test_disturbance_subtracts_this_process_and_reports_steal():
    # /proc/stat "cpu" ticks: user nice system idle iowait irq softirq steal guest guest_nice
    before = [100, 0, 50, 1000, 0, 0, 0, 10, 0, 0]
    after = [400, 0, 150, 1100, 5, 0, 0, 30, 0, 0]
    # 4 s busy on the machine, 3 s of it ours, during 2 s on 2 cores; 0.2 s stolen
    others, steal = bench.disturbance(before, after, own=3.0, wall=2.0, cores=2, hz=100)
    assert others == pytest.approx(0.25)
    assert steal == pytest.approx(0.05)
    assert bench.disturbance(before, after, own=4.5, wall=2.0, cores=2, hz=100)[0] == 0


def test_single_rows_take_the_median_per_text():
    results = {
        "short": [Run(0.2, 0.2, 2.0), Run(0.1, 0.1, 2.0), Run(0.9, 0.9, 2.0)],
        "paragraph": [Run(0.3, 3.0, 30.0)],
    }
    rows = bench.single_rows(results)
    assert rows == [
        ["short", str(len(bench.TEXTS["short"])), "2.00", "0.200", "0.200", "0.100", "10.0×"],
        [
            "paragraph",
            str(len(bench.TEXTS["paragraph"])),
            "30.00",
            "0.300",
            "3.000",
            "0.100",
            "10.0×",
        ],
    ]


def test_concurrency_rows():
    rounds = {
        1: [([Run(0.1, 1.0, 10.0)], 1.0), ([Run(0.2, 1.0, 10.0)], 1.0)],
        2: [([Run(0.1, 2.0, 10.0), Run(0.3, 2.0, 10.0)], 2.0)],
    }
    assert bench.concurrency_rows(rounds) == [
        ["1", "2", "1.00", "10.0×", "0.150", "0.200"],
        ["2", "1", "2.00", "10.0×", "0.200", "0.300"],
    ]


def test_table_is_markdown():
    assert bench.table(["A", "B"], [["1", "2"]]) == "| A | B |\n|---|---|\n| 1 | 2 |"


def test_measure_and_report_on_a_stub():
    engine, models = make_engine(delay=0.02, max_concurrent_synthesis=2)
    plan = bench.Plan(texts=("short",), repeats=1, rounds=1, concurrency=(1, 2))
    single, rounds = asyncio.run(bench.measure(engine, plan))
    assert models["pl"].max_running == 2  # the concurrent requests really overlapped
    assert [len(runs) for runs in single.values()] == [1]
    assert [len(runs) for runs, _ in rounds[2]] == [2]
    run = single["short"][0]
    assert 0 < run.first <= run.total
    assert run.audio == 0.1  # one sentence of the stub's 0.1 s
    text = bench.report({"Engine": "stub"}, single, rounds)
    assert "- Engine: stub" in text
    assert "| short |" in text
    assert "| 2 | 1 |" in text


@pytest.mark.parametrize(
    ("engine", "env", "languages", "voice"),
    [
        ("wilga", {}, ("pl",), "dorota"),
        ("wilga", {"LANGUAGES": "en,pl", "DEFAULT_VOICE": "emma"}, ("en", "pl"), "dorota"),
        ("piper", {"LANGUAGES": "pl,en", "DEFAULT_VOICE": "dorota"}, ("pl",), "gosia"),
    ],
)
def test_settings_pin_the_polish_voice(engine, env, languages, voice):
    settings = bench.bench_settings(engine, {"MAX_QUEUE": "4", **env})
    assert settings.languages == languages
    assert settings.default_voice == voice
    assert settings.max_queue == 4  # the rest still comes from the environment


def test_wilga_settings_require_polish():
    with pytest.raises(ConfigError, match="pl"):
        bench.bench_settings("wilga", {"LANGUAGES": "en"})


def load_stub(engine, env):
    """An engine on stub models with the benchmark's settings; Piper's stub has one voice."""
    loaded = {}

    def load_model(language, _settings):
        loaded[language] = StubModel(language)
        if engine == "piper":
            loaded[language].voices = ("gosia",)
            loaded[language].default_voice = "gosia"
        return loaded[language]

    stub = Engine(bench.bench_settings(engine, env), load_model=load_model)
    stub.load()
    return stub, loaded


def test_wilga_with_english_first_still_speaks_polish():
    engine, models = load_stub("wilga", {"LANGUAGES": "en,pl", "DEFAULT_VOICE": "emma"})
    plan = bench.Plan(texts=("short",), repeats=1, rounds=1, concurrency=(1,))
    asyncio.run(bench.measure(engine, plan))
    assert len(models["en"].calls) == 1  # the warm-up only
    assert {voice for _, voice, _ in models["pl"].calls[1:]} == {"dorota"}


def test_piper_loads_polish_once_whatever_the_environment():
    engine, models = load_stub("piper", {"LANGUAGES": "pl,en", "DEFAULT_VOICE": "dorota"})
    assert list(models) == ["pl"]
    assert engine.default_voice == "gosia"

"""Unit tests for scripts/bench.py: everything but the measuring itself, which runs on a stub."""

import asyncio
import importlib.util
from pathlib import Path

import pytest
from stub import make_engine

from wilga_tts_server.config import Settings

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
    engine, _ = make_engine()
    plan = bench.Plan(texts=("short",), repeats=1, rounds=1, concurrency=(1, 2))
    single, rounds = asyncio.run(bench.measure(engine, plan))
    assert [len(runs) for runs in single.values()] == [1]
    assert [len(runs) for runs, _ in rounds[2]] == [2]
    run = single["short"][0]
    assert 0 < run.first <= run.total
    assert run.audio == 0.1  # one sentence of the stub's 0.1 s
    text = bench.report({"Engine": "stub"}, single, rounds)
    assert "- Engine: stub" in text
    assert "| short |" in text
    assert "| 2 | 1 |" in text

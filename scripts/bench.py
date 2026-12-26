"""Benchmark of the synthesis engine. Run by hand, never in CI.

Requests go through the server's `Engine` (sentence split, semaphore, queue) in this process, so
the numbers are those of the server minus HTTP. With fixed Polish texts it measures, one request
at a time, the time to first audio, the total time and the real-time factor (RTF: synthesis time
divided by audio length); then the throughput of 1, 2 and 4 concurrent requests for the paragraph;
and the peak RAM of the process. It prints the hardware, versions, settings and load average,
then Markdown tables ready for docs/benchmarks.md.

    uv run scripts/bench.py                # full run
    uv run scripts/bench.py --quick        # shorter run for PRs: no 4096-character text
    uv run --with piper-tts==1.9.2 scripts/bench.py --engine piper   # the same with Piper

WILGA_THREADS, MAX_CONCURRENT_SYNTHESIS, MAX_QUEUE and DATA_DIR are read from the environment as
in the server (WILGA_THREADS also limits Piper's threads). The voice is pinned to `dorota`
(Wilga) or `gosia` (Piper), as the texts are Polish. LANGUAGES defaults to `pl` and must include
it; Piper loads its one Polish voice whatever LANGUAGES says.
"""

import argparse
import asyncio
import contextlib
import datetime
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import numpy as np
import wilga
from huggingface_hub import hf_hub_download

from wilga_tts_server.config import ConfigError, Settings
from wilga_tts_server.synthesis import SAMPLE_WIDTH, Engine, load_wilga

# Our own text (about the golden oriole, "wilga" in Polish), wrapped here only to fit the source;
# the blank lines separate paragraphs. Exactly 4096 characters: the default MAX_INPUT_CHARS.
_LONG = """
Wilga to średniej wielkości ptak śpiewający, którego samiec ma jaskrawożółte upierzenie i czarne
skrzydła. Mimo tak wyrazistych barw trudno go zobaczyć, bo większość czasu spędza wysoko w
koronach drzew. Znacznie łatwiej go usłyszeć: fletowy, melodyjny gwizd niesie się daleko po
lesie i parku. Wilgi przylatują do Polski późną wiosną, zwykle w maju, a już pod koniec lata
wyruszają w długą podróż do Afryki.

Gniazdo wilgi przypomina mały, starannie upleciony koszyk. Ptaki zawieszają je w rozwidleniu
cienkich gałęzi, często daleko od pnia, gdzie trudno dotrzeć drapieżnikom. Do budowy używają
traw, łyka i włókien roślinnych, a wnętrze wyściełają miękkim materiałem. Samica wysiaduje jaja
przez około dwa tygodnie, a potem oboje rodzice karmią młode owadami, gąsienicami i dojrzałymi
owocami.

W polskiej tradycji ludowej głos wilgi zapowiadał deszcz. Mówiono, że gdy w upalne popołudnie
słychać jej gwizd, trzeba szybko zbierać siano z łąki. Trudno powiedzieć, ile w tym prawdy, ale
obserwacja przyrody przez całe pokolenia pozwalała ludziom przewidywać pogodę bez żadnych
przyrządów. Dziś korzystamy z prognoz liczonych przez komputery, a mimo to wiele osób wciąż
patrzy w niebo, zanim wyjdzie z domu.

Ornitolodzy liczą ptaki na wiele sposobów. Jedną z najprostszych metod jest spacer wyznaczoną
trasą o świcie i zapisywanie każdego usłyszanego głosu. Wymaga to cierpliwości i dobrze
wyćwiczonego ucha, ponieważ w maju las jest pełen dźwięków. Coraz częściej pomagają w tym
nagrania i programy rozpoznające śpiew, lecz ostatnie słowo nadal należy do człowieka, który
potrafi odróżnić naśladowcę od prawdziwego śpiewaka.

Zmiany klimatu sprawiają, że wiele gatunków przylatuje wcześniej niż dawniej albo przesuwa swoje
zasięgi na północ. Dla ptaków wędrownych najważniejsze jest, aby przylot zbiegł się z obfitością
pokarmu. Jeśli gąsienice pojawią się zbyt wcześnie, pisklęta mogą nie mieć czym się żywić.
Dlatego długoletnie obserwacje, prowadzone przez naukowców i miłośników przyrody, są tak cenne
dla zrozumienia tego, co dzieje się w środowisku.

Każdy może przyczynić się do ochrony ptaków bez wychodzenia daleko z domu. Wystarczy zostawić w
ogrodzie kilka dzikich zakątków, posadzić rodzime krzewy owocowe i ograniczyć używanie środków
ochrony roślin. Zimą warto dokarmiać ptaki rozsądnie, a wiosną postawić płytkie poidło. Duże
szyby można oznaczyć naklejkami, które zmniejszają liczbę zderzeń. Takie drobne działania,
powtarzane przez wielu ludzi, naprawdę mają znaczenie.

Na koniec kilka słów o tym, jak słuchać przyrody. Najlepiej wybrać się do lasu wcześnie rano,
gdy powietrze jest chłodne, a ruch na drogach jeszcze niewielki. Warto na chwilę się zatrzymać,
zamknąć oczy i spróbować rozróżnić poszczególne głosy. Po kilku takich spacerach zaczynamy
rozpoznawać najczęstsze gatunki, a las przestaje być jednolitym szumem. Z czasem okazuje się, że
każdy poranek brzmi trochę inaczej.

Zimą las cichnie, ale nie zamiera. Sikory, kowaliki i dzięcioły przeszukują korę w poszukiwaniu
owadów, a stada czyżyków wędrują po olchach. Na śniegu łatwo odczytać ślady zwierząt, które w
innych porach roku pozostają niewidoczne. Krótki dzień zachęca do spokojnych obserwacji z okna,
przy karmniku, z kubkiem ciepłej herbaty w dłoni. To dobry czas, by przejrzeć notatki z lata i
zaplanować kolejne wyprawy.

Wiosną wszystko zaczyna się od nowa. Pierwsze skowronki śpiewają nad polami, gdy na miedzach
leży jeszcze szron, zaś żurawie klangorem ogłaszają powrót z zimowisk. Z każdym tygodniem
przybywa głosów, aż w końcu, w ciepły majowy poranek, z wysokich topoli odzywa się wilga. Dla
wielu obserwatorów to znak, że lato jest już naprawdę blisko i że warto znów wstawać przed
świtem.

Ten tekst powstał po to, aby sprawdzić, jak szybko serwer zamienia dłuższe pismo na mowę. Składa
się z wielu zdań o różnej długości, ze znakami interpunkcyjnymi i polskimi literami, tak jak
zwyczajny artykuł. Dzięki temu pomiar pokazuje nie tylko czas pierwszego dźwięku, ale też to,
jak serwer radzi sobie z tekstem o największej dozwolonej długości. Dziękujemy za wysłuchanie i
życzymy udanych spacerów.
"""


def _unwrap(text: str) -> str:
    return "\n\n".join(" ".join(paragraph.split()) for paragraph in text.strip().split("\n\n"))


LONG = _unwrap(_LONG)
TEXTS = {
    "short": "Dzień dobry, jutro rano spodziewamy się słonecznej pogody.",
    "paragraph": LONG.split("\n\n")[0],
    "long": LONG,
}
CONCURRENT_TEXT = "paragraph"

# Polish voices, pinned so the environment cannot switch the benchmark to another voice.
VOICES = {"wilga": "dorota", "piper": "gosia"}

# Piper voice for the comparison: the one piper-tts-http-server uses, pinned to a repo commit.
PIPER_REPO = "rhasspy/piper-voices"
PIPER_REVISION = "614fc090ceb399b07c52e6c9e4c8cc6523a44b9f"
PIPER_VOICE = "pl/pl_PL/gosia/medium/pl_PL-gosia-medium.onnx"


@dataclass(frozen=True)
class Plan:
    texts: tuple[str, ...]
    repeats: int  # sequential requests per text
    rounds: int  # rounds of concurrent requests per concurrency level
    concurrency: tuple[int, ...] = (1, 2, 4)


def plan(quick: bool) -> Plan:
    if quick:
        return Plan(texts=("short", "paragraph"), repeats=3, rounds=1)
    return Plan(texts=tuple(TEXTS), repeats=5, rounds=3)


@dataclass(frozen=True)
class Run:
    first: float  # seconds to the first audio chunk
    total: float  # seconds to the end of the stream
    audio: float  # seconds of audio


def bench_settings(engine: str, env) -> Settings:
    """The server's settings from `env`, with the engine's Polish voice pinned."""
    pinned = {"DEFAULT_VOICE": VOICES[engine]}
    if engine == "piper":
        pinned["LANGUAGES"] = "pl"  # one Polish voice; a second language would load it again
    settings = Settings.from_env({"LANGUAGES": "pl", **env, **pinned})
    if "pl" not in settings.languages:
        raise ConfigError("LANGUAGES must include pl: the benchmark texts are Polish")
    return settings


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Benchmark the synthesis engine (by hand).")
    parser.add_argument("--quick", action="store_true", help="shorter run, for PRs")
    parser.add_argument("--engine", choices=("wilga", "piper"), default="wilga")
    return parser.parse_args(argv)


# Measuring


async def request(engine: Engine, text: str) -> Run:
    start = time.perf_counter()
    first, size = None, 0
    stream = engine.synthesize(text, response_format="pcm")
    async with contextlib.aclosing(stream):
        async for chunk in stream:
            first = first or time.perf_counter() - start
            size += len(chunk)
    return Run(first, time.perf_counter() - start, size / SAMPLE_WIDTH / engine.sample_rate)


async def measure(
    engine: Engine, plan: Plan
) -> tuple[dict[str, list[Run]], dict[int, list[tuple[list[Run], float]]]]:
    """Sequential runs per text, then rounds of concurrent runs (with their wall time)."""
    single = {name: [] for name in plan.texts}
    for name in plan.texts:
        for _ in range(plan.repeats):
            single[name].append(await request(engine, TEXTS[name]))
    rounds = {n: [] for n in plan.concurrency}
    for n in plan.concurrency:
        for _ in range(plan.rounds):
            start = time.perf_counter()
            runs = await asyncio.gather(
                *(request(engine, TEXTS[CONCURRENT_TEXT]) for _ in range(n))
            )
            rounds[n].append((runs, time.perf_counter() - start))
    return single, rounds


class Piper:
    """A Piper voice behind the engine's `Model` interface, so both engines take the same path."""

    language = "pl"
    voices = (VOICES["piper"],)
    default_voice = VOICES["piper"]

    def __init__(self, settings: Settings) -> None:
        import onnxruntime
        from piper_tts import PiperConfig, PiperVoice

        model = hf_hub_download(
            PIPER_REPO, PIPER_VOICE, revision=PIPER_REVISION, cache_dir=settings.data_dir
        )
        config = hf_hub_download(
            PIPER_REPO, PIPER_VOICE + ".json", revision=PIPER_REVISION, cache_dir=settings.data_dir
        )
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = settings.wilga_threads  # as Wilga(threads=...) does
        session = onnxruntime.InferenceSession(model, options, providers=["CPUExecutionProvider"])
        config = PiperConfig.from_dict(json.loads(Path(config).read_text(encoding="utf-8")))
        self.sample_rate = config.sample_rate
        self._voice = PiperVoice(session=session, config=config)

    def speak(self, text: str, voice: str | None = None, **options) -> np.ndarray:
        # The benchmark uses default options only, so they are not mapped to Piper's.
        chunks = [chunk.audio_float_array for chunk in self._voice.synthesize(text)]
        return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


# The machine


def cpu_model(cpuinfo: str) -> str | None:
    """The CPU name from Linux's /proc/cpuinfo (x86 has it; many ARM kernels do not)."""
    for line in cpuinfo.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "model name":
            return value.strip()
    return None


def _cpu() -> str:
    try:
        if sys.platform == "darwin":
            return subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True
            ).stdout.strip()
        name = cpu_model(Path("/proc/cpuinfo").read_text())
    except OSError:
        name = None
    return name or platform.processor() or "unknown"


def _ram() -> str:
    try:
        return f"{os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2**30:.1f} GiB"
    except (AttributeError, ValueError, OSError):  # not on Windows
        return "unknown"


def _usable_cores() -> int:
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:
        return os.cpu_count() or 1


def peak_rss() -> str:
    """Peak resident memory of this process so far."""
    try:
        import resource
    except ImportError:  # Windows
        return "n/a"
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return f"{peak / (2**20 if sys.platform == 'darwin' else 2**10):.0f}"  # bytes on macOS


def proc_stat() -> list[int] | None:
    """The machine's CPU time counters, in ticks (Linux only)."""
    try:
        return [int(n) for n in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:]]
    except OSError:
        return None


def disturbance(before, after, own: float, wall: float, cores: int, hz: int):
    """Shares of the machine's CPU time during a run used by other processes and stolen by the
    hypervisor (a VPS neighbour). `own` is this process's CPU seconds over the same `wall`."""
    user, nice, system, _idle, _iowait, irq, softirq, steal = (
        b - a for a, b in zip(before[:8], after[:8], strict=True)
    )
    capacity = wall * cores
    busy = (user + nice + system + irq + softirq) / hz
    # max(): ticks are coarser than process_time, so an idle machine can come out slightly < 0
    return max(0.0, busy - own) / capacity, steal / hz / capacity


def loadavg() -> str:
    try:
        return " ".join(f"{load:.2f}" for load in os.getloadavg())
    except (AttributeError, OSError):
        return "n/a"


# Report


def _median(values) -> float:
    return statistics.median(values)


def single_rows(single: dict[str, list[Run]]) -> list[list[str]]:
    rows = []
    for name, runs in single.items():
        rtf = _median(run.total / run.audio for run in runs)
        rows.append(
            [
                name,
                str(len(TEXTS[name])),
                f"{_median(run.audio for run in runs):.2f}",
                f"{_median(run.first for run in runs):.3f}",
                f"{_median(run.total for run in runs):.3f}",
                f"{rtf:.3f}",
                f"{1 / rtf:.1f}×",
            ]
        )
    return rows


def concurrency_rows(rounds: dict[int, list[tuple[list[Run], float]]]) -> list[list[str]]:
    rows = []
    for n, results in rounds.items():
        runs = [run for round_runs, _ in results for run in round_runs]
        walls = [wall for _, wall in results]
        rows.append(
            [
                str(n),
                str(len(results)),
                f"{_median(walls):.2f}",
                f"{sum(run.audio for run in runs) / sum(walls):.1f}×",
                f"{_median(run.first for run in runs):.3f}",
                f"{max(run.first for run in runs):.3f}",
            ]
        )
    return rows


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(row) + " |" for row in [headers, *rows]]
    lines.insert(1, "|" + "---|" * len(headers))
    return "\n".join(lines)


def report(facts: dict[str, str], single, rounds) -> str:
    single_table = table(
        ["Text", "Characters", "Audio (s)", "First audio (s)", "Total (s)", "RTF", "Real time"],
        single_rows(single),
    )
    rounds_table = table(
        [
            "Concurrent requests",
            "Rounds",
            "Wall per round (s)",
            "Throughput (audio s per s)",
            "First audio, median (s)",
            "First audio, max (s)",
        ],
        concurrency_rows(rounds),
    )
    return "\n\n".join(
        [
            "\n".join(f"- {key}: {value}" for key, value in facts.items()),
            "One request at a time (medians):",
            single_table,
            f"Concurrent requests, each the {CONCURRENT_TEXT}:",
            rounds_table,
        ]
    )


def main(argv: list[str]) -> None:
    args = parse_args(argv)
    the_plan = plan(args.quick)
    try:
        settings = bench_settings(args.engine, os.environ)
    except ConfigError as error:
        sys.exit(str(error))
    if settings.max_queue < max(the_plan.concurrency):
        sys.exit(f"MAX_QUEUE must be at least {max(the_plan.concurrency)} for this benchmark")
    facts = {
        "Date": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "CPU": _cpu(),
        "Cores": f"{os.cpu_count()} logical, {_usable_cores()} usable by this process",
        "RAM": _ram(),
        "OS": platform.platform(),
        "Architecture": platform.machine(),
        "Python": platform.python_version(),
    }
    if args.engine == "piper":
        engine = Engine(settings, load_model=lambda _language, settings: Piper(settings))
        facts["Engine"] = (
            f"piper-tts {version('piper-tts')}, voice {PIPER_VOICE.rsplit('/', 1)[1]} "
            f"from {PIPER_REPO}@{PIPER_REVISION[:7]}, onnxruntime {version('onnxruntime')}"
        )
    else:
        engine = Engine(settings, load_model=load_wilga)
        model = hf_hub_download(wilga.REPO_ID, "pl/config.json", cache_dir=settings.data_dir)
        facts["Engine"] = (
            f"wilga {version('wilga')}, model {wilga.REPO_ID}@{Path(model).parts[-3][:7]}, "
            f"onnxruntime {version('onnxruntime')}"
        )
        source = "the voice's default" if settings.default_speed is None else "DEFAULT_SPEED"
        speed = settings.speed_for(settings.default_voice)
        facts["Speed"] = f"{speed:g} ({source})"  # Piper has no setting
    facts["Voice"] = settings.default_voice
    facts["Settings"] = (
        f"WILGA_THREADS={settings.wilga_threads}, "
        f"MAX_CONCURRENT_SYNTHESIS={settings.max_concurrent_synthesis}, "
        f"MAX_QUEUE={settings.max_queue}, LANGUAGES={','.join(settings.languages)}"
    )
    facts["Mode"] = (
        f"{'quick' if args.quick else 'full'}; runs per text: {the_plan.repeats}, "
        f"rounds per concurrency level: {the_plan.rounds}"
    )
    before, rss_imports = loadavg(), peak_rss()
    start = time.perf_counter()
    engine.load()
    facts["Model load and warm-up"] = f"{time.perf_counter() - start:.1f} s"
    rss_loaded = peak_rss()
    stat, cpu, wall = proc_stat(), time.process_time(), time.perf_counter()
    try:
        single, rounds = asyncio.run(measure(engine, the_plan))
    finally:
        engine.close()
    if stat:
        others, steal = disturbance(
            stat,
            proc_stat(),
            own=time.process_time() - cpu,
            wall=time.perf_counter() - wall,
            cores=os.cpu_count(),
            hz=os.sysconf("SC_CLK_TCK"),
        )
        facts["CPU used elsewhere during the measurement"] = (
            f"{others:.0%} by other processes, {steal:.0%} hypervisor steal"
        )
    facts["Peak RAM (MiB)"] = (
        f"{rss_imports} after imports, {rss_loaded} after model load, {peak_rss()} at the end"
    )
    facts["Load average (1, 5, 15 min)"] = f"{before} before, {loadavg()} after"
    print(report(facts, single, rounds))


if __name__ == "__main__":
    main(sys.argv[1:])

"""`wilga-tts-server --stdio`: MCP over stdin and stdout, through the SDK client, stubbed Wilga."""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

# The server with the stubbed engine. Its loading writes to stdout, as a library might: from
# Python, buffered, and natively, straight to file descriptor 1 (C code such as ONNX Runtime).
STDIO_SERVER = """
import os, sys
sys.path.insert(0, sys.argv[1])
from stub import VOICES, make_engine
from wilga_tts_server import __main__

VOICES["pl"] = ("dorota", "marta", "nela")

def logged(speak):
    def call(text, voice=None, **options):
        print("speed", options["speed"], file=sys.stderr, flush=True)
        return speak(text, voice, **options)
    return call

def engine(settings):
    engine, models = make_engine(
        load=False, output_dir=settings.output_dir, default_speed=settings.default_speed
    )
    load = engine.load
    def noisy_load():
        print("stray output while loading")
        os.write(1, b"native output while loading\\n")
        load()
        for model in models.values():
            model.speak = logged(model.speak)
    engine.load = noisy_load
    return engine

__main__.Engine = engine
__main__.main(["--stdio"])
"""


def stdio_server(tmp_path, **env):
    """The stubbed server over stdio; tee keeps a copy of everything it writes to stdout."""
    server = StdioServerParameters(
        command="sh",
        args=["-c", '"$0" "$@" | tee "$STDOUT_LOG"', sys.executable, "-c", STDIO_SERVER],
        env={
            "STDOUT_LOG": str(tmp_path / "stdout.log"),
            "OUTPUT_DIR": str(tmp_path / "output"),
            "PYTHONPATH": os.pathsep.join(sys.path),
            **env,
        },
    )
    server.args.append(str(Path(__file__).parent))
    return server


def test_stdio_serves_the_same_tools_with_only_the_protocol_on_stdout(tmp_path):
    stdout, stderr = tmp_path / "stdout.log", tmp_path / "stderr.log"
    server = stdio_server(tmp_path)

    async def scenario():
        with stderr.open("w") as errlog:
            async with Client(stdio_client(server, errlog=errlog)) as client:
                tools = await client.list_tools()
                spoken = await client.call_tool("speak", {"text": "Raz.", "filename": "intro"})
                return tools, spoken

    tools, spoken = asyncio.run(scenario())
    assert {tool.name for tool in tools.tools} == {"speak", "speak_dialogue", "list_voices"}
    assert not spoken.is_error
    assert json.loads(spoken.content[0].text)["path"] == str(tmp_path / "output/wilga-intro.wav")
    assert (tmp_path / "output/wilga-intro.wav").read_bytes().startswith(b"RIFF")
    lines = stdout.read_text().splitlines()
    assert lines and all(json.loads(line)["jsonrpc"] == "2.0" for line in lines)
    assert "stray output while loading" in stderr.read_text()
    assert "native output while loading" in stderr.read_text()


@pytest.mark.parametrize(
    ("env", "speeds"),  # nela, marta, then nela with `speed` in the call
    [({}, ["1.35", "1.1", "2.0"]), ({"DEFAULT_SPEED": "1.1"}, ["1.1", "1.1", "2.0"])],
)
def test_stdio_reads_each_voice_at_its_default_speed(tmp_path, env, speeds):
    stderr = tmp_path / "stderr.log"

    async def scenario():
        with stderr.open("w") as errlog:
            async with Client(stdio_client(stdio_server(tmp_path, **env), errlog=errlog)) as client:
                for voice, extra in (("nela", {}), ("marta", {}), ("nela", {"speed": 2})):
                    await client.call_tool("speak", {"text": "Raz.", "voice": voice, **extra})

    asyncio.run(scenario())
    log = stderr.read_text().splitlines()
    assert [line.split()[1] for line in log if line.startswith("speed ")] == speeds

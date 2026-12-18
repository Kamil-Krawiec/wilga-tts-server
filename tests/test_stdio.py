"""`wilga-tts-server --stdio`: MCP over stdin and stdout, through the SDK client, stubbed Wilga."""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

# The server with the stubbed engine. Its loading writes to stdout, as a library might: from
# Python, buffered, and natively, straight to file descriptor 1 (C code such as ONNX Runtime).
STDIO_SERVER = """
import os, sys
sys.path.insert(0, sys.argv[1])
from stub import make_engine
from wilga_tts_server import __main__

def engine(settings):
    engine = make_engine(load=False, output_dir=settings.output_dir)[0]
    load = engine.load
    def noisy_load():
        print("stray output while loading")
        os.write(1, b"native output while loading\\n")
        load()
    engine.load = noisy_load
    return engine

__main__.Engine = engine
__main__.main(["--stdio"])
"""


def test_stdio_serves_the_same_tools_with_only_the_protocol_on_stdout(tmp_path):
    stdout, stderr = tmp_path / "stdout.log", tmp_path / "stderr.log"
    # tee keeps a copy of everything the server writes to stdout.
    server = StdioServerParameters(
        command="sh",
        args=["-c", '"$0" "$@" | tee "$STDOUT_LOG"', sys.executable, "-c", STDIO_SERVER],
        env={
            "STDOUT_LOG": str(stdout),
            "OUTPUT_DIR": str(tmp_path / "output"),
            "PYTHONPATH": os.pathsep.join(sys.path),
        },
    )
    server.args.append(str(Path(__file__).parent))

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

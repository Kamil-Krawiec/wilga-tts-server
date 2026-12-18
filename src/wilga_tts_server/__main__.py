"""Start the HTTP server on HOST and PORT, on the socket systemd passes (`--sd-activate`), or the
MCP server over stdin and stdout (`--stdio`)."""

import argparse
import contextlib
import os
import socket
import sys

import uvicorn

from wilga_tts_server.api import create_app
from wilga_tts_server.config import Settings, is_loopback
from wilga_tts_server.mcp_server import create_mcp
from wilga_tts_server.synthesis import Engine

SD_LISTEN_FDS_START = 3  # systemd passes its first socket as file descriptor 3


class ActivatedSocket(socket.socket):
    """A socket systemd already listens on.

    asyncio calls listen() again; that is not needed and fails in some rootless containers
    (seen with the Piper TTS server's units, on which ours are based).
    """

    def listen(self, backlog: int = 0) -> None:
        pass


@contextlib.contextmanager
def stdout_to_stderr():
    """Points file descriptor 1 at stderr, so Python and native writes alike go there."""
    sys.stdout.flush()
    saved = os.dup(1)
    os.dup2(2, 1)
    try:
        yield
    finally:
        sys.stdout.flush()  # what Python buffered goes to stderr too, not to the protocol
        os.dup2(saved, 1)
        os.close(saved)


def serve_stdio(settings: Settings) -> None:
    """The MCP server over stdio: stdout carries only the protocol, logs go to stderr."""
    engine = Engine(settings)
    try:
        # The SDK diverts stdout only once it serves; loading comes before.
        with stdout_to_stderr():
            engine.load()
        create_mcp(engine)[0].run("stdio")
    finally:
        engine.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="wilga-tts-server",
        description="Polish and English TTS: the OpenAI Speech API and MCP over HTTP, "
        "or MCP over stdio. Settings are environment variables (see the docs).",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--sd-activate",
        action="store_true",
        help="serve on the socket systemd passes (socket activation) instead of HOST and PORT",
    )
    mode.add_argument(
        "--stdio",
        action="store_true",
        help="serve MCP over stdin and stdout for a local client instead of HTTP; no API key",
    )
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    if args.stdio:
        return serve_stdio(settings)
    if args.sd_activate:
        # family and type are read from the descriptor, so IPv4, IPv6 and dual-stack all work
        sock = ActivatedSocket(fileno=SD_LISTEN_FDS_START)
        # The socket's address decides whether the server may run without a key, not HOST.
        inet = sock.family in (socket.AF_INET, socket.AF_INET6)
        loopback = inet and is_loopback(sock.getsockname()[0])
        app = create_app(Engine(settings), loopback_only=loopback)
        uvicorn.Server(uvicorn.Config(app)).run(sockets=[sock])
    else:
        app = create_app(Engine(settings), loopback_only=is_loopback(settings.host))
        uvicorn.run(app, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()

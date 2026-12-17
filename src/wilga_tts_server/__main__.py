"""Start the HTTP server on PORT, or with `--sd-activate` on the socket systemd passes."""

import argparse
import socket

import uvicorn

from wilga_tts_server.api import create_app
from wilga_tts_server.config import Settings
from wilga_tts_server.synthesis import Engine

SD_LISTEN_FDS_START = 3  # systemd passes its first socket as file descriptor 3


class ActivatedSocket(socket.socket):
    """A socket systemd already listens on.

    asyncio calls listen() again; that is not needed and fails in some rootless containers
    (seen with the Piper TTS server's units, on which ours are based).
    """

    def listen(self, backlog: int = 0) -> None:
        pass


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="wilga_tts_server")
    parser.add_argument(
        "--sd-activate",
        action="store_true",
        help="serve on the socket systemd passes (socket activation) instead of PORT",
    )
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    app = create_app(Engine(settings))
    if args.sd_activate:
        # family and type are read from the descriptor, so IPv4, IPv6 and dual-stack all work
        sock = ActivatedSocket(fileno=SD_LISTEN_FDS_START)
        uvicorn.Server(uvicorn.Config(app)).run(sockets=[sock])
    else:
        uvicorn.run(app, host="0.0.0.0", port=settings.port)


if __name__ == "__main__":
    main()

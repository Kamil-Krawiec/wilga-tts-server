import uvicorn

from wilga_tts_server.api import create_app
from wilga_tts_server.config import Settings
from wilga_tts_server.synthesis import Engine


def main() -> None:
    settings = Settings.from_env()
    uvicorn.run(create_app(Engine(settings)), host="0.0.0.0", port=settings.port)


if __name__ == "__main__":
    main()

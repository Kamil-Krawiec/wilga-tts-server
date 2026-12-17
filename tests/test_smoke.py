import uvicorn

import wilga_tts_server
from wilga_tts_server import __main__


def test_version_is_set():
    assert wilga_tts_server.__version__


def test_main_serves_the_api_on_port(monkeypatch):
    served = []
    monkeypatch.setenv("PORT", "9123")
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: served.append((app, options)))
    __main__.main()
    [(app, options)] = served
    assert options == {"host": "0.0.0.0", "port": 9123}
    assert any(route.path == "/v1/audio/speech" for route in app.routes)

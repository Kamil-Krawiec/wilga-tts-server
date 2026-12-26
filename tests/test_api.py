"""HTTP API tests with a stubbed Wilga model (mp3/opus use the real ffmpeg)."""

import asyncio
import contextlib
import json
import logging
import re
import shutil
import subprocess

import httpx
import pytest
import stub
from fastapi.testclient import TestClient
from stub import GAP, RATE, make_engine

from wilga_tts_server.api import create_app

KEY = "test-key_0123456789"
SECRET = "Tajny tekst."  # request text that must never show up in logs or error bodies


def make_client(api_key=KEY, headers=None, **settings):
    engine, models = make_engine(load=False, api_key=api_key, **settings)
    client = TestClient(create_app(engine), headers=headers)
    return client, engine, models


@pytest.fixture
def client():
    client, _, models = make_client(headers={"Authorization": f"Bearer {KEY}"})
    with client:
        client.models = models
        yield client


@pytest.fixture
def anonymous():
    with make_client()[0] as client:
        yield client


def speak(client, path="/v1/audio/speech", **body):
    return client.post(path, json={"model": "tts-1", "voice": "dorota", "input": "Raz.", **body})


def last_call(client, language="pl"):
    return client.models[language].calls[-1]


# Speech


def test_speech_streams_wav_one_chunk_per_sentence(client):
    with client.stream(
        "POST", "/v1/audio/speech", json={"model": "tts-1", "voice": "marta", "input": "Raz. Dwa."}
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"] == "audio/wav"
        chunks = list(response.iter_raw())
    assert len(chunks) == 2  # sentence by sentence, not buffered into one body
    assert chunks[0][:4] == b"RIFF"
    assert len(b"".join(chunks)) == 44 + (2 * RATE // 10 + GAP) * 2  # 0.15 s between sentences
    assert last_call(client)[1] == "marta"


def test_speed_is_the_default_speed_unless_the_request_sends_one(client):
    assert speak(client).status_code == 200
    assert last_call(client)[2]["speed"] == 1.1
    assert speak(client, speed=None).status_code == 200
    assert last_call(client)[2]["speed"] == 1.1
    assert speak(client, speed=1.0).status_code == 200
    assert last_call(client)[2]["speed"] == 1.0
    assert last_call(client)[2]["sentence_gap"] == 0.15


@pytest.mark.parametrize(
    ("settings", "body", "speed"),
    [
        ({}, {"voice": "nela"}, 1.35),
        ({}, {"voice": "nela", "speed": None}, 1.35),
        ({}, {"voice": "marta"}, 1.1),
        ({}, {"voice": "nela", "speed": 1.0}, 1.0),
        ({"default_speed": 1.1}, {"voice": "nela"}, 1.1),
        ({"default_speed": 0.9}, {"voice": "nela"}, 0.9),
        ({"default_speed": 0.9}, {"voice": "nela", "speed": 2}, 2.0),
        ({"voice_aliases": {"alloy": "nela"}}, {"voice": "alloy"}, 1.35),
        ({"default_voice": "nela"}, {"voice": "onyx"}, 1.35),
    ],
)
def test_speed_of_the_request_then_default_speed_then_the_voice(monkeypatch, settings, body, speed):
    monkeypatch.setitem(stub.VOICES, "pl", ("dorota", "marta", "nela"))
    client, _, models = make_client(headers={"Authorization": f"Bearer {KEY}"}, **settings)
    with client:
        assert speak(client, **body).status_code == 200
    assert models["pl"].calls[-1][2]["speed"] == speed


def test_route_alias_and_options_pass_through(client):
    response = speak(client, "/audio/speech", speed=2, pitch_shift=0.1, sentence_gap=0.5)
    assert response.status_code == 200
    assert last_call(client)[2] == {
        "speed": 2.0,
        "pitch_shift": 0.1,
        "pitch_range": 1.0,
        "sentence_gap": 0.5,
    }


@pytest.mark.parametrize(
    ("formats", "media_type", "magic"),
    [
        ({"response_format": "pcm"}, "audio/pcm", b""),
        ({"format": "pcm"}, "audio/pcm", b""),
        ({"response_format": "wav", "format": "pcm"}, "audio/wav", b"RIFF"),
        ({"response_format": "mp3"}, "audio/mpeg", b""),
        ({"response_format": "opus"}, "audio/ogg", b"OggS"),
    ],
)
def test_formats(client, formats, media_type, magic):
    response = speak(client, **formats)
    assert response.status_code == 200
    assert response.headers["content-type"] == media_type
    assert response.content.startswith(magic) and len(response.content) > 100


def test_model_is_the_voice_when_voice_is_missing(client):
    response = client.post("/v1/audio/speech", json={"model": "emma", "input": "Hello."})
    assert response.status_code == 200
    assert last_call(client, "en")[:2] == ("Hello.", "emma")


def test_model_id_without_voice_is_the_default_voice(client):
    response = client.post("/v1/audio/speech", json={"model": "wilga", "input": "Raz."})
    assert response.status_code == 200
    assert last_call(client)[:2] == ("Raz.", "marta")


def test_model_ids_of_the_models_list_are_not_voices(client):
    for model in client.get("/v1/models").json()["data"]:
        response = client.post("/v1/audio/speech", json={"model": model["id"], "input": "Raz."})
        assert response.status_code == 200, model


def test_voice_wins_over_model(client):
    assert speak(client, model="wilga", voice="dorota").status_code == 200
    assert last_call(client)[1] == "dorota"
    assert speak(client, model="dorota", voice="marta").status_code == 200
    assert last_call(client)[1] == "marta"


def test_openai_voice_maps_to_default_voice(client):
    assert speak(client, voice="alloy").status_code == 200
    assert last_call(client)[1] == "marta"


def test_openai_voice_as_model_without_voice_maps_to_default_voice(client):
    response = client.post("/v1/audio/speech", json={"model": "nova", "input": "Raz."})
    assert response.status_code == 200
    assert last_call(client)[1] == "marta"


def test_default_voice_setting_is_used_for_the_model_id_and_openai_names():
    client, _, models = make_client(
        headers={"Authorization": f"Bearer {KEY}"}, default_voice="dorota"
    )
    with client:
        client.post("/v1/audio/speech", json={"model": "wilga", "input": "Raz."})
        assert models["pl"].calls[-1][1] == "dorota"
        speak(client, voice="alloy")
        assert models["pl"].calls[-1][1] == "dorota"


def test_unknown_voice_is_404(client):
    response = speak(client, voice="nobody")
    assert response.status_code == 404
    assert "nobody" in response.json()["detail"]


def test_unknown_model_without_voice_is_404(client):
    response = client.post("/v1/audio/speech", json={"model": "tts-1", "input": "Raz."})
    assert response.status_code == 404
    assert "tts-1" in response.json()["detail"]


def test_model_id_as_voice_is_404(client):
    response = speak(client, voice="wilga")
    assert response.status_code == 404
    assert "wilga" in response.json()["detail"]


@pytest.fixture
def aliased():
    client, _, models = make_client(
        headers={"Authorization": f"Bearer {KEY}"},
        voice_aliases={"alloy": "dorota", "echo": "emma"},
    )
    with client:
        client.models = models
        yield client


def test_alias_maps_an_openai_voice_to_its_voice(aliased):
    assert speak(aliased, voice="alloy").status_code == 200
    assert last_call(aliased)[1] == "dorota"
    assert speak(aliased, voice="echo").status_code == 200
    assert last_call(aliased, "en")[1] == "emma"


def test_alias_applies_to_an_openai_voice_sent_as_model(aliased):
    response = aliased.post("/v1/audio/speech", json={"model": "alloy", "input": "Raz."})
    assert response.status_code == 200
    assert last_call(aliased)[1] == "dorota"


def test_openai_voice_without_alias_still_gets_the_default_voice(aliased):
    assert speak(aliased, voice="onyx").status_code == 200
    assert last_call(aliased)[1] == "marta"


def test_aliases_leave_wilga_voices_and_the_model_id_alone(aliased):
    assert speak(aliased, voice="marta").status_code == 200
    assert last_call(aliased)[1] == "marta"
    response = aliased.post("/v1/audio/speech", json={"model": "wilga", "input": "Raz."})
    assert response.status_code == 200
    assert last_call(aliased)[1] == "marta"
    assert speak(aliased, voice="nobody").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"response_format": "aac"},
        {"response_format": "flac"},
        {"input": ""},
        {"input": "x" * 4097},
        {"speed": 5},
        {"speed": "fast"},
        {"input": 5},
        {"model": None},
    ],
)
def test_invalid_request_is_400(client, body):
    assert speak(client, **body).status_code == 400


@pytest.mark.parametrize(
    "body",
    [
        {"input": f"Longword {SECRET}"},  # word too long, raised by the first sentence
        {"input": [SECRET]},  # wrong type: FastAPI would echo it in a 422
        {"input": SECRET, "model": None},
    ],
)
def test_errors_do_not_echo_or_log_request_text(client, caplog, body):
    with caplog.at_level(logging.DEBUG):
        response = speak(client, **body)
    assert response.status_code == 400
    assert "Tajny" not in response.text
    assert "Tajny" not in caplog.text


def test_queue_full_is_503_with_retry_after():
    engine, _ = make_engine(delay=0.05, max_queue=1, api_key=KEY)
    engine.load()  # ASGITransport does not run the lifespan
    transport = httpx.ASGITransport(app=create_app(engine))
    body = {"model": "tts-1", "voice": "dorota"}

    async def scenario():
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {KEY}"}
        ) as client:
            long = asyncio.create_task(
                client.post("/v1/audio/speech", json={**body, "input": "Raz. Dwa. Trzy."})
            )
            await asyncio.sleep(0.02)  # the long request holds the only slot
            busy = await client.post("/v1/audio/speech", json={**body, "input": "Cztery."})
            return busy, await long

    busy, long = asyncio.run(scenario())
    assert busy.status_code == 503
    assert busy.headers["retry-after"] == "1"
    assert long.status_code == 200


def call_asgi(app, body, spec_version="2.4", disconnect_after=None):
    """POST `body` to the speech endpoint the way a server would; the messages sent back.

    With `disconnect_after` (seconds) the client goes away mid-stream: ASGI 2.4 servers report
    that by failing `send`, older ones with an `http.disconnect` message.
    """
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": spec_version},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/audio/speech",
        "raw_path": b"/v1/audio/speech",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"authorization", f"Bearer {KEY}".encode()),
            (b"content-type", b"application/json"),
        ],
        "client": ("127.0.0.1", 1234),
        "server": ("test", 80),
    }
    request = json.dumps({"model": "tts-1", "voice": "dorota", **body}).encode()

    async def scenario():
        sent = []
        received = [{"type": "http.request", "body": request, "more_body": False}]

        async def receive():
            if received:
                return received.pop()
            if disconnect_after is None:
                await asyncio.Event().wait()  # the client stays
            await asyncio.sleep(disconnect_after)
            return {"type": "http.disconnect"}

        async def send(message):
            if disconnect_after is not None and spec_version == "2.4":
                if message["type"] == "http.response.body":
                    raise OSError("client disconnected")
            sent.append(message)

        with contextlib.suppress(Exception):
            await app(scope, receive, send)
        return sent

    return asyncio.run(scenario())


@pytest.mark.parametrize("response_format", ["wav", "mp3"])
@pytest.mark.parametrize("spec_version", ["2.3", "2.4"])
def test_client_disconnect_frees_queue_slot(response_format, spec_version):
    """The response is abandoned mid-stream; the stream gives its queue slot back at once."""
    engine, models = make_engine(delay=0.02, max_queue=1, api_key=KEY)
    engine.load()
    sentences = 20  # ffmpeg holds back the first few of these short stub sentences
    body = {"input": " ".join(["Zdanie."] * sentences), "response_format": response_format}
    sent = call_asgi(create_app(engine), body, spec_version, disconnect_after=0.03)
    assert sent[0]["status"] == 200
    assert len(models["pl"].calls) < 1 + sentences  # warm-up + sentences: synthesis stopped early
    assert engine._in_progress == 0


@pytest.mark.parametrize("response_format", ["wav", "mp3"])
def test_mid_stream_error_does_not_end_the_response_cleanly(response_format):
    """A later sentence fails after headers: the client must see a broken stream, not EOF."""
    engine, _ = make_engine(api_key=KEY)
    engine.load()
    body = {"input": "Raz. Longword.", "response_format": response_format}
    sent = call_asgi(create_app(engine), body)
    assert sent[0]["status"] == 200
    assert not any(message.get("more_body") is False for message in sent)
    assert engine._in_progress == 0


# Discovery


def test_voices_list_language(client):
    assert client.get("/v1/audio/voices").json() == {
        "voices": [
            {"id": "dorota", "name": "dorota", "language": "pl"},
            {"id": "marta", "name": "marta", "language": "pl"},
            {"id": "emma", "name": "emma", "language": "en"},
        ]
    }


def test_models_in_openai_format(client):
    response = client.get("/v1/models").json()
    assert response["object"] == "list"
    assert [model["id"] for model in response["data"]] == ["wilga"]
    assert response["data"][0]["object"] == "model"


def test_audio_models_for_open_webui(client):
    assert client.get("/v1/audio/models").json() == {"models": [{"id": "wilga"}]}


# Auth (as in piper-tts-http-server)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/v1/audio/speech"),
        ("POST", "/audio/speech"),
        ("GET", "/v1/audio/voices"),
        ("GET", "/v1/models"),
        ("GET", "/v1/audio/models"),
        ("GET", "/docs"),
        ("GET", "/openapi.json"),
    ],
)
def test_routes_require_api_key(anonymous, method, path):
    response = anonymous.request(method, path)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("path", ["/docs", "/openapi.json"])
def test_documentation_with_valid_key(anonymous, path):
    response = anonymous.get(path, headers={"Authorization": f"Bearer {KEY}"})
    assert response.status_code == 200


def test_healthz_is_503_until_models_are_loaded_and_after_close():
    client, engine, _ = make_client()
    assert client.get("/healthz").status_code == 503  # lifespan not run: nothing loaded
    with client:
        assert client.get("/healthz").status_code == 200
    engine.close()
    response = client.get("/healthz")
    assert response.status_code == 503
    assert response.json() == {"detail": "Models are not loaded"}


def test_healthz_is_public(anonymous):
    response = anonymous.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("value", ["", "Bearer", "Basic invalid", "Bearer incorrect"])
def test_invalid_authorization_returns_generic_challenge(anonymous, value):
    response = anonymous.get("/v1/audio/voices", headers={"Authorization": value})
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json() == {"detail": "Invalid or missing API key"}


def test_bearer_scheme_is_case_insensitive_and_key_is_not_logged(anonymous, caplog):
    with caplog.at_level(logging.DEBUG):
        response = anonymous.get("/v1/models", headers={"Authorization": f"bEaReR {KEY}"})
    assert response.status_code == 200
    assert KEY not in caplog.text
    assert KEY not in response.text


def test_duplicate_authorization_headers_are_rejected(anonymous):
    headers = [("Authorization", f"Bearer {KEY}")] * 2
    assert anonymous.get("/v1/audio/voices", headers=headers).status_code == 401


@pytest.mark.parametrize("api_key", ["", "  ", "invalid key"])
def test_missing_or_invalid_key_fails_closed_but_keeps_liveness(api_key):
    client, _, _ = make_client(api_key=api_key, headers={"Authorization": f"Bearer {api_key}"})
    with client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/v1/audio/voices").status_code == 503
        assert client.post("/v1/audio/speech").status_code == 503


# Without API_KEY: keyless on loopback only (which HOST counts is tested in test_smoke.py)


def keyless(loopback_only=True, base_url="http://127.0.0.1:8000", api_key=""):
    engine, models = make_engine(load=False, api_key=api_key)
    return TestClient(create_app(engine, loopback_only=loopback_only), base_url=base_url)


def test_no_key_on_a_loopback_address_needs_no_key():
    with keyless() as client:
        assert client.get("/v1/audio/voices").status_code == 200
        assert speak(client).content.startswith(b"RIFF")


def test_the_app_alone_needs_a_key_even_with_a_loopback_host_header():
    # An ASGI server (uvicorn --factory, gunicorn) may bind the app to any address and passes
    # on whatever Host a remote client sends, so only our own start can vouch for loopback.
    engine, _ = make_engine(load=False, api_key="")  # HOST is 127.0.0.1 by default
    with TestClient(create_app(engine), base_url="http://localhost:8000") as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/v1/models").status_code == 503
        assert speak(client).status_code == 503


def test_an_invalid_key_on_loopback_still_fails_closed():
    with keyless(api_key="invalid key") as client:
        assert client.get("/v1/audio/voices").status_code == 503


def test_a_set_key_is_required_on_loopback_too():
    with keyless(api_key=KEY) as client:
        assert client.get("/v1/audio/voices").status_code == 401


def test_serving_without_a_key_is_logged_at_startup(caplog):
    with caplog.at_level(logging.WARNING):
        keyless()
    assert "API_KEY is not set: serving without a key, to this machine only" in caplog.text
    caplog.clear()
    keyless(loopback_only=False)
    keyless(api_key=KEY)
    assert "API_KEY" not in caplog.text


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1:8000",
        "127.0.0.1",
        "127.0.0.1:65535",
        "localhost:8000",
        "LocalHost",
        "[::1]:8000",
        "[::1]",
    ],
)
def test_without_key_loopback_host_headers_pass(host):
    with keyless() as client:
        assert client.get("/v1/models", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    "host",
    [
        "evil.example.com:8000",
        "evil.example.com",
        "localhost.evil.example.com",
        "",
        "[::1",
        "::1",
        "localhost:bad",
        "localhost:",
        "localhost:0",
        "localhost:65536",
        "localhost:123456",
        "localhost/path",
        "example.org@localhost",
        "localhost:8000:8000",
        "[127.0.0.1]",
        "[localhost]",
    ],
)
def test_without_key_other_host_headers_are_refused(host):
    # A page whose name was rebound to 127.0.0.1 reaches the server with its own name as Host.
    with keyless() as client:
        response = client.get("/v1/audio/voices", headers={"Host": host})
        assert response.status_code == 403
        assert response.json() == {"detail": "Host is not allowed"}
        body = {"model": "wilga", "input": "Raz."}
        assert client.post("/v1/audio/speech", json=body, headers={"Host": host}).status_code == 403
        assert client.get("/playground", headers={"Host": host}).status_code == 200  # no data


def test_without_key_a_cross_site_page_cannot_make_the_server_speak():
    # A page on another site, at its real address, sends a loopback Host. Without CORS it can
    # only send "simple" requests (no JSON content type, no preflight), which are refused before
    # any synthesis; a JSON request needs a preflight, which gets no CORS headers.
    engine, models = make_engine(load=False, api_key="")
    app = create_app(engine, loopback_only=True)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        body = '{"model": "wilga", "input": "Raz."}'
        origin = {"Origin": "https://evil.example.com"}
        for content_type in ["text/plain", "application/x-www-form-urlencoded"]:
            headers = {**origin, "Content-Type": content_type}
            assert client.post("/v1/audio/speech", content=body, headers=headers).status_code == 400
        preflight = {**origin, "Access-Control-Request-Method": "POST"}
        response = client.options("/v1/audio/speech", headers=preflight)
        assert "access-control-allow-origin" not in response.headers
        assert [len(model.calls) for model in models.values()] == [1, 1]  # the warm-ups only


# Playground


def test_playground_is_public_and_self_contained(anonymous):
    response = anonymous.get("/playground")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "connect-src 'self'" in csp
    html = response.text
    # Nothing is loaded from elsewhere, so it works offline: no URL with a scheme, no
    # protocol-relative URL, no external script, style or font.
    assert not re.search(r"(https?:)?//[a-z0-9]", html, re.IGNORECASE)
    assert "<script src" not in html and '<link rel="stylesheet"' not in html
    assert "@import" not in html and not re.search(r"\burl\(", html)  # CSS url()
    # It uses the existing endpoints, relative to its own address.
    assert '"v1/audio/voices"' in html and '"v1/audio/speech"' in html


def test_root_redirects_to_the_playground_without_a_key(anonymous):
    response = anonymous.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "playground"
    assert anonymous.get("/").url.path == "/playground"
    assert anonymous.post("/").status_code == 401  # only the GET is public


def test_root_redirects_without_key_whatever_the_host():
    # Like /playground, the redirect holds no data, so the keyless Host check does not apply.
    with keyless() as client:
        response = client.get("/", headers={"Host": "evil.example.com"}, follow_redirects=False)
        assert response.status_code == 307


def test_playground_is_only_a_get(anonymous):
    assert anonymous.post("/playground").status_code == 401


# Runs the playground's script on a stand-in for the page, moving the speed slider once.
PLAYGROUND_PROBE = r"""
const page = require("fs").readFileSync(0, "utf8");
const script = page.match(/<script>([\s\S]*)<\/script>/)[1];
const elements = {};
const element = () => ({
  value: "", textContent: "", length: 1, listeners: [], classList: { toggle() {} },
  append() {}, setAttribute() {},
  addEventListener(type, run) { if (type === "input") this.listeners.push(run); },
});
const $ = (id) => (elements[id] ??= element());
const run = new Function("document", "fetch", "location", script + "\nreturn body;");
const body = run(
  { getElementById: $, createElement: element },
  async () => ({ ok: true, json: async () => ({ voices: [] }) }),
  { href: "http://test/playground" },
);
const seen = () => [body().speed ?? null, $("speed-value").textContent, $("curl").textContent];
$("speed").value = "1.1";
const untouched = seen();
$("speed").value = "1.5";
for (const listener of $("speed").listeners) listener();
console.log(JSON.stringify([untouched, seen()]));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_playground_sends_no_speed_until_the_slider_is_moved(anonymous):
    out = subprocess.run(
        ["node", "-e", PLAYGROUND_PROBE],
        input=anonymous.get("/playground").text,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    untouched, moved = json.loads(out)
    assert untouched[:2] == [None, "default"] and '"speed"' not in untouched[2]
    assert moved[:2] == [1.5, "1.5"] and '"speed":1.5' in moved[2]

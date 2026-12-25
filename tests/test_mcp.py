"""MCP tests through the SDK client, with a stubbed Wilga model (mp3/opus use the real ffmpeg)."""

import asyncio
import base64
import contextlib
import errno
import io
import json
import logging
import os
import time
import wave
from pathlib import Path

import httpx2
import pytest
import stub
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.shared.exceptions import MCPError
from stub import GAP, RATE, make_engine

from wilga_tts_server import mcp_server
from wilga_tts_server.api import create_app
from wilga_tts_server.mcp_server import CheckOrigin, file_stem, remove_old_files, save, truncate

KEY = "test-key_0123456789"
AUTH = {"Authorization": f"Bearer {KEY}"}
SECRET = "Tajny tekst."  # request text that must never show up in logs
# A JSON-RPC message the endpoint answers without a session (stateless mode).
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", **AUTH}


@pytest.fixture
def output(tmp_path):
    return tmp_path / "output"


def make_app(output_dir, **settings):
    engine, models = make_engine(load=False, api_key=KEY, output_dir=output_dir, **settings)
    return create_app(engine), engine, models


@contextlib.asynccontextmanager
async def connect(app):
    """An SDK client talking Streamable HTTP to `app`, with the app's lifespan running."""
    async with app.router.lifespan_context(app):
        http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), headers=AUTH)
        async with http, Client(streamable_http_client("http://test/mcp", http_client=http)) as c:
            yield c


def call(app, tool, arguments=None):
    async def scenario():
        async with connect(app) as client:
            return await client.call_tool(tool, arguments or {})

    return asyncio.run(scenario())


def speak(output_dir, arguments, **settings):
    return call(make_app(output_dir, **settings)[0], "speak", {"text": "Raz. Dwa.", **arguments})


def basename(info):
    """The file name in the `path` of a `speak` result."""
    return os.path.basename(json.loads(info)["path"])


def server_logs(caplog):
    """Captured log text without the test client's own records (it logs what it sends)."""
    return "\n".join(
        record.getMessage() for record in caplog.records if not record.name.startswith("mcp.client")
    )


def wav_frames(data):
    with wave.open(io.BytesIO(data)) as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, RATE)
        return f.getnframes()


# Tools


def test_lists_the_tools_with_server_name(output):
    async def scenario():
        async with connect(make_app(output)[0]) as client:
            return await client.list_tools(), client.server_info

    tools, info = asyncio.run(scenario())
    assert {tool.name for tool in tools.tools} == {"speak", "list_voices", "speak_dialogue"}
    speak_tool = next(tool for tool in tools.tools if tool.name == "speak")
    assert set(speak_tool.input_schema["properties"]) == {
        "text",
        "voice",
        "speed",
        "format",
        "filename",
        "sound_seed",
    }
    assert speak_tool.input_schema["required"] == ["text"]
    assert info.name == "wilga-tts"


def test_list_voices_has_languages_descriptions_samples_and_default(output):
    result = call(make_app(output, default_voice="dorota")[0], "list_voices")
    assert not result.is_error
    samples = "https://github.com/Kamil-Krawiec/wilga-tts-server/blob/master/docs/samples"
    assert result.structured_content == {
        "default_voice": "dorota",
        "voices": [
            {
                "id": "dorota",
                "language": "pl",
                "description": "mature woman",
                "sample": f"{samples}/pl-dorota.mp3",
            },
            {
                "id": "marta",
                "language": "pl",
                "description": "woman, warm",
                "sample": f"{samples}/pl-marta.mp3",
            },
            {
                "id": "emma",
                "language": "en",
                "description": "woman",
                "sample": f"{samples}/en-emma.mp3",
            },
        ],
    }


def test_every_voice_in_the_readme_has_a_description_and_a_sample():
    samples = Path(__file__).parent.parent / "docs" / "samples"
    for voice in mcp_server.DESCRIPTIONS:
        assert len(list(samples.glob(f"*-{voice}.mp3"))) == 1


# Audio modes


def test_file_mode_saves_a_complete_wav_and_describes_it(output):
    app, _, models = make_app(output)
    result = call(app, "speak", {"text": "Raz. Dwa.", "speed": 2, "filename": "intro"})
    assert not result.is_error
    assert [block.type for block in result.content] == ["text"]
    info = json.loads(result.content[0].text)
    assert info == {
        "path": str(output / "wilga-intro.wav"),
        "duration_seconds": 0.35,
        "voice": "marta",
        "format": "wav",
        "warnings": [],
    }
    assert os.listdir(output) == ["wilga-intro.wav"]
    assert wav_frames((output / "wilga-intro.wav").read_bytes()) == 2 * RATE // 10 + GAP
    assert models["pl"].calls[-1][2]["speed"] == 2.0


def test_speak_uses_the_default_speed_without_one(output):
    app, _, models = make_app(output, default_speed=1.3)
    assert not call(app, "speak", {"text": "Raz."}).is_error
    assert models["pl"].calls[-1][2]["speed"] == 1.3


def test_path_is_on_the_host_when_output_host_dir_is_set(output):
    result = speak(output, {"filename": "intro"}, output_host_dir="/home/me/wilga/output/")
    assert json.loads(result.content[0].text)["path"] == "/home/me/wilga/output/wilga-intro.wav"
    assert os.listdir(output) == ["wilga-intro.wav"]


def test_relative_output_dir_gives_an_absolute_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = speak(Path("out"), {"filename": "intro"})
    assert json.loads(result.content[0].text)["path"] == str(tmp_path / "out" / "wilga-intro.wav")


def test_file_mode_without_filename_gets_a_unique_name(output):
    first = basename(speak(output, {}).content[0].text)
    second = json.loads(speak(output, {"voice": "emma", "text": "One."}).content[0].text)
    second["path"] = os.path.basename(second["path"])
    assert first != second["path"]
    assert first.startswith("wilga-") and first.endswith(".wav")
    assert second["voice"] == "emma"
    assert sorted(os.listdir(output)) == sorted([first, second["path"]])


def test_inline_mode_returns_audio_and_writes_nothing(output):
    result = speak(output, {"filename": "x"}, mcp_audio_mode="inline")
    assert not result.is_error
    [audio] = result.content
    assert audio.type == "audio" and audio.mime_type == "audio/wav"
    assert wav_frames(base64.b64decode(audio.data)) == 2 * RATE // 10 + GAP
    assert not output.exists()


def test_both_mode_saves_and_returns_the_same_audio(output):
    result = speak(output, {"format": "mp3"}, mcp_audio_mode="both")
    text, audio = result.content
    path = json.loads(text.text)["path"]
    assert audio.mime_type == "audio/mpeg"
    assert base64.b64decode(audio.data) == (output / path).read_bytes()


@pytest.mark.parametrize(
    ("arguments", "name", "magic"),
    [
        ({"format": "opus", "filename": "a"}, "wilga-a.opus", b"OggS"),
        ({"format": "pcm", "filename": "a"}, "wilga-a.pcm", b""),
        ({"filename": "a.MP3"}, "wilga-a.mp3", b"ID3"),  # format from the extension
        ({"format": "wav", "filename": "a.mp3"}, "wilga-a.wav", b"RIFF"),  # format wins
        ({"filename": "a.txt"}, "wilga-a-txt.wav", b"RIFF"),  # not an audio extension
    ],
)
def test_format_decides_the_extension(output, arguments, name, magic):
    result = speak(output, arguments)
    assert basename(result.content[0].text) == name
    assert (output / name).read_bytes().startswith(magic)


# Errors


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"voice": "nobody"}, "unknown voice"),
        ({"format": "aac"}, "response_format must be one of"),
        ({"text": ""}, "nothing to pronounce"),
        ({"speed": 0}, "speed must be between"),
        ({"text": f"Longword {SECRET}"}, "word too long"),
    ],
)
def test_invalid_arguments_are_tool_errors_and_write_nothing(output, caplog, arguments, message):
    with caplog.at_level(logging.DEBUG):
        result = speak(output, arguments)
    assert result.is_error
    assert message in result.content[0].text
    assert "Tajny" not in result.content[0].text
    assert "Tajny" not in server_logs(caplog)
    assert not output.exists()


def test_long_text_is_cut_between_words_with_a_warning(output):
    result = speak(output, {"text": "Raz dwa. " * 500}, max_input_chars=100)
    assert not result.is_error
    info = json.loads(result.content[0].text)
    assert info["warnings"] == [
        "text has 4500 characters, more than 100: only the first 98 were spoken"
    ]


@pytest.mark.parametrize(
    ("text", "limit", "cut"),
    [
        ("Raz dwa trzy", 12, "Raz dwa trzy"),
        ("Raz dwa trzy", 7, "Raz dwa"),
        ("Raz dwa trzy", 8, "Raz dwa"),
        ("Raz dwa trzy", 6, "Raz"),
        ("Razdwatrzy", 4, "Razd"),
        (" abcdefg", 5, " abcd"),
        ("   abc def", 5, "   ab"),
    ],
)
def test_truncate(text, limit, cut):
    assert truncate(text, limit) == cut


def test_left_out_characters_are_warned_about(output):
    result = speak(output, {"text": "Gotowe 🙂 → 2 + 2 i 中文. Dwa."})
    info = json.loads(result.content[0].text)
    assert info["warnings"] == ["left out characters the voice cannot read: → 中 文 🙂"]


def test_characters_attached_to_a_word_are_warned_about(output):
    result = speak(output, {"text": "Gotowe🎉 i Gotowe中文."})
    info = json.loads(result.content[0].text)
    assert info["warnings"] == ["left out characters the voice cannot read: 中 文 🎉"]


def test_inline_mode_returns_warnings_as_text(output):
    result = speak(output, {"text": "Gotowe 🙂."}, mcp_audio_mode="inline")
    text, audio = result.content
    assert json.loads(text.text) == {"warnings": ["left out characters the voice cannot read: 🙂"]}
    assert audio.type == "audio"


def test_queue_full_is_a_tool_error(output):
    app, engine, _ = make_app(output, max_queue=1)

    async def scenario():
        async with connect(app) as client:
            busy = engine.synthesize("Raz. Dwa.")
            await anext(busy)  # holds the only slot
            try:
                return await client.call_tool("speak", {"text": "Trzy."})
            finally:
                await busy.aclose()

    result = asyncio.run(scenario())
    assert result.is_error
    assert "busy" in result.content[0].text
    assert not output.exists()


def test_request_text_is_not_logged(output, caplog):
    with caplog.at_level(logging.DEBUG):
        result = speak(output, {"text": SECRET}, mcp_audio_mode="both")
    assert not result.is_error
    assert "Tajny" not in server_logs(caplog)


# File names


@pytest.mark.parametrize(
    ("filename", "stem"),
    [
        ("intro", "wilga-intro"),
        ("Odcinek 1: wstęp!.wav", "wilga-Odcinek-1-wstep"),
        ("Dzień dobry", "wilga-Dzien-dobry"),
        ("Głos.wav", "wilga-Glos"),
        ("Łódź", "wilga-Lodz"),
        ("../../etc/passwd", "wilga-etc-passwd"),
        ("/tmp/abs.mp3", "wilga-tmp-abs"),
        ("..\\..\\win.opus", "wilga-win"),
        ("a/../../b", "wilga-a-b"),
        ("my.episode.v2", "wilga-my-episode-v2"),
        ("wilga-already", "wilga-already"),
        ("nul\x00byte", "wilga-nul-byte"),
        ("x" * 200, "wilga-" + "x" * 64),
    ],
)
def test_file_stem_is_sanitized(filename, stem):
    assert file_stem(filename) == stem


@pytest.mark.parametrize("filename", [None, "", "..", ".", "/", ".wav", "日本", "---"])
def test_file_stem_falls_back_to_a_generated_name(filename):
    stem = file_stem(filename)
    assert stem.startswith("wilga-2") and len(stem) == len("wilga-20261217-120000-abcdef")


def test_save_never_overwrites(tmp_path):
    (tmp_path / "wilga-a.wav").write_bytes(b"old")
    assert save(tmp_path, "wilga-a", {".wav": b"new"}) == "wilga-a-2"
    assert save(tmp_path, "wilga-a", {".wav": b"newer"}) == "wilga-a-3"
    assert (tmp_path / "wilga-a.wav").read_bytes() == b"old"
    assert (tmp_path / "wilga-a-2.wav").read_bytes() == b"new"


def test_save_does_not_follow_a_planted_symlink(tmp_path):
    output, outside = tmp_path / "output", tmp_path / "outside.wav"
    output.mkdir()
    outside.write_bytes(b"precious")
    (output / "wilga-a.wav").symlink_to(outside)
    (output / "wilga-b.wav").symlink_to(tmp_path / "missing.wav")  # dangling
    assert save(output, "wilga-a", {".wav": b"new"}) == "wilga-a-2"
    assert save(output, "wilga-b", {".wav": b"new"}) == "wilga-b-2"
    assert outside.read_bytes() == b"precious"
    assert not (tmp_path / "missing.wav").exists()


def test_save_gives_all_files_one_free_stem(tmp_path):
    (tmp_path / "wilga-a.srt").write_bytes(b"old")  # only the subtitles of a name are taken
    assert save(tmp_path, "wilga-a", {".mp3": b"audio", ".srt": b"text"}) == "wilga-a-2"
    assert sorted(os.listdir(tmp_path)) == ["wilga-a-2.mp3", "wilga-a-2.srt", "wilga-a.srt"]
    assert (tmp_path / "wilga-a.srt").read_bytes() == b"old"
    assert (tmp_path / "wilga-a-2.srt").read_bytes() == b"text"


def fail_writes(monkeypatch):
    """Make every file `save` opens fail on write, as a full disk would."""
    real_fdopen = os.fdopen

    class FullDisk:
        def __init__(self, fd, mode):
            self.file = real_fdopen(fd, mode)

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            self.file.close()

        def write(self, _data):
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(mcp_server.os, "fdopen", FullDisk)


def test_save_removes_a_partial_file_on_write_error(tmp_path, monkeypatch):
    fail_writes(monkeypatch)
    with pytest.raises(OSError) as error:
        save(tmp_path, "wilga-a", {".wav": b"data", ".srt": b"text"})
    assert error.value.errno == errno.ENOSPC
    assert os.listdir(tmp_path) == []


def test_write_error_is_a_tool_error_and_leaves_no_file(output, monkeypatch):
    fail_writes(monkeypatch)
    result = speak(output, {"filename": "x"})
    assert result.is_error
    assert "Could not save the file: No space left on device" in result.content[0].text
    assert os.listdir(output) == []


def test_traversal_in_filename_stays_in_output_dir(output):
    result = speak(output, {"filename": "../../escape.wav"})
    assert basename(result.content[0].text) == "wilga-escape.wav"
    assert os.listdir(output) == ["wilga-escape.wav"]
    assert sorted(os.listdir(output.parent)) == ["output"]


def test_unwritable_output_dir_is_a_tool_error(tmp_path):
    (tmp_path / "file").write_bytes(b"")
    result = speak(tmp_path / "file" / "output", {})  # cannot create a directory under a file
    assert result.is_error
    assert "Could not save the file" in result.content[0].text


def test_output_dir_is_created(tmp_path):
    output = tmp_path / "a" / "b"
    speak(output, {"filename": "x"})
    assert os.listdir(output) == ["wilga-x.wav"]


# Retention


def age(path, hours):
    old = time.time() - hours * 3600
    os.utime(path, (old, old), follow_symlinks=False)


@pytest.fixture
def retention_dir(tmp_path):
    """An output directory with our old and new files and things retention must not touch."""
    output = tmp_path / "output"
    (output / "wilga-dir.wav").mkdir(parents=True)  # a directory with our name
    (output / "wilga-dir.wav" / "wilga-inner.wav").write_bytes(b"")
    (tmp_path / "outside.wav").write_bytes(b"precious")
    (output / "wilga-link.wav").symlink_to(tmp_path / "outside.wav")
    old = ["wilga-old.wav", "wilga-old.mp3", "wilga-old.srt", "notes.txt", "other.wav"]
    for name in [*old, "wilga-new.wav"]:
        (output / name).write_bytes(b"")
    for name in [*old, "wilga-dir.wav"]:
        age(output / name, 3)
    age(output / "wilga-dir.wav" / "wilga-inner.wav", 3)
    age(output / "wilga-link.wav", 3)
    age(tmp_path / "outside.wav", 3)
    (output / "wilga-x.txt").write_bytes(b"")  # our prefix, not our extension
    age(output / "wilga-x.txt", 3)
    return output


def test_retention_deletes_only_our_old_files(retention_dir):
    remove_old_files(retention_dir, 2)
    assert sorted(os.listdir(retention_dir)) == [
        "notes.txt",
        "other.wav",
        "wilga-dir.wav",
        "wilga-link.wav",
        "wilga-new.wav",
        "wilga-x.txt",
    ]
    assert os.listdir(retention_dir / "wilga-dir.wav") == ["wilga-inner.wav"]
    assert (retention_dir.parent / "outside.wav").read_bytes() == b"precious"


def test_retention_runs_on_every_save(retention_dir):
    result = speak(retention_dir, {"filename": "fresh"}, output_retention_hours=2)
    assert not result.is_error
    names = set(os.listdir(retention_dir))
    assert "wilga-fresh.wav" in names and "wilga-new.wav" in names
    assert not names & {"wilga-old.wav", "wilga-old.mp3"}
    assert (retention_dir.parent / "outside.wav").exists()


@pytest.fixture(params=["open", "iterate"])
def broken_listing(request, monkeypatch):
    """Listing OUTPUT_DIR fails when it is opened, or later while reading its entries."""
    real_scandir = os.scandir

    class FailsWhileReading:
        def __init__(self, path):
            self.listing = real_scandir(path)

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            self.listing.close()

        def __iter__(self):
            return self

        def __next__(self):
            raise OSError(errno.EIO, os.strerror(errno.EIO))

        def close(self):
            self.listing.close()

    def fails_on_open(_path):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))

    scandir = fails_on_open if request.param == "open" else FailsWhileReading
    monkeypatch.setattr(mcp_server.os, "scandir", scandir)


def test_retention_scan_error_is_logged_not_raised(tmp_path, broken_listing, caplog):
    remove_old_files(tmp_path, 2)
    assert "Could not list the output directory" in caplog.text


def test_retention_scan_error_does_not_fail_speak(output, broken_listing, caplog):
    result = speak(output, {"filename": "x"}, output_retention_hours=2, mcp_audio_mode="both")
    assert not result.is_error
    assert basename(result.content[0].text) == "wilga-x.wav"
    assert result.content[1].type == "audio"
    assert os.listdir(output) == ["wilga-x.wav"]
    assert "Could not list the output directory" in caplog.text


def test_no_retention_by_default(retention_dir):
    speak(retention_dir, {"filename": "fresh"})
    assert {"wilga-old.wav", "wilga-old.mp3"} <= set(os.listdir(retention_dir))


def test_no_retention_in_inline_mode(retention_dir):
    speak(retention_dir, {}, output_retention_hours=2, mcp_audio_mode="inline")
    assert {"wilga-old.wav", "wilga-old.mp3"} <= set(os.listdir(retention_dir))


# Auth and Origin


@pytest.fixture
def http(output):
    with TestClient(make_app(output, allowed_origins=("https://app.example.com",))[0]) as client:
        yield client


def post_mcp(client, **headers):
    return client.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, **headers})


def test_mcp_requires_api_key(http):
    response = http.post("/mcp", json=INITIALIZE, headers={"Authorization": "Bearer wrong"})
    assert response.status_code == 401
    assert http.post("/mcp", json=INITIALIZE).status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_mcp_fails_closed_without_configured_key(output):
    engine, _ = make_engine(load=False, output_dir=output)
    with TestClient(create_app(engine)) as client:
        assert post_mcp(client).status_code == 503


def test_mcp_needs_no_key_on_loopback_without_one(output):
    engine, _ = make_engine(load=False, output_dir=output)
    app = create_app(engine, loopback_only=True)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        response = client.post("/mcp", json=INITIALIZE, headers={"Accept": MCP_HEADERS["Accept"]})
        assert response.status_code == 200
        assert "wilga-tts" in response.text
        # Origin is still checked: a page served from another origin is refused.
        assert post_mcp(client, Origin="https://evil.example.com").status_code == 403


@pytest.mark.parametrize("origin", [None, "https://app.example.com", "HTTPS://App.Example.com"])
def test_known_or_missing_origin_passes(http, origin):
    headers = {"Origin": origin} if origin else {}
    response = post_mcp(http, **headers)
    assert response.status_code == 200
    assert "wilga-tts" in response.text


@pytest.mark.parametrize(
    "origin",
    [
        "https://evil.example.com",
        "http://app.example.com",  # other scheme
        "https://app.example.com:8443",  # other port
        "https://app.example.com.evil.com",
        "null",
        "",
    ],
)
def test_unknown_origin_is_rejected(http, origin):
    response = post_mcp(http, Origin=origin)
    assert response.status_code == 403
    assert response.json() == {"detail": "Origin is not allowed"}


def test_duplicate_origin_headers_are_rejected(http):
    headers = [(k, v) for k, v in MCP_HEADERS.items()] + [("Origin", "https://app.example.com")] * 2
    assert http.post("/mcp", json=INITIALIZE, headers=headers).status_code == 403


def test_empty_origin_is_rejected_even_if_listed():
    async def app(_scope, _receive, _send):
        raise AssertionError("must not be reached")

    sent = []

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "headers": [(b"origin", b"")]}
    asyncio.run(CheckOrigin(app, ("",))(scope, None, send))
    assert sent[0]["status"] == 403


def test_any_origin_is_rejected_by_default(output):
    with TestClient(make_app(output)[0]) as client:
        assert post_mcp(client, Origin="http://localhost:3000").status_code == 403
        assert post_mcp(client).status_code == 200


def test_origin_check_applies_only_to_mcp(http):
    response = http.get("/v1/models", headers={**AUTH, "Origin": "https://evil.example.com"})
    assert response.status_code == 200


# Lifespan


def test_engine_is_closed_when_the_mcp_session_manager_fails(output, monkeypatch):
    app, engine, _ = make_app(output)

    @contextlib.asynccontextmanager
    async def broken_run(_self):
        raise RuntimeError("session manager failed")
        yield

    monkeypatch.setattr(StreamableHTTPSessionManager, "run", broken_run)

    async def scenario():
        async with app.router.lifespan_context(app):
            pass

    with pytest.raises(RuntimeError, match="session manager failed"):
        asyncio.run(scenario())
    assert not engine.ready


# Dialogues

DIALOGUE = [
    {"voice": "dorota", "text": "Raz. Dwa."},
    {"voice": "emma", "text": "One.", "pause_after_ms": 1000},
    {"voice": "marta", "text": "Trzy."},
]
DIALOGUE_SRT = (
    "1\n00:00:00,000 --> 00:00:00,100\n[dorota] Raz.\n\n"
    "2\n00:00:00,250 --> 00:00:00,350\n[dorota] Dwa.\n\n"
    "3\n00:00:00,650 --> 00:00:00,750\n[emma] One.\n\n"
    "4\n00:00:01,750 --> 00:00:01,850\n[marta] Trzy.\n"
)


def speak_dialogue(output_dir, arguments=None, **settings):
    app = make_app(output_dir, **settings)[0]
    return call(app, "speak_dialogue", {"lines": DIALOGUE, **(arguments or {})})


def test_speak_dialogue_schema(output):
    async def scenario():
        async with connect(make_app(output)[0]) as client:
            return await client.list_tools()

    tool = next(tool for tool in asyncio.run(scenario()).tools if tool.name == "speak_dialogue")
    schema = tool.input_schema
    assert set(schema["properties"]) == {
        "lines",
        "pause_ms",
        "speed",
        "format",
        "filename",
        "sound_seed",
    }
    assert schema["required"] == ["lines"]
    line = schema["$defs"]["DialogueLine"]
    assert set(line["properties"]) == {"voice", "text", "pause_after_ms"}
    assert line["required"] == ["voice", "text"]


def test_speak_dialogue_saves_audio_and_subtitles_side_by_side(output):
    result = speak_dialogue(output, {"filename": "odcinek 1"}, output_host_dir="/home/me/out")
    assert not result.is_error
    assert [block.type for block in result.content] == ["text"]
    assert json.loads(result.content[0].text) == {
        "path": "/home/me/out/wilga-odcinek-1.wav",
        "subtitles": "/home/me/out/wilga-odcinek-1.srt",
        "duration_seconds": 1.85,
        "format": "wav",
        "lines": ["00:00 dorota", "00:00 emma", "00:01 marta"],
        "warnings": [],
    }
    assert sorted(os.listdir(output)) == ["wilga-odcinek-1.srt", "wilga-odcinek-1.wav"]
    assert wav_frames((output / "wilga-odcinek-1.wav").read_bytes()) == round(1.85 * RATE)
    assert (output / "wilga-odcinek-1.srt").read_text() == DIALOGUE_SRT


def test_speak_dialogue_format_from_filename_and_options_pass_through(output):
    app, _, models = make_app(output)
    lines = [{"voice": "dorota", "text": "Raz."}, {"voice": "marta", "text": "Dwa."}]
    arguments = {"lines": lines, "filename": "pod.mp3", "speed": 1.5, "pause_ms": 0}
    result = call(app, "speak_dialogue", arguments)
    info = json.loads(result.content[0].text)
    assert (basename(result.content[0].text), info["format"]) == ("wilga-pod.mp3", "mp3")
    assert info["duration_seconds"] == 0.2
    assert (output / "wilga-pod.mp3").read_bytes()[:3] == b"ID3"
    assert [call[2] for call in models["pl"].calls[1:]] == [
        {"speed": 1.5, "sentence_gap": 0.15}
    ] * 2


def test_speak_dialogue_reports_progress_per_line(output):
    progress = []

    async def on_progress(done, total, message):
        progress.append((done, total, message))

    async def scenario():
        async with connect(make_app(output)[0]) as client:
            return await client.call_tool(
                "speak_dialogue", {"lines": DIALOGUE}, progress_callback=on_progress
            )

    assert not asyncio.run(scenario()).is_error
    assert progress == [(1, 3, "line 1 of 3"), (2, 3, "line 2 of 3"), (3, 3, "line 3 of 3")]


def test_speak_dialogue_inline_returns_audio_and_subtitles(output):
    result = speak_dialogue(output, mcp_audio_mode="inline")
    info, audio, subtitles = result.content
    assert json.loads(info.text) == {
        "duration_seconds": 1.85,
        "format": "wav",
        "lines": ["00:00 dorota", "00:00 emma", "00:01 marta"],
        "warnings": [],
    }
    assert wav_frames(base64.b64decode(audio.data)) == round(1.85 * RATE)
    assert subtitles.text == DIALOGUE_SRT
    assert not output.exists()


def test_speak_dialogue_warns_per_line_about_characters_left_out(output):
    lines = [{"voice": "dorota", "text": "Raz."}, {"voice": "emma", "text": "One 🎉."}]
    info = json.loads(speak_dialogue(output, {"lines": lines}).content[0].text)
    assert info["warnings"] == ["line 2: left out characters the voice cannot read: 🎉"]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"lines": []}, "at least one line"),
        ({"lines": [*DIALOGUE, {"voice": "nobody", "text": SECRET}]}, "line 4: unknown voice"),
        ({"lines": [{"voice": "dorota", "text": "x" * 101}]}, "line 1 is longer than 100"),
        ({"lines": [{"voice": "dorota", "text": f"Longword {SECRET}"}]}, "line 1 has a word"),
        ({"lines": [*DIALOGUE[:2], {"voice": "dorota", "text": "!Nic."}]}, "line 3 has nothing"),
        ({"format": "pcm"}, "format must be one of wav, mp3, opus"),
        ({"pause_ms": 9000}, "pause_ms must be between 0 and 5000"),
    ],
)
def test_speak_dialogue_errors_are_tool_errors_and_write_nothing(
    output, caplog, arguments, message
):
    with caplog.at_level(logging.DEBUG):
        result = speak_dialogue(output, arguments, max_input_chars=100)
    assert result.is_error
    assert message in result.content[0].text
    assert "Tajny" not in result.content[0].text
    assert "Tajny" not in server_logs(caplog)
    assert not output.exists()


def test_speak_dialogue_total_limit(output):
    result = speak_dialogue(output, max_dialogue_chars=15)  # the lines have 18 characters
    assert result.is_error
    assert "18 characters together, more than 15" in result.content[0].text


def test_speak_dialogue_queue_full_is_a_tool_error(output):
    app, engine, _ = make_app(output, max_queue=1)

    async def scenario():
        async with connect(app) as client:
            busy = engine.synthesize("Raz. Dwa.")
            await anext(busy)  # holds the only slot
            try:
                return await client.call_tool("speak_dialogue", {"lines": DIALOGUE})
            finally:
                await busy.aclose()

    result = asyncio.run(scenario())
    assert result.is_error and "busy" in result.content[0].text
    assert not output.exists()


# The podcast prompt


def get_prompt(app, arguments):
    async def scenario():
        async with connect(app) as client:
            return await client.list_prompts(), await client.get_prompt("podcast", arguments)

    return asyncio.run(scenario())


@pytest.mark.parametrize(
    ("language", "voices", "words", "size"),
    [
        ("pl", ("marta", "tomasz"), "Polish", "2950 to 3400 characters long"),
        ("en", ("emma", "james"), "English", "3000 to 3450 characters long"),
    ],
)
def test_podcast_prompt_teaches_the_script_and_names_the_tool(
    output, language, voices, words, size
):
    app = make_app(output, max_dialogue_chars=6000)[0]
    arguments = {"source": "docs/README.md", "language": language, "minutes": "3"}
    prompts, prompt = get_prompt(app, arguments)
    [listed] = prompts.prompts
    assert listed.name == "podcast"
    assert [(a.name, a.required) for a in listed.arguments] == [
        ("source", True),
        ("language", False),
        ("minutes", False),
    ]
    [message] = prompt.messages
    text = message.content.text
    assert message.role == "user"
    for expected in ["docs/README.md", words, *voices, "speak_dialogue", "about 3 minutes"]:
        assert expected in text
    assert "numbers" in text and "abbreviations" in text and "as words" in text
    assert size in text  # 3 minutes at the language's pace: minutes x rate, -5% to +10%


def test_podcast_prompt_does_not_promise_files_in_inline_mode(output):
    _, prompt = get_prompt(make_app(output, mcp_audio_mode="inline")[0], {"source": "x"})
    text = prompt.messages[0].content.text
    assert "If the result gives paths, tell me where the audio and subtitles were saved" in text
    assert "if it gives none, nothing was saved" in text


def test_podcast_prompt_sizes_the_script_for_the_default_speed(output):
    # At half the speed the rates were measured at, the same minutes take half the characters.
    app = make_app(output, default_speed=0.55)[0]
    _, prompt = get_prompt(app, {"source": "x", "language": "pl", "minutes": "5"})
    text = prompt.messages[0].content.text
    assert (
        "2450 to 2850 characters long (about 5 minutes; aim for 2600" in text
    )  # 1030 / 2 a minute


def test_podcast_prompt_is_capped_by_the_dialogue_limit(output):
    app = make_app(output, max_dialogue_chars=5000)[0]
    _, prompt = get_prompt(app, {"source": "x", "minutes": "60"})
    text = prompt.messages[0].content.text
    # 4 minutes is the longest whose upper bound (4 x 1030 + 10%) fits in 5000 characters
    assert "3900 to 4550 characters long (about 4 minutes" in text
    app = make_app(output, max_dialogue_chars=500)[0]
    _, prompt = get_prompt(app, {"source": "x", "minutes": "60"})
    assert "500 characters long (about 1 minutes" in prompt.messages[0].content.text


@pytest.mark.parametrize(
    ("cap", "minutes"),
    [(3464, 1), (3465, 2), (3466, 2)],  # English at 1.65: 1575 a minute, 110% of 2 minutes is 3465
)
def test_podcast_prompt_keeps_the_minutes_when_the_upper_bound_fits_exactly(output, cap, minutes):
    app = make_app(output, default_speed=1.65, max_dialogue_chars=cap)[0]
    _, prompt = get_prompt(app, {"source": "x", "language": "en", "minutes": "2"})
    assert f"(about {minutes} minute" in prompt.messages[0].content.text


@pytest.mark.parametrize(
    ("arguments", "settings", "message"),
    [
        ({"source": "x", "language": "de"}, {}, "language must be one of pl, en"),
        ({"source": "x", "minutes": "0"}, {}, "minutes must be at least 1"),
        ({"source": "x", "language": "en"}, {"languages": ("pl",)}, "language must be one of pl"),
    ],
)
def test_podcast_prompt_rejects_what_it_cannot_do(output, arguments, settings, message):
    async def scenario():
        async with connect(make_app(output, **settings)[0]) as client:
            with pytest.raises(MCPError) as error:
                await client.get_prompt("podcast", arguments)
            return error.value

    assert asyncio.run(scenario()).error.message == message


def test_speak_never_reads_a_cut_tag(output):
    # With no space to cut at, the limit falls inside the tag and leaves "Dobrze.[west".
    app, _, models = make_app(output, max_input_chars=12)
    result = call(app, "speak", {"text": "Dobrze.[westchnienie]"})
    assert not result.is_error
    assert [spoken[0] for spoken in models["pl"].calls[1:]] == ["Dobrze."]


@pytest.mark.parametrize("tool", ["speak", "speak_dialogue"])
def test_sound_seed_repeats_the_takes(output, monkeypatch, tool):
    monkeypatch.setitem(stub.VOICES, "pl", ("dorota", "marta", "nela"))
    # Five rounds of the four takes: without the seed a repeat is one chance in millions.
    line = {"voice": "nela", "text": "[chichot]" * 20}
    arguments = line if tool == "speak" else {"lines": [line]}

    def audio(seed):
        result = call(make_app(output)[0], tool, arguments | {"sound_seed": seed})
        assert not result.is_error
        return (output / basename(result.content[0].text)).read_bytes()

    assert audio(1) == audio(1) != audio(2)


def test_sound_tags_are_not_reported_as_left_out(output):
    # The stub reads no letter outside ASCII, as an English voice reads no "ś" or "ę".
    text = "[śmiech] Hello 中. [westchnięcie]"
    result = call(make_app(output)[0], "speak", {"text": text, "voice": "emma"})
    info = json.loads(result.content[0].text)
    assert info["warnings"] == ["left out characters the voice cannot read: 中"]

    lines = [
        {"voice": "emma", "text": "[westchnięcie] Hello."},
        {"voice": "emma", "text": "Hi 🎉 [śmiech]"},
        {"voice": "emma", "text": "[ą] Hello."},  # not a tag: text like any other
    ]
    result = call(make_app(output)[0], "speak_dialogue", {"lines": lines})
    assert json.loads(result.content[0].text)["warnings"] == [
        "line 2: left out characters the voice cannot read: 🎉",
        "line 3: left out characters the voice cannot read: ą",
    ]


@pytest.mark.parametrize(
    ("settings", "speed", "expected"),  # expected: for nela, then for marta
    [
        ({}, None, [1.35, 1.1]),
        ({"default_speed": 1.1}, None, [1.1, 1.1]),
        ({"default_speed": 0.9}, None, [0.9, 0.9]),
        ({}, 1.0, [1.0, 1.0]),
        ({"default_speed": 0.9}, 2.0, [2.0, 2.0]),
    ],
)
def test_speak_and_each_dialogue_line_have_their_voices_default_speed(
    output, monkeypatch, settings, speed, expected
):
    monkeypatch.setitem(stub.VOICES, "pl", ("dorota", "marta", "nela"))
    voices = ["nela", "marta"]
    chosen = {} if speed is None else {"speed": speed}

    def speeds(tool, arguments):
        app, _, models = make_app(output, **settings)
        assert not call(app, tool, arguments | chosen).is_error
        return [options["speed"] for _, _, options in models["pl"].calls[1:]]

    assert [speeds("speak", {"text": "Raz.", "voice": voice})[0] for voice in voices] == expected
    lines = [{"voice": voice, "text": "Raz."} for voice in voices]
    assert speeds("speak_dialogue", {"lines": lines}) == expected


@pytest.mark.parametrize(
    ("settings", "omitted"),
    [({}, "1.1 (1.35 for voice nela)"), ({"default_speed": 1.1}, "1.1")],
)
def test_the_tools_say_what_speed_an_omitted_one_is(output, settings, omitted):
    async def scenario():
        async with connect(make_app(output, **settings)[0]) as client:
            return await client.list_tools()

    for tool in asyncio.run(scenario()).tools:
        if tool.name != "list_voices":
            description = tool.input_schema["properties"]["speed"]["description"]
            assert description.endswith(f"; {omitted} if omitted")

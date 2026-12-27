"""MCP server: tools `speak`, `speak_dialogue` and `list_voices`, and the prompt `podcast`,
over Streamable HTTP at `/mcp`.

`speak` synthesizes through the same engine as the HTTP API (same queue). By `MCP_AUDIO_MODE`
it saves the audio to `OUTPUT_DIR`, returns it inline, or both. Unlike the HTTP API, it cuts text
over `MAX_INPUT_CHARS` and says so in its warnings, as it does for characters left out.
`speak_dialogue` renders lines in several voices as one file with `.srt` subtitles next to it,
reporting progress after each line. Saved files are named `wilga-<name>.<extension>`, are created
next to each other directly in `OUTPUT_DIR` and never replace an existing file; retention deletes
only regular files with that prefix and one of our extensions. Auth is the app's Bearer
middleware; `CheckOrigin` adds the Origin check.
"""

import base64
import json
import logging
import os
import re
import secrets
import time
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import anyio
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from mcp.types import INVALID_PARAMS, AudioContent, TextContent
from pydantic import BaseModel, Field
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from wilga_tts_server import __version__, sounds
from wilga_tts_server.config import BASE_SPEED, VOICE_SPEEDS
from wilga_tts_server.synthesis import (
    DEFAULT_PAUSE_MS,
    FORMATS,
    MEDIA_TYPES,
    Engine,
    InvalidInput,
    Line,
    QueueFull,
    UnknownVoice,
    srt,
)

logger = logging.getLogger(__name__)

PREFIX = "wilga-"
EXTENSIONS = (*(f".{fmt}" for fmt in FORMATS), ".srt")
MAX_STEM = 64  # characters of a caller's file name we keep
POLISH_L = str.maketrans("łŁ", "lL")
MAX_SUFFIX = 1000  # name-2 ... name-999 are tried before giving up
# Voice descriptions from the Wilga model card, as in the README's voice table.
DESCRIPTIONS = {
    "dorota": "mature woman",
    "marta": "woman, warm",
    "zosia": "young woman",
    "nela": "young woman, melancholic",
    "tomasz": "man, baritone",
    "kuba": "young man",
    "jerzy": "older man",
    "emma": "woman",
    "james": "man",
    "henry": "man",
}
SAMPLES = "https://github.com/Kamil-Krawiec/wilga-tts-server/blob/master/docs/samples"
# The two voices of a podcast in each language, the first one hosts.
PODCAST_VOICES = {"pl": ("marta", "tomasz"), "en": ("emma", "james")}
# Script characters per minute of audio at speed RATE_SPEED, pauses between lines included
# (`speak_dialogue` defaults). Polish: 1030, the mean of three 3300 to 3500 character, 19 line
# scripts read by marta and tomasz (1011, 1054, 1026 at their own lengths). English: 1048 for 16
# lines of 3427 characters of prose read by emma and james, rounded. The prompt scales the rate
# by the speed `speak_dialogue` reads its voices at (`Settings.speed_for`).
CHARS_PER_MINUTE = {"pl": 1030, "en": 1050}
RATE_SPEED = 1.1
# The prompt asks for a script this far below and above minutes x rate: agents that were only
# given an upper bound wrote 12 to 17% short.
SCRIPT_RANGE = (95, 110)  # percent of minutes x rate; whole numbers, so the cap test is exact
SPOKEN = {
    "pl": "Polish: 2026 as dwa tysiące dwadzieścia sześć, 15% as piętnaście procent, API as a-pe-i",
    "en": "English: 2026 as twenty twenty-six, 15% as fifteen percent, API as A P I",
}


class DialogueLine(BaseModel):
    voice: str = Field(description="A voice from list_voices; it sets the line's language")
    text: str = Field(description="What the voice says")
    pause_after_ms: float | None = Field(
        None, description="Silence after this line, in milliseconds; pause_ms if omitted"
    )


PODCAST_PROMPT = """\
Make a podcast of about {minutes} minutes in {language} from this source: {source}

1. Read the source (a file, a folder, a URL or a topic) and pick what a listener needs: the main \
idea, why it matters, two or three details, one takeaway.
2. Write the script in {language} as a conversation of two voices: {host} ({host_kind}) hosts, \
{guest} ({guest_kind}) explains. Open with a short intro that says what the episode is about, \
alternate the voices, give each line one to four sentences, and close with a short outro.
3. Write for a narrator reading aloud. The voices read like an audiobook, not a casual chat, so \
no laughter, interjections, interruptions, stage directions or sound effects. Use short, \
complete sentences.
4. Never read code, tables, URLs, file paths or Markdown aloud: say in words what they mean.
5. Write numbers, dates, times, units, symbols and abbreviations out as words, the way they are \
spoken in {spoken}.
6. Make the whole script, all lines together, {low} to {high} characters long (about {minutes} \
minutes; aim for {target}, count the characters and add or cut lines until it fits) and each line \
under {line_chars} characters.
7. Call the tool speak_dialogue with the lines, for example \
[{{"voice": "{host}", "text": "..."}}, {{"voice": "{guest}", "text": "..."}}], format "mp3" and \
a short filename. Then tell me how long it is. If the result gives paths, tell me where the \
audio and subtitles were saved; if it gives none, nothing was saved: say that they came back in \
the result.
"""


def _format_of(filename: str | None) -> str:
    """The audio format a file name's extension names, else wav."""
    base, dot, extension = (filename or "").rpartition(".")
    return extension.lower() if dot and extension.lower() in FORMATS else "wav"


class CheckOrigin:
    """Rejects a request whose `Origin` is not in `allowed`; requests without one pass.

    Browsers send `Origin` on cross-origin requests, so this stops a web page (including one
    reached through DNS rebinding) from driving the MCP endpoint. Non-browser clients send none.
    """

    def __init__(self, app: ASGIApp, allowed: tuple[str, ...]) -> None:
        self.app = app
        self.allowed = frozenset(allowed)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        origins = Headers(scope=scope).getlist("origin")
        if origins and (
            len(origins) > 1 or not origins[0] or origins[0].lower() not in self.allowed
        ):
            response = JSONResponse({"detail": "Origin is not allowed"}, status_code=403)
            return await response(scope, receive, send)
        await self.app(scope, receive, send)


def file_stem(filename: str | None) -> str:
    """A safe file name stem from a caller's `filename`, or a new unique one.

    Only ASCII letters, digits, `_` and `-` survive (accents are dropped, anything else becomes
    `-`), so the result has no separators, dots or `..` and cannot leave the output directory.
    A known audio extension is removed first: the format decides the extension.
    """
    stem = ""
    if filename:
        base, dot, extension = filename.rpartition(".")
        if dot and extension.lower() in FORMATS:
            filename = base
        # NFKD splits ą, ć, ń, ó, ... into a letter and an accent; ł has no decomposition.
        filename = filename.translate(POLISH_L)
        ascii_name = unicodedata.normalize("NFKD", filename).encode("ascii", "ignore").decode()
        stem = re.sub(r"[^A-Za-z0-9_-]+", "-", ascii_name).strip("-_")
        stem = stem.removeprefix(PREFIX)[:MAX_STEM].strip("-_")
    if not stem:
        stem = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
    return PREFIX + stem


def percent_of(chars: int, percent: int) -> int:
    """`percent` of `chars`, rounded half up to a multiple of 50 (integers only)."""
    return (chars * percent + 2500) // 5000 * 50


def truncate(text: str, limit: int) -> str:
    """`text` cut to at most `limit` characters, between words when it has a space to cut at."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    # Drop the word cut in half, unless it is the first word: then keep its start.
    if not text[limit].isspace() and (last_word := re.search(r"\S\s+\S*$", cut)):
        cut = cut[: last_word.start() + 1]
    return cut.rstrip()


def save(output_dir: Path, stem: str, files: dict[str, bytes]) -> str:
    """Write each of `files` (extension -> data) to a new file in `output_dir`, all under one
    stem; the stem they got.

    `O_EXCL` never opens an existing file or follows a symlink planted at the name, so nothing is
    overwritten; when any of the names is taken, all get `-2`, `-3`, ... appended.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    for number in range(1, MAX_SUFFIX):
        name = stem if number == 1 else f"{stem}-{number}"
        written: list[Path] = []
        try:
            for extension, data in files.items():
                path = output_dir / f"{name}{extension}"
                fd = os.open(path, flags, 0o644)
                written.append(path)
                with os.fdopen(fd, "wb") as file:
                    file.write(data)
        except BaseException as exc:
            for path in written:  # only files this call created
                path.unlink(missing_ok=True)
            if isinstance(exc, FileExistsError):
                continue
            raise
        return name
    raise ToolError(f"no free file name for {stem} in the output directory")


def remove_old_files(output_dir: Path, hours: float) -> None:
    """Delete our files in `output_dir` last modified more than `hours` ago.

    Only regular files directly in `output_dir`, named with our prefix and an audio extension:
    never subdirectories, symlinks (nor what they point to) or anybody else's files.
    """
    cutoff = time.time() - hours * 3600
    try:
        with os.scandir(output_dir) as entries:
            for entry in entries:
                if entry.name.startswith(PREFIX) and entry.name.endswith(EXTENSIONS):
                    _remove_if_old(entry, cutoff)
    except OSError as exc:
        # Opening or reading the listing failed. The new file is already saved, so a failed
        # cleanup must not fail the request.
        logger.warning("Could not list the output directory: %s", exc.strerror)


def _remove_if_old(entry: os.DirEntry, cutoff: float) -> None:
    try:
        if (
            entry.is_file(follow_symlinks=False)
            and entry.stat(follow_symlinks=False).st_mtime < cutoff
        ):
            os.unlink(entry.path)  # unlink never follows a symlink
    except FileNotFoundError:
        pass  # removed meanwhile
    except OSError as exc:
        logger.warning("Could not remove old file %s: %s", entry.name, exc.strerror)


def create_mcp(engine: Engine) -> tuple[MCPServer, ASGIApp]:
    """The MCP server and the ASGI app serving it at `/mcp`.

    Run `server.session_manager.run()` in the app's lifespan.
    """
    settings = engine.settings
    # MCPServer calls logging.basicConfig with this level; INFO would turn on every library's
    # INFO records (HTTP client lines and the like) that the server did not print before.
    server = MCPServer("wilga-tts", version=__version__, log_level="WARNING")
    if settings.default_speed is None:
        own = ", ".join(f"{speed:g} for voice {voice}" for voice, speed in VOICE_SPEEDS.items())
        omitted = f"{BASE_SPEED:g} ({own})"
    else:
        omitted = f"{settings.default_speed:g}"
    speed_description = (
        f"Speaking rate: 1 is the voice's own pace, 2 twice as fast; {omitted} if omitted"
    )
    tags = ", ".join(f"[{tag}]" for tag in sounds.TAGS)
    seed_description = "Repeats the choice of takes for the sound tags; random if omitted"

    @server.tool()
    async def speak(
        text: Annotated[
            str,
            Field(
                description=f"Text to speak; only the first {settings.max_input_chars} "
                f"characters are spoken. With voice {sounds.VOICE}, these tags play a sound: {tags}"
            ),
        ],
        voice: Annotated[
            str | None, Field(description="A voice from list_voices; the default voice if omitted")
        ] = None,
        speed: Annotated[float | None, Field(description=speed_description)] = None,
        format: Annotated[
            str | None,
            Field(
                description=f"One of {', '.join(FORMATS)}; from the filename extension if it "
                "has one of these, else wav"
            ),
        ] = None,
        filename: Annotated[
            str | None,
            Field(description="File name to save as; sanitized and prefixed with 'wilga-'"),
        ] = None,
        sound_seed: Annotated[int | None, Field(description=seed_description)] = None,
    ) -> list[TextContent | AudioContent]:
        """Speak text in Polish or English with a Wilga voice.

        The language follows from the voice. Depending on the server, the audio is saved to its
        output directory (the result gives the file's path), returned inline, or both. The
        result lists warnings when the text was cut or some characters were left out.
        """
        format = format or _format_of(filename)
        voice = voice or engine.default_voice
        warnings = []
        if len(text) > settings.max_input_chars:
            spoken = sounds.drop_cut_tag(truncate(text, settings.max_input_chars), text)
            warnings.append(
                f"text has {len(text)} characters, more than {settings.max_input_chars}: only the "
                f"first {len(spoken)} were spoken"
            )
            text = spoken
        try:
            data, seconds = await engine.render(
                text, voice, response_format=format, speed=speed, sound_seed=sound_seed
            )
        except (InvalidInput, UnknownVoice) as exc:
            raise ToolError(str(exc)) from None
        except QueueFull:
            raise ToolError("Server is busy, try again in a moment") from None
        if skipped := await anyio.to_thread.run_sync(engine.skipped, text, voice):
            warnings.append(f"left out characters the voice cannot read: {' '.join(skipped)}")

        content: list[TextContent | AudioContent] = []
        info: dict[str, Any] = {}
        if settings.mcp_audio_mode in ("file", "both"):
            stem = await _save_and_clean(filename, {f".{format}": data})
            info = {
                "path": _path(f"{stem}.{format}"),
                "duration_seconds": round(seconds, 2),
                "voice": voice,
                "format": format,
                "warnings": warnings,
            }
        elif warnings:
            info = {"warnings": warnings}
        if info:
            content.append(TextContent(type="text", text=json.dumps(info, ensure_ascii=False)))
        if settings.mcp_audio_mode in ("inline", "both"):
            audio = base64.b64encode(data).decode("ascii")
            content.append(AudioContent(type="audio", data=audio, mime_type=MEDIA_TYPES[format]))
        return content

    @server.tool()
    async def speak_dialogue(
        lines: Annotated[
            list[DialogueLine],
            Field(
                description="The script, in order. Each line has at most "
                f"{settings.max_input_chars} characters, all together at most "
                f"{settings.max_dialogue_chars}"
            ),
        ],
        ctx: Context,
        pause_ms: Annotated[
            float, Field(description="Silence between lines, in milliseconds (0 to 5000)")
        ] = DEFAULT_PAUSE_MS,
        speed: Annotated[float | None, Field(description=speed_description)] = None,
        format: Annotated[
            str | None,
            Field(
                description="wav, mp3 or opus; from the filename extension if it has one of "
                "these, else wav"
            ),
        ] = None,
        filename: Annotated[
            str | None,
            Field(description="File name to save as; sanitized and prefixed with 'wilga-'"),
        ] = None,
        sound_seed: Annotated[int | None, Field(description=seed_description)] = None,
    ) -> list[TextContent | AudioContent]:
        """Render a dialogue in several Wilga voices, such as a podcast, as one audio file.

        Each line's voice sets its language, so Polish and English may alternate. Voices, lengths,
        pauses, speed and format are checked before anything is rendered; on any error nothing
        is saved. The audio comes with .srt subtitles, one cue per
        sentence labelled with the voice. Rendering takes about a twentieth of the audio's
        length on two CPU cores; progress is reported after each line. The result gives the
        paths of both files, the duration and when each line starts.
        """
        format = format or _format_of(filename)

        async def on_line(done: int, total: int) -> None:
            await ctx.report_progress(done, total, f"line {done} of {total}")

        script = [Line(line.voice, line.text, line.pause_after_ms) for line in lines]
        try:
            result = await engine.dialogue(
                script,
                pause_ms=pause_ms,
                speed=speed,
                response_format=format,
                on_line=on_line,
                sound_seed=sound_seed,
            )
        except (InvalidInput, UnknownVoice) as exc:
            raise ToolError(str(exc)) from None
        except QueueFull:
            raise ToolError("Server is busy, try again in a moment") from None
        warnings = [
            f"line {number}: left out characters the voice cannot read: {' '.join(skipped)}"
            for number, skipped in enumerate(
                await anyio.to_thread.run_sync(
                    lambda: [engine.skipped(line.text, line.voice) for line in script]
                ),
                1,
            )
            if skipped
        ]
        subtitles = srt(result.cues)
        info: dict[str, Any] = {}
        if settings.mcp_audio_mode in ("file", "both"):
            files = {f".{format}": result.audio, ".srt": subtitles.encode()}
            stem = await _save_and_clean(filename, files)
            info = {"path": _path(f"{stem}.{format}"), "subtitles": _path(f"{stem}.srt")}
        info |= {
            "duration_seconds": round(result.seconds, 2),
            "format": format,
            "lines": [
                f"{int(start) // 60:02}:{int(start) % 60:02} {line.voice}"
                for line, start in zip(script, result.line_starts, strict=True)
            ],
            "warnings": warnings,
        }
        content: list[TextContent | AudioContent] = [
            TextContent(type="text", text=json.dumps(info, ensure_ascii=False))
        ]
        if settings.mcp_audio_mode in ("inline", "both"):
            audio = base64.b64encode(result.audio).decode("ascii")
            content.append(AudioContent(type="audio", data=audio, mime_type=MEDIA_TYPES[format]))
            content.append(TextContent(type="text", text=subtitles))
        return content

    async def _save_and_clean(filename: str | None, files: dict[str, bytes]) -> str:
        """Save `files` under one new stem made from `filename`, then apply retention."""

        def work() -> str:
            stem = save(settings.output_dir, file_stem(filename), files)
            if settings.output_retention_hours > 0:
                remove_old_files(settings.output_dir, settings.output_retention_hours)
            return stem

        try:
            return await anyio.to_thread.run_sync(work)
        except OSError as exc:
            raise ToolError(f"Could not save the file: {exc.strerror}") from None

    def _path(name: str) -> str:
        """Where a saved file is for the caller: on the host when OUTPUT_HOST_DIR is set."""
        if settings.output_host_dir:
            return f"{settings.output_host_dir.rstrip('/')}/{name}"
        return str(settings.output_dir.resolve() / name)

    @server.prompt(title="Podcast from a source")
    def podcast(source: str, language: str = "pl", minutes: int = 5) -> str:
        """Write a two-voice podcast script about a source and render it with speak_dialogue."""
        if language not in PODCAST_VOICES or language not in settings.languages:
            loaded = [lang for lang in PODCAST_VOICES if lang in settings.languages]
            raise MCPError(INVALID_PARAMS, f"language must be one of {', '.join(loaded)}")
        if minutes < 1:
            raise MCPError(INVALID_PARAMS, "minutes must be at least 1")
        host, guest = PODCAST_VOICES[language]
        # Both voices of a podcast read at the same speed.
        rate = round(CHARS_PER_MINUTE[language] * settings.speed_for(host) / RATE_SPEED)
        below, above = SCRIPT_RANGE
        # As many minutes as the server allows: the most whose upper bound fits MAX_DIALOGUE_CHARS.
        minutes = max(1, min(minutes, settings.max_dialogue_chars * 100 // (rate * above)))
        high = min(percent_of(minutes * rate, above), settings.max_dialogue_chars)
        low = min(percent_of(minutes * rate, below), high)
        name = {"pl": "Polish", "en": "English"}[language]
        return PODCAST_PROMPT.format(
            source=source,
            language=name,
            spoken=SPOKEN[language],
            host=host,
            host_kind=DESCRIPTIONS[host],
            guest=guest,
            guest_kind=DESCRIPTIONS[guest],
            minutes=minutes,
            low=low,
            high=high,
            target=min(percent_of(minutes * rate, 100), high),
            line_chars=settings.max_input_chars,
        )

    @server.tool()
    def list_voices() -> dict[str, Any]:
        """List the voices with their language, a short description and a sample to listen to.

        Also names the default voice.
        """
        voices = []
        for voice, language in engine.voices.items():
            entry = {"id": voice, "language": language}
            if voice in DESCRIPTIONS:
                entry |= {
                    "description": DESCRIPTIONS[voice],
                    "sample": f"{SAMPLES}/{language}-{voice}.mp3",
                }
            voices.append(entry)
        return {"default_voice": engine.default_voice, "voices": voices}

    app = server.streamable_http_app(
        # One request, one exchange: no session state to keep or expire on the server.
        stateless_http=True,
        # The SDK's own check also pins the Host header, which breaks access through Docker or a
        # proxy; CheckOrigin does the Origin part and auth covers the rest.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return server, CheckOrigin(app, settings.allowed_origins)

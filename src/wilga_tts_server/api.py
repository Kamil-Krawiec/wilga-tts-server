"""HTTP API: OpenAI-compatible speech endpoints and MCP at `/mcp`, behind a single Bearer key.

Speech is streamed sentence by sentence. The first chunk is awaited before the response starts,
so every error that synthesis can raise up to then still becomes a proper status code.
"""

import asyncio
import contextlib
import hashlib
import hmac
import re
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from starlette.datastructures import Headers

from wilga_tts_server.config import OPENAI_VOICES, Settings
from wilga_tts_server.mcp_server import create_mcp
from wilga_tts_server.synthesis import (
    DEFAULT_SENTENCE_GAP,
    MEDIA_TYPES,
    Engine,
    InvalidInput,
    QueueFull,
    UnknownVoice,
)

MODEL_IDS = ("wilga",)  # what `/v1/models` lists; a request naming one of them chose no voice
RETRY_AFTER = "1"  # seconds; a queue slot frees up as soon as any request finishes

BEARER_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*", re.ASCII)


class SpeechRequest(BaseModel):
    """Body of `POST /v1/audio/speech`, as OpenAI defines it plus Wilga's extensions."""

    model: str  # required by OpenAI clients; names the voice only when `voice` is missing
    input: str
    voice: str | None = None
    response_format: str | None = None
    format: str | None = None  # alias of `response_format` some clients send
    speed: float | None = None  # None: DEFAULT_SPEED, so it applies to clients that send none
    pitch_shift: float = 0.0
    pitch_range: float = 1.0
    sentence_gap: float = DEFAULT_SENTENCE_GAP


class AudioResponse(StreamingResponse):
    """Streams `first` and then the rest of `stream`, and always closes `stream`.

    Starlette does not close a body iterator when the client disconnects, so without this an
    abandoned stream would keep its queue slot until garbage collection.
    """

    def __init__(self, first: bytes, stream: AsyncIterator[bytes], media_type: str) -> None:
        self.stream = stream
        super().__init__(self._chunks(first), media_type=media_type)

    async def _chunks(self, first: bytes) -> AsyncIterator[bytes]:
        yield first
        async for chunk in self.stream:
            yield chunk

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self.stream.aclose()


def _error(status: int, detail: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status, headers=headers)


class RequireApiKey:
    """Bearer auth for everything but `GET /healthz`; fails closed while the key is unusable.

    Plain ASGI rather than `@app.middleware("http")`: that one ends a stream cleanly when it
    fails mid-way, so a client would take truncated audio for a complete response.
    """

    def __init__(self, app, api_key: str) -> None:
        self.app = app
        self.api_key = api_key

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "lifespan" or (
            scope.get("method") == "GET" and scope["path"] == "/healthz"
        ):
            return await self.app(scope, receive, send)
        if not BEARER_TOKEN.fullmatch(self.api_key):
            return await _error(503, "API key is not configured")(scope, receive, send)
        headers = Headers(scope=scope).getlist("authorization")
        scheme, _, token = headers[0].partition(" ") if len(headers) == 1 else ("", "", "")
        token = token.lstrip(" ")
        if (
            scheme.lower() != "bearer"
            or not BEARER_TOKEN.fullmatch(token)
            or not hmac.compare_digest(
                hashlib.sha256(token.encode("ascii")).digest(),
                hashlib.sha256(self.api_key.encode("ascii")).digest(),
            )
        ):
            response = _error(401, "Invalid or missing API key", {"WWW-Authenticate": "Bearer"})
            return await response(scope, receive, send)
        await self.app(scope, receive, send)


def create_app(engine: Engine | None = None) -> FastAPI:
    engine = engine or Engine(Settings.from_env())
    mcp_server, mcp_app = create_mcp(engine)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            await asyncio.to_thread(engine.load)  # the server accepts connections once loaded
            async with mcp_server.session_manager.run():
                yield
        finally:
            engine.close()

    app = FastAPI(title="wilga-tts-server", lifespan=lifespan)

    app.add_middleware(RequireApiKey, api_key=engine.settings.api_key)
    app.add_route("/mcp", mcp_app, include_in_schema=False)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError):
        # FastAPI's default 422 body echoes the offending input, which may be the request text.
        problems = "; ".join(
            f"{'.'.join(map(str, error['loc'][1:])) or 'body'}: {error['msg']}"
            for error in exc.errors()
        )
        return _error(400, problems)

    @app.exception_handler(InvalidInput)
    async def invalid_input(_request: Request, exc: InvalidInput):
        return _error(400, str(exc))

    @app.exception_handler(UnknownVoice)
    async def unknown_voice(_request: Request, exc: UnknownVoice):
        return _error(404, str(exc))

    @app.exception_handler(QueueFull)
    async def queue_full(_request: Request, _exc: QueueFull):
        return _error(503, "Server is busy, try again", {"Retry-After": RETRY_AFTER})

    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        if not engine.ready:
            return _error(503, "Models are not loaded")
        return {"status": "ok"}

    @app.post("/audio/speech", include_in_schema=False)
    @app.post("/v1/audio/speech")
    async def speech(body: SpeechRequest):
        # None means the default voice. Without `voice`, `model` is a voice name (Open WebUI sends
        # it that way), unless it is one of our model ids.
        voice = body.voice or (None if body.model in MODEL_IDS else body.model)
        if voice in OPENAI_VOICES:
            voice = engine.settings.voice_aliases.get(voice)
        response_format = body.response_format or body.format or "wav"
        stream = engine.synthesize(
            body.input,
            voice,
            response_format=response_format,
            speed=body.speed,
            pitch_shift=body.pitch_shift,
            pitch_range=body.pitch_range,
            sentence_gap=body.sentence_gap,
        )
        # Admission (QueueFull) and the first sentence's errors surface here, before headers.
        # A generator that raises is already closed, so there is nothing to clean up.
        first = await anext(stream)
        return AudioResponse(first, stream, MEDIA_TYPES[response_format])

    @app.get("/v1/audio/voices")
    async def voices():
        return {
            "voices": [
                {"id": voice, "name": voice, "language": language}
                for voice, language in engine.voices.items()
            ]
        }

    @app.get("/v1/models")
    async def models():
        return {
            "object": "list",
            "data": [
                {"id": model, "object": "model", "created": 0, "owned_by": "wilga-tts-server"}
                for model in MODEL_IDS
            ],
        }

    @app.get("/v1/audio/models")
    async def audio_models():
        # The shape Open WebUI reads from `<base URL>/audio/models`.
        return {"models": [{"id": model} for model in MODEL_IDS]}

    return app

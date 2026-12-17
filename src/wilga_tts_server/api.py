"""HTTP API: OpenAI-compatible speech endpoints behind a single Bearer key.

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

from wilga_tts_server.config import Settings
from wilga_tts_server.synthesis import Engine, InvalidInput, QueueFull, UnknownVoice

# Voices of OpenAI's speech API; clients written for it get the default Wilga voice.
OPENAI_VOICES = frozenset(
    "alloy ash ballad cedar coral echo fable marin nova onyx sage shimmer verse".split()
)
MEDIA_TYPES = {"wav": "audio/wav", "pcm": "audio/pcm", "mp3": "audio/mpeg", "opus": "audio/ogg"}
MODEL_ID = "wilga"
RETRY_AFTER = "1"  # seconds; a queue slot frees up as soon as any request finishes

BEARER_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*", re.ASCII)


class SpeechRequest(BaseModel):
    """Body of `POST /v1/audio/speech`, as OpenAI defines it plus Wilga's extensions."""

    model: str  # required by OpenAI clients; only used as the voice when `voice` is missing
    input: str
    voice: str | None = None
    response_format: str | None = None
    format: str | None = None  # alias of `response_format` some clients send
    speed: float = 1.0
    pitch_shift: float = 0.0
    pitch_range: float = 1.0
    sentence_gap: float = 0.0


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


def create_app(engine: Engine | None = None) -> FastAPI:
    engine = engine or Engine(Settings.from_env())
    api_key = engine.settings.api_key

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        await asyncio.to_thread(engine.load)  # the server accepts connections once loaded
        yield
        engine.close()

    app = FastAPI(title="wilga-tts-server", lifespan=lifespan)

    @app.middleware("http")
    async def require_api_key(request: Request, call_next):
        if request.method == "GET" and request.scope["path"] == "/healthz":
            return await call_next(request)
        if not BEARER_TOKEN.fullmatch(api_key):
            return _error(503, "API key is not configured")
        headers = request.headers.getlist("authorization")
        scheme, _, token = headers[0].partition(" ") if len(headers) == 1 else ("", "", "")
        token = token.lstrip(" ")
        if (
            scheme.lower() != "bearer"
            or not BEARER_TOKEN.fullmatch(token)
            or not hmac.compare_digest(
                hashlib.sha256(token.encode("ascii")).digest(),
                hashlib.sha256(api_key.encode("ascii")).digest(),
            )
        ):
            return _error(401, "Invalid or missing API key", {"WWW-Authenticate": "Bearer"})
        return await call_next(request)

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
        return {"status": "ok"}

    @app.post("/audio/speech", include_in_schema=False)
    @app.post("/v1/audio/speech")
    async def speech(body: SpeechRequest):
        voice = body.voice or body.model
        response_format = body.response_format or body.format or "wav"
        stream = engine.synthesize(
            body.input,
            None if voice in OPENAI_VOICES else voice,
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
                {"id": MODEL_ID, "object": "model", "created": 0, "owned_by": "wilga-tts-server"}
            ],
        }

    @app.get("/v1/audio/models")
    async def audio_models():
        # The shape Open WebUI reads from `<base URL>/audio/models`.
        return {"models": [{"id": MODEL_ID}]}

    return app

# Build stage: install the locked dependencies and the server into /app/.venv.
FROM python:3.12-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=0
WORKDIR /app
# Dependencies first, so this layer is rebuilt only when the lock file changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12-slim-trixie
LABEL org.opencontainers.image.title="wilga-tts-server" \
      org.opencontainers.image.description="Self-hosted Polish/English TTS server (OpenAI Speech API and MCP) powered by Wilga. Unofficial community project. Non-commercial use only." \
      org.opencontainers.image.source="https://github.com/Kamil-Krawiec/wilga-tts-server" \
      org.opencontainers.image.licenses="MIT AND CC-BY-NC-4.0"
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
# The server runs as uid 1000; /data (model cache) and /output (MCP files) are writable by it.
RUN useradd --uid 1000 --user-group --create-home wilga \
    && install -d -o wilga -g wilga /data /output
COPY --from=build /app/.venv /app/.venv
COPY LICENSE NOTICE.md /usr/share/doc/wilga-tts-server/
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    OUTPUT_DIR=/output \
    HOST=0.0.0.0
# HOST=0.0.0.0: reachable through the published port (compose publishes it on 127.0.0.1 only).
# Not loopback, so the server needs API_KEY here and answers 503 without one.
USER 1000:1000
WORKDIR /home/wilga
EXPOSE 8000
# Arguments are passed on, e.g. `--sd-activate` for systemd socket activation.
ENTRYPOINT ["python", "-m", "wilga_tts_server"]

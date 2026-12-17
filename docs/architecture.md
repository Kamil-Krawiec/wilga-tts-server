# Architecture decisions

Short decision log (ADR-lite): one line per decision, with the reason. Details live in [spec.md](spec.md) (Polish). Status: approved 2026-12-17.

| # | Decision | Why |
|---|---|---|
| 1 | One shared engine behind two protocols: OpenAI Speech API (`/v1/audio/speech`) and MCP (`/mcp`, Streamable HTTP) | Apps and agents get the same voices without a second service |
| 2 | TTS only (no STT, Realtime, WebSocket) | Open WebUI voice mode works on the plain endpoint; YAGNI |
| 3 | No Wyoming / Home Assistant support | Community projects already cover it (wilga-wyoming, ha-polski-glos) |
| 4 | Single backend (Wilga), no plugin layer | YAGNI |
| 5 | Python 3.12 everywhere (Dockerfile and CI), `uv` + `pyproject.toml` | One version avoids Docker/CI drift |
| 6 | Only `synthesis.py` touches Wilga | One seam to stub in tests and to adapt when the library changes |
| 7 | Modules: `config`, `synthesis`, `api`, `mcp_server`, `__main__` | Small, one responsibility each |
| 8 | Models load at startup, one instance per language for the process lifetime, no dynamic unloading | Predictable RAM; `/healthz` reports ready only after load |
| 9 | Weights downloaded on first start into `/data`, offline afterwards | Small image, air-gap friendly (`HF_HUB_OFFLINE=1`) |
| 10 | Semaphore (`MAX_CONCURRENT_SYNTHESIS`, default 1) covers a single sentence | Requests interleave per sentence, so a short request does not wait for a long one |
| 11 | Bounded queue (`MAX_QUEUE`, default 8); overflow returns 503 with `Retry-After` | The queue protects the CPU; no per-client rate limiting needed |
| 12 | `MAX_INPUT_CHARS=4096` for API and MCP; longer input returns 400 | Bounded work per request; longer text means several calls |
| 13 | Formats: `wav`, `pcm` natively; `mp3`, `opus` via ffmpeg pipe; `aac`/`flac` return 400 | No real clients for the rest; pipe works with streaming |
| 14 | Audio streamed chunked, sentence by sentence | Low time to first audio |
| 15 | OpenAI voice names (`alloy`, ...) map to `DEFAULT_VOICE`; unknown other names return 404 | Client compatibility without per-voice mapping |
| 16 | Single `API_KEY` for API, `/docs` and `/mcp` (Bearer, constant-time compare); missing key returns 503 (fail-closed); `/healthz` public | Safe by default; no separate keys needed |
| 17 | `/mcp` rejects unknown `Origin` (`ALLOWED_ORIGINS`); requests without `Origin` pass | Protection against DNS rebinding from browsers |
| 18 | MCP `speak` writes files to `OUTPUT_DIR` by default (`MCP_AUDIO_MODE=file`); `inline` and `both` available | No extra HTTP file endpoint, which would add attack surface and cleanup |
| 19 | File names sanitized, confined to `OUTPUT_DIR`, never overwrite; retention removes only files we wrote | Prevent path traversal and data loss |
| 20 | Request text is never logged | Privacy |
| 21 | Container runs as uid 1000; compose publishes on `127.0.0.1` | Least privilege |
| 22 | Reuse (copy, no shared library) from piper-tts-http-server: auth middleware, request model, ffmpeg, `--sd-activate`, CI | Fastest route; no cross-repo coupling |
| 23 | Three test layers: unit with stub, API/MCP with stub, integration with real Wilga | Fast feedback plus one real end-to-end check |
| 24 | `scripts/bench.py` run manually, never in CI; prints hardware itself; claimed vs measured numbers kept apart | Honest, reproducible performance claims |
| 25 | Releases on tags only; multi-arch (amd64, arm64) image to Docker Hub and GHCR; `latest` only on release | Avoid publishing every push |
| 26 | MIT for our code; Wilga (CC BY-NC 4.0) described in `NOTICE.md`; image and model are non-commercial only | Match upstream licenses |
| 27 | Independent, unofficial project; never called "official" | Not affiliated with the Wilga authors |
| 28 | Planned for 1.1: PyPI package (`uvx wilga-tts-server`) and MCP over stdio | Second release channel without architecture change |

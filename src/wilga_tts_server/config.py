"""Settings read from environment variables, validated once at startup.

Settings for the synthesis core, the HTTP API and the MCP server.
"""

import ipaddress
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

# Languages Wilga 0.3 ships models for. Kept here so config does not import Wilga.
SUPPORTED_LANGUAGES = ("pl", "en")
# What the MCP `speak` tool does with the audio: save it, return it, or both.
MCP_AUDIO_MODES = ("file", "inline", "both")
# Voices of OpenAI's speech API. Clients written for it send these, so the HTTP API maps them to
# DEFAULT_VOICE, or to the voice VOICE_ALIASES names.
OPENAI_VOICES = frozenset(
    "alloy ash ballad cedar coral echo fable marin nova onyx sage shimmer verse".split()
)
# Inclusive bounds of a speaking rate (`speed`, DEFAULT_SPEED); the synthesis core uses them too.
SPEED = (0.25, 4.0)
# The speaking rate when neither the request nor DEFAULT_SPEED chooses one; Wilga's own pace is
# 1.0. A voice in VOICE_SPEEDS has its own.
BASE_SPEED = 1.1
VOICE_SPEEDS = {"nela": 1.35}


class ConfigError(ValueError):
    """An environment variable has an invalid value."""


def is_loopback(host: str) -> bool:
    """Whether `host` (`localhost` or an IP address; brackets only around IPv6) is loopback."""
    if host.lower() == "localhost":
        return True
    bracketed = host.startswith("[") and host.endswith("]")
    try:
        address = ipaddress.ip_address(host[1:-1] if bracketed else host)
    except ValueError:
        return False
    return address.is_loopback and (not bracketed or address.version == 6)


def _default_threads() -> int:
    # CPUs this process may run on (respects cpusets), not every CPU in the machine.
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:  # not available on macOS
        return os.cpu_count() or 1


def _parse_aliases(raw: str) -> dict[str, str]:
    """`alloy=marta,onyx=tomasz` as {"alloy": "marta", "onyx": "tomasz"}; names are lowercased."""
    aliases: dict[str, str] = {}
    for entry in raw.split(","):
        if not entry.strip():
            continue  # a trailing comma
        name, separator, voice = (part.strip().lower() for part in entry.partition("="))
        if not (separator and name and voice) or "=" in voice:
            raise ConfigError(
                f"VOICE_ALIASES: expected openai_name=wilga_voice pairs "
                f"such as alloy=marta,onyx=tomasz, not {entry.strip()!r}"
            )
        if name in aliases:
            raise ConfigError(f"VOICE_ALIASES: {name!r} appears twice")
        aliases[name] = voice
    return aliases


@dataclass(frozen=True)
class Settings:
    languages: tuple[str, ...] = ("pl", "en")
    # None means the default voice of the first language in `languages`.
    default_voice: str | None = None
    # Model cache. None means the Hugging Face default (honours HF_HOME / HF_HUB_CACHE).
    data_dir: Path | None = None
    wilga_threads: int = field(default_factory=_default_threads)
    # DEFAULT_SPEED. None when unset: each voice then has its own default (`speed_for`).
    default_speed: float | None = None
    max_concurrent_synthesis: int = 1
    max_queue: int = 8
    max_input_chars: int = 4096
    # All lines of one MCP `speak_dialogue` together; each line is also held to max_input_chars.
    max_dialogue_chars: int = 20000
    # Not validated here: the API fails closed (503) while the key is missing or malformed.
    api_key: str = field(default="", repr=False)
    # Address to listen on. Only this machine by default; the Docker image sets 0.0.0.0.
    host: str = "127.0.0.1"
    port: int = 8000
    # Where MCP `speak` saves files. Relative paths are relative to the working directory.
    output_dir: Path = Path("output")
    # Where OUTPUT_DIR is on the host (Docker bind mount), for the paths MCP `speak` returns.
    output_host_dir: str = ""
    # 0 keeps saved files forever; otherwise each save deletes our files older than this.
    output_retention_hours: float = 0
    mcp_audio_mode: str = "file"
    # OpenAI voice name -> Wilga voice, for the HTTP API; names not listed get the default voice.
    voice_aliases: Mapping[str, str] = field(default_factory=dict)
    # Origins (`scheme://host[:port]`, lowercase) a browser may call `/mcp` from.
    allowed_origins: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.languages:
            raise ConfigError("LANGUAGES must name at least one language")
        unknown = [lang for lang in self.languages if lang not in SUPPORTED_LANGUAGES]
        if unknown:
            raise ConfigError(
                f"LANGUAGES: unsupported {', '.join(unknown)}; "
                f"choose from {', '.join(SUPPORTED_LANGUAGES)}"
            )
        if len(set(self.languages)) != len(self.languages):
            raise ConfigError("LANGUAGES must not repeat a language")
        for name in (
            "wilga_threads",
            "max_concurrent_synthesis",
            "max_queue",
            "max_input_chars",
            "max_dialogue_chars",
        ):
            if getattr(self, name) < 1:
                raise ConfigError(f"{name.upper()} must be at least 1")
        low, high = SPEED
        speed = self.default_speed
        if speed is not None and not (math.isfinite(speed) and low <= speed <= high):
            raise ConfigError(f"DEFAULT_SPEED must be a number between {low:g} and {high:g}")
        if not 1 <= self.port <= 65535:
            raise ConfigError("PORT must be between 1 and 65535")
        if not (math.isfinite(self.output_retention_hours) and self.output_retention_hours >= 0):
            raise ConfigError("OUTPUT_RETENTION_HOURS must be a number, at least 0")
        if self.mcp_audio_mode not in MCP_AUDIO_MODES:
            raise ConfigError(f"MCP_AUDIO_MODE must be one of {', '.join(MCP_AUDIO_MODES)}")
        # A key that is not an OpenAI name would hide a Wilga voice behind another one. Whether
        # the target is a loaded voice is checked when the models are loaded.
        for name in self.voice_aliases:
            if name not in OPENAI_VOICES:
                raise ConfigError(
                    f"VOICE_ALIASES: {name!r} is not an OpenAI voice name; "
                    f"choose from {', '.join(sorted(OPENAI_VOICES))}"
                )

    def speed_for(self, voice: str) -> float:
        """The speaking rate of `voice` when a request chooses none."""
        if self.default_speed is not None:
            return self.default_speed
        return VOICE_SPEEDS.get(voice, BASE_SPEED)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        values: dict = {"api_key": env.get("API_KEY", "")}
        if host := env.get("HOST", "").strip():
            values["host"] = host
        if languages := env.get("LANGUAGES", "").strip():
            values["languages"] = tuple(
                lang.strip().lower() for lang in languages.split(",") if lang.strip()
            )
        if voice := env.get("DEFAULT_VOICE", "").strip():
            values["default_voice"] = voice.lower()
        if data_dir := env.get("DATA_DIR", "").strip():
            values["data_dir"] = Path(data_dir)
        if output_dir := env.get("OUTPUT_DIR", "").strip():
            values["output_dir"] = Path(output_dir)
        if host_dir := env.get("OUTPUT_HOST_DIR", "").strip():
            values["output_host_dir"] = host_dir
        if mode := env.get("MCP_AUDIO_MODE", "").strip():
            values["mcp_audio_mode"] = mode.lower()
        if aliases := env.get("VOICE_ALIASES", "").strip():
            values["voice_aliases"] = _parse_aliases(aliases)
        if origins := env.get("ALLOWED_ORIGINS", "").strip():
            # Browsers send origins without a trailing slash; scheme and host are case-insensitive.
            cleaned = (origin.strip().rstrip("/").lower() for origin in origins.split(","))
            values["allowed_origins"] = tuple(origin for origin in cleaned if origin)
        if speed := env.get("DEFAULT_SPEED", "").strip():
            try:
                values["default_speed"] = float(speed)
            except ValueError:
                raise ConfigError(f"DEFAULT_SPEED must be a number, not {speed!r}") from None
        if hours := env.get("OUTPUT_RETENTION_HOURS", "").strip():
            try:
                values["output_retention_hours"] = float(hours)
            except ValueError:
                raise ConfigError(
                    f"OUTPUT_RETENTION_HOURS must be a number, not {hours!r}"
                ) from None
        numbers = (
            "wilga_threads",
            "max_concurrent_synthesis",
            "max_queue",
            "max_input_chars",
            "max_dialogue_chars",
            "port",
        )
        for name in numbers:
            raw = env.get(name.upper(), "").strip()
            if raw:
                try:
                    values[name] = int(raw)
                except ValueError:
                    raise ConfigError(f"{name.upper()} must be an integer, not {raw!r}") from None
        return cls(**values)

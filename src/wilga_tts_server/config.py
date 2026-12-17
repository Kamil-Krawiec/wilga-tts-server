"""Settings read from environment variables, validated once at startup.

Settings for the synthesis core and the HTTP API; MCP adds its own when it is built.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

# Languages Wilga 0.3 ships models for. Kept here so config does not import Wilga.
SUPPORTED_LANGUAGES = ("pl", "en")


class ConfigError(ValueError):
    """An environment variable has an invalid value."""


def _default_threads() -> int:
    # CPUs this process may run on (respects cpusets), not every CPU in the machine.
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:  # not available on macOS
        return os.cpu_count() or 1


@dataclass(frozen=True)
class Settings:
    languages: tuple[str, ...] = ("pl", "en")
    # None means the default voice of the first language in `languages`.
    default_voice: str | None = None
    # Model cache. None means the Hugging Face default (honours HF_HOME / HF_HUB_CACHE).
    data_dir: Path | None = None
    wilga_threads: int = field(default_factory=_default_threads)
    max_concurrent_synthesis: int = 1
    max_queue: int = 8
    max_input_chars: int = 4096
    # Not validated here: the API fails closed (503) while the key is missing or malformed.
    api_key: str = field(default="", repr=False)
    port: int = 8000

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
        for name in ("wilga_threads", "max_concurrent_synthesis", "max_queue", "max_input_chars"):
            if getattr(self, name) < 1:
                raise ConfigError(f"{name.upper()} must be at least 1")
        if not 1 <= self.port <= 65535:
            raise ConfigError("PORT must be between 1 and 65535")

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        values: dict = {"api_key": env.get("API_KEY", "")}
        if languages := env.get("LANGUAGES", "").strip():
            values["languages"] = tuple(
                lang.strip().lower() for lang in languages.split(",") if lang.strip()
            )
        if voice := env.get("DEFAULT_VOICE", "").strip():
            values["default_voice"] = voice.lower()
        if data_dir := env.get("DATA_DIR", "").strip():
            values["data_dir"] = Path(data_dir)
        numbers = (
            "wilga_threads",
            "max_concurrent_synthesis",
            "max_queue",
            "max_input_chars",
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

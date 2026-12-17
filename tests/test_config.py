from pathlib import Path

import pytest

from wilga_tts_server.config import ConfigError, Settings


def test_defaults():
    settings = Settings.from_env({})
    assert settings.languages == ("pl", "en")
    assert settings.default_voice is None
    assert settings.data_dir is None
    assert settings.wilga_threads >= 1
    assert settings.max_concurrent_synthesis == 1
    assert settings.max_queue == 8
    assert settings.max_input_chars == 4096
    assert settings.api_key == ""
    assert settings.port == 8000


def test_reads_environment():
    settings = Settings.from_env(
        {
            "LANGUAGES": " EN , pl ",
            "DEFAULT_VOICE": "Marta",
            "DATA_DIR": "/data",
            "WILGA_THREADS": "3",
            "MAX_CONCURRENT_SYNTHESIS": "2",
            "MAX_QUEUE": "16",
            "MAX_INPUT_CHARS": "100",
            "API_KEY": "secret-key",
            "PORT": "9000",
        }
    )
    assert settings.languages == ("en", "pl")
    assert settings.default_voice == "marta"
    assert settings.data_dir == Path("/data")
    assert settings.wilga_threads == 3
    assert settings.max_concurrent_synthesis == 2
    assert settings.max_queue == 16
    assert settings.max_input_chars == 100
    assert settings.api_key == "secret-key"
    assert settings.port == 9000


def test_api_key_is_not_in_repr():
    assert "secret-key" not in repr(Settings(api_key="secret-key"))


def test_blank_values_mean_default():
    assert Settings.from_env({"LANGUAGES": " ", "MAX_QUEUE": ""}) == Settings.from_env({})


@pytest.mark.parametrize(
    "env",
    [
        {"LANGUAGES": "de"},
        {"LANGUAGES": "pl,pl"},
        {"LANGUAGES": ","},
        {"WILGA_THREADS": "0"},
        {"MAX_CONCURRENT_SYNTHESIS": "-1"},
        {"MAX_QUEUE": "many"},
        {"MAX_INPUT_CHARS": "1.5"},
        {"PORT": "0"},
        {"PORT": "65536"},
    ],
)
def test_invalid_values(env):
    with pytest.raises(ConfigError):
        Settings.from_env(env)

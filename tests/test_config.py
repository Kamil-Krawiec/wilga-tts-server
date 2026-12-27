from pathlib import Path

import pytest

from wilga_tts_server.config import ConfigError, Settings


def test_defaults():
    settings = Settings.from_env({})
    assert settings.languages == ("pl", "en")
    assert settings.default_voice is None
    assert settings.data_dir is None
    assert settings.wilga_threads >= 1
    assert settings.default_speed is None  # each voice has its own
    assert settings.max_concurrent_synthesis == 1
    assert settings.max_queue == 8
    assert settings.max_input_chars == 4096
    assert settings.max_dialogue_chars == 20000
    assert settings.api_key == ""
    assert settings.port == 8000
    assert settings.output_dir == Path("output")
    assert settings.output_retention_hours == 0
    assert settings.mcp_audio_mode == "file"
    assert settings.allowed_origins == ()
    assert settings.voice_aliases == {}


def test_reads_environment():
    settings = Settings.from_env(
        {
            "LANGUAGES": " EN , pl ",
            "DEFAULT_VOICE": "Marta",
            "DATA_DIR": "/data",
            "WILGA_THREADS": "3",
            "DEFAULT_SPEED": "1.25",
            "MAX_CONCURRENT_SYNTHESIS": "2",
            "MAX_QUEUE": "16",
            "MAX_INPUT_CHARS": "100",
            "MAX_DIALOGUE_CHARS": "5000",
            "API_KEY": "secret-key",
            "PORT": "9000",
            "OUTPUT_DIR": "/output",
            "OUTPUT_RETENTION_HOURS": "1.5",
            "MCP_AUDIO_MODE": "Both",
            "VOICE_ALIASES": " Alloy = Marta ,onyx=tomasz,",
            "ALLOWED_ORIGINS": " https://App.example.com/ ,http://localhost:3000",
        }
    )
    assert settings.languages == ("en", "pl")
    assert settings.default_voice == "marta"
    assert settings.data_dir == Path("/data")
    assert settings.wilga_threads == 3
    assert settings.default_speed == 1.25
    assert settings.max_concurrent_synthesis == 2
    assert settings.max_queue == 16
    assert settings.max_input_chars == 100
    assert settings.max_dialogue_chars == 5000
    assert settings.api_key == "secret-key"
    assert settings.port == 9000
    assert settings.output_dir == Path("/output")
    assert settings.output_retention_hours == 1.5
    assert settings.mcp_audio_mode == "both"
    assert settings.voice_aliases == {"alloy": "marta", "onyx": "tomasz"}
    assert settings.allowed_origins == ("https://app.example.com", "http://localhost:3000")


def test_api_key_is_not_in_repr():
    assert "secret-key" not in repr(Settings(api_key="secret-key"))


@pytest.mark.parametrize(
    ("value", "origins"),
    [
        ("/", ()),
        (" / , , //", ()),
        ("https://app.example.com, /", ("https://app.example.com",)),
    ],
)
def test_allowed_origins_drop_entries_left_empty(value, origins):
    assert Settings.from_env({"ALLOWED_ORIGINS": value}).allowed_origins == origins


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
        {"MAX_DIALOGUE_CHARS": "0"},
        {"PORT": "0"},
        {"PORT": "65536"},
        {"OUTPUT_RETENTION_HOURS": "-1"},
        {"OUTPUT_RETENTION_HOURS": "nan"},
        {"OUTPUT_RETENTION_HOURS": "inf"},
        {"OUTPUT_RETENTION_HOURS": "soon"},
        {"MCP_AUDIO_MODE": "url"},
        {"DEFAULT_SPEED": "0.2"},
        {"DEFAULT_SPEED": "4.5"},
        {"DEFAULT_SPEED": "nan"},
        {"DEFAULT_SPEED": "fast"},
        {"VOICE_ALIASES": "alloy"},
        {"VOICE_ALIASES": "alloy="},
        {"VOICE_ALIASES": "=marta"},
        {"VOICE_ALIASES": "alloy=marta=tomasz"},
        {"VOICE_ALIASES": "alloy marta"},
        {"VOICE_ALIASES": "alloy=marta;onyx=tomasz"},
        {"VOICE_ALIASES": "alloy=marta,alloy=tomasz"},
        {"VOICE_ALIASES": "dorota=marta"},  # not an OpenAI voice name
    ],
)
def test_invalid_values(env):
    with pytest.raises(ConfigError):
        Settings.from_env(env)


@pytest.mark.parametrize(
    ("env", "voice", "speed"),
    [
        ({}, "nela", 1.35),
        ({}, "marta", 1.1),
        ({}, "emma", 1.1),
        ({"DEFAULT_SPEED": " "}, "nela", 1.35),  # empty is unset
        ({"DEFAULT_SPEED": "1.1"}, "nela", 1.1),  # set, even to the common default, it wins
        ({"DEFAULT_SPEED": "0.9"}, "nela", 0.9),
        ({"DEFAULT_SPEED": "0.9"}, "marta", 0.9),
    ],
)
def test_default_speed_of_a_voice(env, voice, speed):
    assert Settings.from_env(env).speed_for(voice) == speed

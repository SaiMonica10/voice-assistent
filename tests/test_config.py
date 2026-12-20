import pytest

import config


def test_valid_config_passes(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "key")
    monkeypatch.setattr(config, "VOICE_OUTPUT", False)
    monkeypatch.setattr(config, "HOST", "127.0.0.1")
    config.validate_config()


@pytest.mark.parametrize("overrides", [
    {"OPENROUTER_API_KEY": None},
    {"VOICE_OUTPUT": True, "ELEVENLABS_API_KEY": None},
    {"HOST": "0.0.0.0", "ACCESS_TOKEN": ""},   # exposed to the network without a token
])
def test_invalid_config_stops_startup(monkeypatch, overrides):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "key")
    monkeypatch.setattr(config, "VOICE_OUTPUT", False)
    for name, value in overrides.items():
        monkeypatch.setattr(config, name, value)
    with pytest.raises(SystemExit):
        config.validate_config()


def test_network_host_with_token_is_allowed(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "key")
    monkeypatch.setattr(config, "VOICE_OUTPUT", False)
    monkeypatch.setattr(config, "HOST", "0.0.0.0")
    monkeypatch.setattr(config, "ACCESS_TOKEN", "long-random-token")
    config.validate_config()

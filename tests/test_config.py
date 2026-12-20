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
    {"ACCESS_TOKEN": "short"},   # too easy to guess
])
def test_invalid_config_stops_startup(monkeypatch, overrides):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "key")
    monkeypatch.setattr(config, "VOICE_OUTPUT", False)
    for name, value in overrides.items():
        monkeypatch.setattr(config, name, value)
    with pytest.raises(SystemExit):
        config.validate_config()


def test_network_host_is_allowed_because_sign_in_is_always_required(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "key")
    monkeypatch.setattr(config, "VOICE_OUTPUT", False)
    monkeypatch.setattr(config, "HOST", "0.0.0.0")
    monkeypatch.setattr(config, "ACCESS_TOKEN", "")   # a strong one gets generated
    config.validate_config()

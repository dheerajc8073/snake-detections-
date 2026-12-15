from unittest.mock import patch

import config


def test_validate_config_skips_telegram_when_disabled(tmp_path):
    model_file = tmp_path / "snake_model.pt"
    model_file.write_bytes(b"weights")

    with (
        patch.object(config, "ENABLE_TELEGRAM_ALERT", False),
        patch.object(config, "ENABLE_TELEGRAM_PHOTO", False),
        patch.object(config, "TELEGRAM_BOT_TOKEN", ""),
        patch.object(config, "TELEGRAM_CHAT_ID", ""),
        patch.object(config, "MODEL_PATH", str(model_file)),
        patch.object(config, "CONF_THRESHOLD", 0.8),
        patch.object(config, "ALERT_COOLDOWN", 60),
        patch.object(config, "CAMERA_WIDTH", 640),
        patch.object(config, "CAMERA_HEIGHT", 480),
        patch.object(config, "CAMERA_INDEX", 0),
        patch.object(config, "VOICE_SPEED", 150),
        patch.object(config, "VOICE_VOLUME", 1.0),
    ):
        assert config.validate_config() == []


def test_validate_config_catches_invalid_ranges(tmp_path):
    model_file = tmp_path / "snake_model.pt"
    model_file.write_bytes(b"weights")

    with (
        patch.object(config, "ENABLE_TELEGRAM_ALERT", True),
        patch.object(config, "TELEGRAM_BOT_TOKEN", ""),
        patch.object(config, "TELEGRAM_CHAT_ID", "your_chat_id_here"),
        patch.object(config, "MODEL_PATH", str(model_file)),
        patch.object(config, "CONF_THRESHOLD", 1.5),
        patch.object(config, "ALERT_COOLDOWN", -1),
        patch.object(config, "CAMERA_WIDTH", 0),
        patch.object(config, "CAMERA_HEIGHT", 720),
        patch.object(config, "CAMERA_INDEX", -1),
        patch.object(config, "VOICE_SPEED", 0),
        patch.object(config, "VOICE_VOLUME", 1.2),
    ):
        errors = config.validate_config()
        assert len(errors) == 8


def test_safe_env_parsers(monkeypatch):
    monkeypatch.setenv("TEST_INT_BAD", "not_an_int")
    monkeypatch.setenv("TEST_FLOAT_BAD", "bad")
    monkeypatch.setenv("TEST_FLOAT_NAN", "nan")
    monkeypatch.setenv("TEST_FLOAT_INF", "inf")
    monkeypatch.setenv("TEST_BOOL_YES", "YES")

    assert config._get_int("TEST_INT_BAD", 42) == 42
    assert config._get_float("TEST_FLOAT_BAD", 0.75) == 0.75
    assert config._get_float("TEST_FLOAT_NAN", 0.75) == 0.75
    assert config._get_float("TEST_FLOAT_INF", 0.75) == 0.75
    assert config._get_bool("TEST_BOOL_YES", False) is True

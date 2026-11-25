import pytest

from src.core.config import Config


class _SecretsModule:
    TELEGRAM_BOT_TOKEN = 'bot-token'
    TELEGRAM_CHAT_ID = 'chat-id'
    SEC_USER_AGENT = 'test@example.com'


def test_config_from_env_applies_runtime_overrides(monkeypatch):
    monkeypatch.setitem(__import__('sys').modules, 'config_secret', _SecretsModule)
    monkeypatch.setenv('F13F_POLL_TIMES', '08:15, 20:45')
    monkeypatch.setenv('F13F_POLL_TIMEZONE', 'America/New_York')
    monkeypatch.setenv('F13F_POLL_GRACE_MINUTES', '15')
    monkeypatch.setenv('F13F_LIVENESS_INTERVAL_SECONDS', '120')
    monkeypatch.setenv('F13F_SUBMISSIONS_RECENT_LIMIT', '7')
    monkeypatch.setenv('F13F_SUBMISSIONS_REQUEST_DELAY_SECONDS', '2.5')
    monkeypatch.setenv('F13F_ENABLE_ATOM_FALLBACK', 'false')
    monkeypatch.setenv('F13F_AUTO_LAUNCH_VIEWER', '0')
    monkeypatch.setenv('F13F_ENABLE_FILTERED_DAILY_SUMMARY', '1')

    config = Config.from_env()

    assert config.poll_times == '08:15,20:45'
    assert config.poll_timezone == 'America/New_York'
    assert config.poll_grace_minutes == 15
    assert config.liveness_interval_seconds == 120
    assert [slot.strftime('%H:%M') for slot in config.poll_schedule().times] == ['08:15', '20:45']
    assert config.submissions_recent_limit == 7
    assert config.submissions_request_delay_seconds == 2.5
    assert config.enable_atom_fallback is False
    assert config.auto_launch_viewer is False
    assert config.enable_filtered_daily_summary is True


def test_default_schedule_is_three_new_york_clocks(monkeypatch):
    monkeypatch.setitem(__import__('sys').modules, 'config_secret', _SecretsModule)
    monkeypatch.delenv('F13F_POLL_TIMES', raising=False)
    monkeypatch.delenv('F13F_POLL_TIMEZONE', raising=False)

    config = Config.from_env()

    assert config.poll_schedule().label() == '09:00,12:00,18:00'
    assert config.poll_timezone == 'America/New_York'


def test_legacy_poll_interval_does_not_change_the_schedule(monkeypatch):
    monkeypatch.setitem(__import__('sys').modules, 'config_secret', _SecretsModule)
    monkeypatch.setenv('F13F_POLL_INTERVAL_SECONDS', '45')
    monkeypatch.delenv('F13F_POLL_TIMES', raising=False)

    config = Config.from_env()

    assert config.poll_schedule().label() == '09:00,12:00,18:00'


def test_liveness_must_stay_shorter_than_the_dead_poller_window(monkeypatch):
    monkeypatch.setitem(__import__('sys').modules, 'config_secret', _SecretsModule)
    monkeypatch.setenv('F13F_LIVENESS_INTERVAL_SECONDS', '3600')
    monkeypatch.setenv('F13F_HEALTH_STALE_MINUTES', '30')

    config = Config.from_env()

    with pytest.raises(ValueError, match='LIVENESS'):
        config.validate()


def test_config_filtered_daily_summary_disabled_by_default(monkeypatch):
    monkeypatch.setitem(__import__('sys').modules, 'config_secret', _SecretsModule)
    monkeypatch.delenv('F13F_ENABLE_FILTERED_DAILY_SUMMARY', raising=False)

    config = Config.from_env()

    assert config.enable_filtered_daily_summary is False

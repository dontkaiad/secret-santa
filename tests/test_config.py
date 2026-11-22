import logging
from datetime import datetime, timedelta, timezone

import pytest

from app.config import (
    ConfigError, load_settings, parse_moment, parse_pinned_pairs, warn_about_settings,
)


def test_defaults_when_env_empty():
    s = load_settings({})
    assert s.auth_adapter == "heylark"
    assert s.admin_tg_ids == []
    assert s.pinned_pairs == []


def test_admin_ids_parsed():
    s = load_settings({"ADMIN_TG_IDS": "1001, 1002"})
    assert s.admin_tg_ids == [1001, 1002]


def test_admin_ids_invalid():
    with pytest.raises(ConfigError):
        load_settings({"ADMIN_TG_IDS": "abc"})


def test_pinned_pairs_parsed():
    assert parse_pinned_pairs("111:222, 333:444") == [(111, 222), (333, 444)]


@pytest.mark.parametrize("raw", ["111", "a:b", "111:"])
def test_pinned_pairs_invalid_does_not_echo_values(raw):
    with pytest.raises(ConfigError) as exc:
        parse_pinned_pairs(raw)
    assert raw not in str(exc.value)


def test_pinned_pairs_hidden_from_repr():
    s = load_settings({"SANTA_PINNED_PAIRS": "111:222"})
    assert "111" not in repr(s)


def test_dev_participants_parsed():
    assert load_settings({"DEV_PARTICIPANTS": "1001,1002"}).dev_participants == [1001, 1002]
    with pytest.raises(ConfigError):
        load_settings({"DEV_PARTICIPANTS": "x"})


def test_allow_dev_auth_flag():
    assert load_settings({}).allow_dev_auth is False
    assert load_settings({"ALLOW_DEV_AUTH": "true"}).allow_dev_auth is True


# --- timeline ---------------------------------------------------------------

def test_moment_with_offset_is_converted_to_utc():
    m = parse_moment("2027-01-01T12:00:00+03:00", "X")
    assert m == datetime(2027, 1, 1, 9, 0, tzinfo=timezone.utc)
    assert m.utcoffset() == timedelta(0)


def test_moment_z_suffix():
    assert parse_moment("2027-01-01T12:00:00Z", "X") == datetime(2027, 1, 1, 12, tzinfo=timezone.utc)


def test_moment_empty_is_none():
    assert parse_moment("", "X") is None


@pytest.mark.parametrize("raw", ["2027-01-01T12:00:00", "2027-01-01", "tomorrow"])
def test_moment_without_zone_or_garbage_rejected(raw):
    with pytest.raises(ConfigError) as exc:
        parse_moment(raw, "PROFILES_LOCK_AT")
    assert "PROFILES_LOCK_AT" in str(exc.value)


def test_timeline_settings_loaded():
    s = load_settings({
        "PROFILES_LOCK_AT": "2026-12-01T12:00:00Z",
        "DRAW_AT": "2026-12-02T12:00:00Z",
        "GIFT_DEADLINE": "2026-12-20T12:00:00Z",
    })
    assert s.profiles_lock_at.day == 1 and s.draw_at.day == 2 and s.gift_deadline.day == 20


def test_reminder_hours_default_and_validation():
    assert load_settings({}).reminder_hours_before_lock == 48
    assert load_settings({"REMINDER_HOURS_BEFORE_LOCK": "24"}).reminder_hours_before_lock == 24
    for bad in ("x", "-1"):
        with pytest.raises(ConfigError):
            load_settings({"REMINDER_HOURS_BEFORE_LOCK": bad})


def test_auto_draw_off_by_default_and_refused_when_enabled():
    assert load_settings({}).auto_draw is False
    assert load_settings({"AUTO_DRAW": "false"}).auto_draw is False
    with pytest.raises(ConfigError):
        load_settings({"AUTO_DRAW": "true"})


def test_warning_when_lock_not_set(caplog):
    log = logging.getLogger("test.config")
    with caplog.at_level(logging.WARNING, logger="test.config"):
        warn_about_settings(load_settings({}), log)
    assert "PROFILES_LOCK_AT" in caplog.text


def test_no_warning_when_lock_set(caplog):
    log = logging.getLogger("test.config")
    with caplog.at_level(logging.WARNING, logger="test.config"):
        warn_about_settings(load_settings({
            "PROFILES_LOCK_AT": "2026-12-01T12:00:00Z", "SITE_URL": "https://santa.example.test",
            "NOTIFY_BOT_TOKEN": "x"}), log)
    assert caplog.text == ""


def test_warning_when_site_url_missing(caplog):
    log = logging.getLogger("test.config")
    with caplog.at_level(logging.WARNING, logger="test.config"):
        warn_about_settings(load_settings({
            "PROFILES_LOCK_AT": "2026-12-01T12:00:00Z", "NOTIFY_BOT_TOKEN": "x"}), log)
    assert "SITE_URL" in caplog.text and "PROFILES_LOCK_AT" not in caplog.text


def test_no_site_url_warning_in_dev_mode(caplog):
    log = logging.getLogger("test.config")
    with caplog.at_level(logging.WARNING, logger="test.config"):
        warn_about_settings(load_settings({
            "PROFILES_LOCK_AT": "2026-12-01T12:00:00Z", "ALLOW_DEV_AUTH": "true",
            "NOTIFY_BOT_TOKEN": "x"}), log)
    assert caplog.text == ""


def test_warning_when_notify_token_missing(caplog):
    log = logging.getLogger("test.config")
    with caplog.at_level(logging.WARNING, logger="test.config"):
        warn_about_settings(load_settings({
            "PROFILES_LOCK_AT": "2026-12-01T12:00:00Z", "ALLOW_DEV_AUTH": "true"}), log)
    assert "NOTIFY_BOT_TOKEN" in caplog.text


def test_secrets_are_not_in_settings_repr():
    s = load_settings({
        "NOTIFY_BOT_TOKEN": "123456:SECRET-TOKEN-xyz", "SESSION_SECRET": "sess-secret",
        "DATABASE_URL": "postgresql://u:db-password@h/db",
        "AUTH_DATABASE_URL": "postgresql://u:auth-password@h/db"})
    text = repr(s)
    for secret in ("SECRET-TOKEN-xyz", "sess-secret", "db-password", "auth-password"):
        assert secret not in text


# --- DISPLAY_TIMEZONE ----------------------------------------------------------

def test_display_timezone_defaults_to_moscow():
    assert load_settings({}).display_timezone == "Europe/Moscow"
    assert load_settings({"DISPLAY_TIMEZONE": ""}).display_timezone == "Europe/Moscow"
    assert load_settings({"DISPLAY_TIMEZONE": "  "}).display_timezone == "Europe/Moscow"


@pytest.mark.parametrize("name", ["UTC", "Asia/Tokyo", "America/New_York", "Europe/Moscow"])
def test_display_timezone_accepts_iana_names(name):
    assert load_settings({"DISPLAY_TIMEZONE": f" {name} "}).display_timezone == name


@pytest.mark.parametrize("raw", ["Mars/Base", "Moscow", "Europe", "+03:00", "MSK-3", "../etc/passwd", "/etc/passwd", "a\x00b"])
def test_display_timezone_rejects_anything_else_with_a_clear_message(raw):
    with pytest.raises(ConfigError) as exc:
        load_settings({"DISPLAY_TIMEZONE": raw})
    assert "DISPLAY_TIMEZONE must be an IANA timezone name" in str(exc.value)
    assert "Europe/Moscow" in str(exc.value)

def test_display_timezone_error_does_not_depend_on_the_value():
    """Same words for every bad value: nothing from the input is echoed back."""
    messages = set()
    for raw in ("Mars/Base", "secret-looking-value", "/etc/passwd"):
        with pytest.raises(ConfigError) as exc:
            load_settings({"DISPLAY_TIMEZONE": raw})
        messages.add(str(exc.value))
    assert len(messages) == 1

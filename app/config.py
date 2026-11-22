"""Application settings. Everything comes from environment variables."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Mapping, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


_TRUE = ("1", "true", "yes")
DEFAULT_DISPLAY_TIMEZONE = "Europe/Moscow"


class ConfigError(ValueError):
    """Raised when an environment variable has an invalid format."""


def _csv(raw: str) -> List[str]:
    return [p.strip() for p in raw.split(",") if p.strip()]


def parse_id_list(raw: str, name: str) -> List[int]:
    try:
        return [int(p) for p in _csv(raw)]
    except ValueError:
        raise ConfigError(f"{name} must be comma-separated integers")


def parse_moment(raw: str, name: str) -> Optional[datetime]:
    """Parse an ISO 8601 timestamp that carries a timezone; return it in UTC.

    Empty means "not set". A timestamp without a zone is rejected: it would be
    ambiguous between the server's and the organizer's timezone.
    """
    if not raw:
        return None
    try:
        moment = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith("Z") else raw)
    except ValueError:
        raise ConfigError(f"{name} must be an ISO 8601 timestamp, e.g. 2027-01-01T12:00:00+03:00")
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ConfigError(f"{name} must include a timezone offset, e.g. +03:00 or Z")
    return moment.astimezone(timezone.utc)


def parse_display_timezone(raw: str) -> str:
    """The IANA zone every date on the site is shown in (empty: Europe/Moscow).

    Checked at startup, so a typo is a clear refusal and not a page that breaks later.
    The message does not echo the value.
    """
    name = raw or DEFAULT_DISPLAY_TIMEZONE
    try:
        return ZoneInfo(name).key
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ConfigError(
            "DISPLAY_TIMEZONE must be an IANA timezone name such as Europe/Moscow or UTC "
            "(leave it empty for Europe/Moscow)"
        )


def parse_admin_ids(raw: str) -> List[int]:
    return parse_id_list(raw, "ADMIN_TG_IDS")


def parse_pinned_pairs(raw: str) -> List[Tuple[int, int]]:
    """Parse "giver:receiver,giver:receiver" into a list of int tuples.

    Error messages deliberately do not echo the offending values.
    """
    pairs: List[Tuple[int, int]] = []
    for item in _csv(raw):
        giver, sep, receiver = item.partition(":")
        if not sep:
            raise ConfigError("SANTA_PINNED_PAIRS must look like giver:receiver,...")
        try:
            pairs.append((int(giver), int(receiver)))
        except ValueError:
            raise ConfigError("SANTA_PINNED_PAIRS must contain integer ids")
    return pairs


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default="", repr=False)
    auth_adapter: str = "heylark"
    auth_database_url: str = field(default="", repr=False)
    auth_app_name: str = ""
    session_secret: str = field(default="", repr=False)
    login_url: str = ""
    allow_dev_auth: bool = False
    dev_participants: List[int] = field(default_factory=list)
    admin_tg_ids: List[int] = field(default_factory=list)
    notify_bot_token: str = field(default="", repr=False)
    event_name: str = ""
    site_url: str = ""
    budget: str = ""
    # All moments are timezone-aware, in UTC. None means "not set".
    profiles_lock_at: Optional[datetime] = None
    draw_at: Optional[datetime] = None
    gift_deadline: Optional[datetime] = None
    reminder_hours_before_lock: int = 48
    # The zone dates are SHOWN in (a name, e.g. "Europe/Moscow"); moments stay UTC everywhere else.
    display_timezone: str = DEFAULT_DISPLAY_TIMEZONE
    static_dir: str = ""
    auto_draw: bool = False
    pinned_pairs: List[Tuple[int, int]] = field(default_factory=list, repr=False)


def _parse_hours(raw: str) -> int:
    if not raw:
        return 48
    try:
        hours = int(raw)
    except ValueError:
        raise ConfigError("REMINDER_HOURS_BEFORE_LOCK must be a non-negative integer")
    if hours < 0:
        raise ConfigError("REMINDER_HOURS_BEFORE_LOCK must be a non-negative integer")
    return hours


def _parse_auto_draw(raw: str) -> bool:
    if raw.lower() in _TRUE:
        raise ConfigError("AUTO_DRAW is not implemented yet; leave it false")
    return False


def warn_about_settings(settings: Settings, log: logging.Logger) -> None:
    """Log configuration that is legal but risky. Called once at startup."""
    if settings.profiles_lock_at is None:
        log.warning(
            "PROFILES_LOCK_AT is not set: cards never lock and the draw can be run at any "
            "time. Set it in production."
        )
    if not settings.notify_bot_token:
        log.warning("NOTIFY_BOT_TOKEN is not set: Telegram notifications are disabled.")
    if not settings.site_url and not settings.allow_dev_auth:
        log.warning(
            "SITE_URL is not set: every state-changing request will be rejected "
            "(it is the only allowed Origin)."
        )


def load_settings(env: Optional[Mapping[str, str]] = None) -> Settings:
    e = os.environ if env is None else env

    def get(key: str, default: str = "") -> str:
        return (e.get(key) or default).strip()

    return Settings(
        database_url=get("DATABASE_URL"),
        auth_adapter=get("AUTH_ADAPTER", "heylark"),
        auth_database_url=get("AUTH_DATABASE_URL"),
        auth_app_name=get("AUTH_APP_NAME"),
        session_secret=get("SESSION_SECRET"),
        login_url=get("LOGIN_URL"),
        allow_dev_auth=get("ALLOW_DEV_AUTH").lower() in _TRUE,
        dev_participants=parse_id_list(get("DEV_PARTICIPANTS"), "DEV_PARTICIPANTS"),
        admin_tg_ids=parse_admin_ids(get("ADMIN_TG_IDS")),
        notify_bot_token=get("NOTIFY_BOT_TOKEN"),
        event_name=get("EVENT_NAME"),
        site_url=get("SITE_URL"),
        budget=get("BUDGET"),
        profiles_lock_at=parse_moment(get("PROFILES_LOCK_AT"), "PROFILES_LOCK_AT"),
        draw_at=parse_moment(get("DRAW_AT"), "DRAW_AT"),
        gift_deadline=parse_moment(get("GIFT_DEADLINE"), "GIFT_DEADLINE"),
        reminder_hours_before_lock=_parse_hours(get("REMINDER_HOURS_BEFORE_LOCK")),
        auto_draw=_parse_auto_draw(get("AUTO_DRAW")),
        display_timezone=parse_display_timezone(get("DISPLAY_TIMEZONE")),
        static_dir=get("STATIC_DIR", "frontend/dist"),
        pinned_pairs=parse_pinned_pairs(get("SANTA_PINNED_PAIRS")),
    )

"""Application settings. Everything comes from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Mapping, Optional, Tuple


class ConfigError(ValueError):
    """Raised when an environment variable has an invalid format."""


def _csv(raw: str) -> List[str]:
    return [p.strip() for p in raw.split(",") if p.strip()]


def parse_id_list(raw: str, name: str) -> List[int]:
    try:
        return [int(p) for p in _csv(raw)]
    except ValueError:
        raise ConfigError(f"{name} must be comma-separated integers")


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
    database_url: str = ""
    auth_adapter: str = "heylark"
    auth_database_url: str = ""
    auth_app_name: str = ""
    session_secret: str = ""
    login_url: str = ""
    allow_dev_auth: bool = False
    dev_participants: List[int] = field(default_factory=list)
    admin_tg_ids: List[int] = field(default_factory=list)
    notify_bot_token: str = ""
    event_name: str = ""
    site_url: str = ""
    budget: str = ""
    deadline: str = ""
    pinned_pairs: List[Tuple[int, int]] = field(default_factory=list, repr=False)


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
        allow_dev_auth=get("ALLOW_DEV_AUTH").lower() in ("1", "true", "yes"),
        dev_participants=parse_id_list(get("DEV_PARTICIPANTS"), "DEV_PARTICIPANTS"),
        admin_tg_ids=parse_admin_ids(get("ADMIN_TG_IDS")),
        notify_bot_token=get("NOTIFY_BOT_TOKEN"),
        event_name=get("EVENT_NAME"),
        site_url=get("SITE_URL"),
        budget=get("BUDGET"),
        deadline=get("DEADLINE"),
        pinned_pairs=parse_pinned_pairs(get("SANTA_PINNED_PAIRS")),
    )

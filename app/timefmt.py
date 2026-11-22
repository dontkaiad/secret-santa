"""A moment as text for people (bot messages): in DISPLAY_TIMEZONE, with the zone named.

The site does the same in the browser (frontend/src/format.js): "МСК" for Europe/Moscow, the
short name for any other zone. API answers and logs keep UTC and do not use this.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

MOSCOW = "Europe/Moscow"


def zone_label(moment: datetime) -> str:
    """The short name of the zone `moment` is in. tzdata has no letters for some zones and
    gives "+04"; those are written GMT+4, like the site does."""
    if getattr(moment.tzinfo, "key", "").lower() == MOSCOW.lower():
        return "МСК"
    name = moment.tzname() or ""
    if name[:1] in ("+", "-"):
        hours, minutes = name[1:3], name[3:5]
        return f"GMT{name[0]}{int(hours)}" + (f":{minutes}" if minutes and int(minutes) else "")
    return name


def format_moment(moment: datetime, zone: str) -> str:
    """"01.12.2026 15:00 МСК": date, time and the zone, in the zone named `zone`."""
    local = moment.astimezone(ZoneInfo(zone))
    return f"{local:%d.%m.%Y %H:%M} {zone_label(local)}"

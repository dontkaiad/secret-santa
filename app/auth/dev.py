"""Local-development adapter: trusts an X-User-Id header.

Anyone can impersonate anyone, so it refuses to start unless ALLOW_DEV_AUTH is
set. Never enable it on a public deployment.
"""
from __future__ import annotations

from typing import List, Optional

from app.auth.base import Candidate
from app.config import Settings

HEADER = "x-user-id"


class DevAdapter:
    def __init__(self, settings: Settings):
        if not settings.allow_dev_auth:
            raise RuntimeError("the dev auth adapter requires ALLOW_DEV_AUTH=true")

    def get_tg_id(self, request) -> Optional[int]:
        raw = request.headers.get(HEADER)
        try:
            return int(raw) if raw else None
        except ValueError:
            return None

    def has_access(self, tg_id: int) -> bool:
        return True

    def get_display_name(self, tg_id: int) -> Optional[str]:
        return None

    def list_candidates(self) -> List[Candidate]:
        return []

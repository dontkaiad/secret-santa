"""Auth adapter interface.

The app never talks to a concrete auth scheme. It asks an adapter who the
caller is, whether they may use the app, and how to display them. To plug in
your own scheme, implement this protocol and set AUTH_ADAPTER=module.path:Class
(the class is instantiated with the app Settings).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Protocol


@dataclass(frozen=True)
class Participant:
    """A person in the game. Participation is decided by the adapter alone."""
    tg_id: int
    name: Optional[str] = None


class AuthAdapter(Protocol):
    def get_tg_id(self, request) -> Optional[int]:
        """Telegram id of the caller, or None when not authenticated.

        `request` is the web request; adapters read .cookies / .headers.
        """

    def has_access(self, tg_id: int) -> bool:
        """True if this user may use the app at all (i.e. is a participant)."""

    def get_display_name(self, tg_id: int) -> Optional[str]:
        """A name to prefill in the user's card, if known."""

    def list_participants(self) -> List[Participant]:
        """Everyone with access, as of now. The draw takes its roster from here."""

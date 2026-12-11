"""Telegram notifications through the Bot API, with at-most-once delivery.

* The Bot API URL contains the bot token. Nothing here ever logs, stores or
  returns a URL or an exception text from the HTTP client; failures are reduced
  to short codes ("forbidden", "network_error", ...).
* Before sending, the (kind, recipient) row in notify_log is CLAIMED atomically.
  A restart in the middle of a mailing therefore never repeats a message; a row
  left in 'sending' by a crash is reported to the organizer, not resent.
* Permanent failures (403 no /start, 400 chat not found) are not retried.
  Transient ones are retried up to MAX_ATTEMPTS with a pause.
* The caller sends AFTER its own database commit: a failed mailing never rolls
  anything back.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Union
from urllib.parse import quote

import httpx
import psycopg

from app.config import Settings
from app.timefmt import format_moment

logger = logging.getLogger("secret_santa.notify")

TextFor = Callable[[psycopg.Connection, int], str]   # a message that differs per recipient

MAX_ATTEMPTS = 3
DEFAULT_PAUSE = 0.1          # seconds between messages (~10/s, Telegram allows ~30/s)
DEFAULT_RETRY_PAUSE = 30.0   # seconds before a retry round
MAX_RATE_LIMIT_WAITS = 5
MAX_RETRY_AFTER = 60.0

DRAW_DONE = "draw_done"
GIFT_SENT = "gift_sent"
FILL_REMINDER = "fill_reminder"

SENDING, SENT, FAILED, BLOCKED = "sending", "sent", "failed", "blocked"


# --- the Bot API ------------------------------------------------------------

@dataclass(frozen=True)
class SendResult:
    ok: bool
    permanent: bool = False
    retry_after: float = 0.0
    code: str = "ok"


OK = SendResult(True)


class BotApiSender:
    def __init__(self, token: str, *, client: Optional[httpx.Client] = None,
                 base_url: str = "https://api.telegram.org", timeout: float = 10.0):
        # httpx logs every request URL at INFO, and the URL carries the token.
        for name in ("httpx", "httpcore"):
            logging.getLogger(name).setLevel(logging.WARNING)
        self._token = token
        self._base = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=timeout)

    def __repr__(self) -> str:
        return "BotApiSender()"

    def send(self, chat_id: int, text: str) -> SendResult:
        url = f"{self._base}/bot{self._token}/sendMessage"
        try:
            response = self._client.post(
                url, json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True})
        except Exception:
            # Deliberately discarded: the exception text may contain the URL.
            return SendResult(False, code="network_error")
        return self._interpret(response)

    @staticmethod
    def _interpret(response: httpx.Response) -> SendResult:
        status = response.status_code
        if status == 200:
            return OK
        try:
            payload = response.json()
        except Exception:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        if status == 429:
            params = payload.get("parameters")
            wait = params.get("retry_after") if isinstance(params, dict) else None
            return SendResult(False, retry_after=float(wait) if isinstance(wait, (int, float)) else 1.0,
                              code="rate_limited")
        if status == 403:
            return SendResult(False, permanent=True, code="forbidden")
        if status == 400:
            description = str(payload.get("description", "")).lower()
            code = "chat_not_found" if "chat not found" in description else "bad_request"
            return SendResult(False, permanent=True, code=code)
        if status in (401, 404):
            return SendResult(False, code="bot_unauthorized")   # a config problem: fix the token and resend
        if status >= 500:
            return SendResult(False, code="server_error")
        return SendResult(False, permanent=True, code="bad_request")


# --- message texts ------------------------------------------------------------

def _link(settings: Settings) -> str:
    return f"\n{settings.site_url}" if settings.site_url else ""


def draw_done_text(settings: Settings) -> str:
    head = f"«{settings.event_name}»: жеребьёвка прошла" if settings.event_name else "Жеребьёвка прошла"
    return f"🎄 {head}, заходи на сайт.{_link(settings)}"


# The page that follows a parcel. The ONLY place the address is written on the backend; it is the same
# one as TRACK_URL_TEMPLATE in frontend/src/trackingLink.js (a test keeps the two equal).
TRACK_URL_TEMPLATE = "https://t.17track.net/ru#nums="


def tracking_url(tracking: str) -> str:
    """Scheme, host and path come from the template; the number only ever as a percent-encoded value
    after "#nums=", so nothing typed by a person can change where the link goes."""
    return TRACK_URL_TEMPLATE + quote(tracking, safe="")


def gift_sent_text(settings: Settings, tracking: Optional[str] = None, pickup: Optional[str] = None) -> str:
    """Plain text, no parse_mode (see BotApiSender.send): a tracking number may hold any
    character and is shown as typed, then once more as a link to follow the parcel. The pickup place,
    if there is one, is a line of its own after that and is NOT part of the link: only the tracking
    number goes to the tracking site. Never names the giver."""
    track = f"\nТрек-номер: {tracking}\nПроверить посылку: {tracking_url(tracking)}" if tracking else ""
    where = f"\nГде забирать: {pickup}" if pickup else ""
    return f"🎁 Твой тайный санта отправил тебе подарок. Жди посылку!{track}{where}{_link(settings)}"


def fill_reminder_text(settings: Settings, lock_at: datetime) -> str:
    when = format_moment(lock_at, settings.display_timezone)    # the same zone the site shows
    return (f"🎄 Твоя карточка тайного санты ещё не заполнена. "
            f"Карточки закроются {when}.{_link(settings)}")


# --- delivery with claims -----------------------------------------------------

def claim_slot(conn: psycopg.Connection, kind: str, tg_id: int, statuses: Sequence[str],
               max_attempts: Optional[int]) -> bool:
    """Atomically take the (kind, recipient) slot. False if someone else has it
    or it is already delivered / not eligible for another attempt."""
    row = conn.execute(
        "INSERT INTO notify_log (kind, tg_id, status, attempts) VALUES (%s, %s, 'sending', 1) "
        "ON CONFLICT (kind, tg_id) DO UPDATE SET status = 'sending', error = '', "
        "attempts = notify_log.attempts + 1, updated_at = now() "
        "WHERE notify_log.status = ANY(%s) "
        "AND (%s::int IS NULL OR notify_log.attempts < %s::int) "
        "RETURNING attempts",
        (kind, tg_id, list(statuses), max_attempts, max_attempts)).fetchone()
    conn.commit()
    return row is not None


class Notifier:
    def __init__(self, sender, connect: Callable[[], psycopg.Connection], settings: Settings, *,
                 pause: float = DEFAULT_PAUSE, retry_pause: float = DEFAULT_RETRY_PAUSE,
                 sleep: Callable[[float], None] = time.sleep, alerts=None):
        self.sender = sender
        self.connect = connect
        self.settings = settings
        self.pause = pause
        self.retry_pause = retry_pause
        self.sleep = sleep
        self.alerts = alerts          # optional ops alerts: counters only

    # public API: one method per message kind -----------------------------------

    def notify_draw_done(self, tg_ids: Iterable[int], *, manual: bool = False,
                         include_unconfirmed: bool = False) -> None:
        self.send_batch(DRAW_DONE, tg_ids, draw_done_text(self.settings),
                        manual=manual, include_unconfirmed=include_unconfirmed)

    def notify_gift_sent(self, tg_ids: Iterable[int], *, manual: bool = False,
                         include_unconfirmed: bool = False) -> None:
        # The text differs per recipient (the tracking number and the pickup place are on the draw row
        # of whoever gives to them), so it is built at send time: a retry or a manual resend carries them too.
        def text_for(conn: psycopg.Connection, tg_id: int) -> str:
            row = conn.execute(
                "SELECT tracking, pickup FROM draw WHERE receiver_tg_id = %s AND gift_status = 'sent'",
                (tg_id,)).fetchone()
            return gift_sent_text(self.settings, row["tracking"] if row else None,
                                  row["pickup"] if row else None)

        self.send_batch(GIFT_SENT, tg_ids, text_for, manual=manual, include_unconfirmed=include_unconfirmed)

    def notify_fill_reminder(self, tg_ids: Iterable[int], lock_at: datetime) -> None:
        self.send_batch(FILL_REMINDER, tg_ids, fill_reminder_text(self.settings, lock_at))

    # the engine -----------------------------------------------------------------

    def send_batch(self, kind: str, tg_ids: Iterable[int], text: Union[str, TextFor], *,
                   manual: bool = False, include_unconfirmed: bool = False) -> None:
        """Send `text` to everyone not yet served for `kind`. `text` is a string, or a function
        (connection, tg_id) -> string when the message differs per recipient.

        Automatic runs retry only transient failures, MAX_ATTEMPTS in total.
        A manual run (the organizer's button) also retries blocked recipients
        (they may have pressed /start since) and, if asked, recipients left
        'sending' by a crash (at the risk of a duplicate).
        """
        statuses = [FAILED]
        if manual:
            statuses.append(BLOCKED)
            if include_unconfirmed:
                statuses.append(SENDING)
        max_attempts = None if manual else MAX_ATTEMPTS

        pending = list(dict.fromkeys(tg_ids))
        outcomes: Dict[int, str] = {}                 # last result per recipient served in THIS run
        conn = self.connect()
        try:
            for round_no in range(MAX_ATTEMPTS):
                retry: List[int] = []
                for tg_id in pending:
                    outcome = self._deliver(conn, kind, tg_id, text, statuses, max_attempts)
                    if outcome == "skipped":
                        continue
                    outcomes[tg_id] = outcome
                    self.sleep(self.pause)
                    if outcome == FAILED:
                        retry.append(tg_id)
                if not retry or round_no == MAX_ATTEMPTS - 1:
                    break
                pending = retry
                self.sleep(self.retry_pause)
        finally:
            conn.close()
        if self.alerts is not None:
            failed = sum(1 for v in outcomes.values() if v == FAILED)
            blocked = sum(1 for v in outcomes.values() if v == BLOCKED)
            self.alerts.mailing_problems(kind, failed, blocked)

    def _deliver(self, conn: psycopg.Connection, kind: str, tg_id: int, text: Union[str, TextFor],
                 statuses: Sequence[str], max_attempts: Optional[int]) -> str:
        if not self._claim(conn, kind, tg_id, statuses, max_attempts):
            return "skipped"
        try:
            body = text(conn, tg_id) if callable(text) else text
            conn.commit()                                  # no transaction stays open during the HTTP call
        except Exception:
            conn.rollback()
            result = SendResult(False, code="text_error")  # retried like any transient failure; no text kept
        else:
            result = self._send(tg_id, body)
        status = SENT if result.ok else (BLOCKED if result.permanent else FAILED)
        conn.execute(
            "UPDATE notify_log SET status = %s, error = %s, updated_at = now() "
            "WHERE kind = %s AND tg_id = %s",
            (status, "" if result.ok else result.code, kind, tg_id))
        conn.commit()
        return status

    _claim = staticmethod(claim_slot)

    def _send(self, tg_id: int, text: str) -> SendResult:
        result = SendResult(False, code="rate_limited")
        for _ in range(MAX_RATE_LIMIT_WAITS):
            try:
                result = self.sender.send(tg_id, text)
            except Exception:
                return SendResult(False, code="network_error")   # never keep the exception text
            if result.code != "rate_limited":
                return result
            self.sleep(min(max(result.retry_after, 0.0), MAX_RETRY_AFTER))
        return result

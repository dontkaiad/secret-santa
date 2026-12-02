"""Operational alerts to a Telegram ops chat: things only the app can see.

* Optional. Without TG_LOG_BOT_TOKEN and TG_LOG_CHAT_ID every call is a no-op (one
  WARNING at startup), so a fork runs fine without it. This is an ops bot, not
  the NOTIFY_BOT_TOKEN one that messages participants.
* Never in the way: a short timeout, every error swallowed, and delivery runs in
  a background thread (except at startup, where the process is about to die).
* Never spammy: the same kind is sent at most once per 15 minutes (in-process; the
  app runs one worker). The 5xx burst has its own rules, see ErrorBurst.
* Never revealing: texts are built from counters, exception CLASS names and ROUTE
  TEMPLATES (`/api/admin/participants/{pid}`, never the real path) only. No names,
  ids, addresses, pairs, tokens or exception messages go in, so there is nothing to
  leak. The Bot API URL carries the token, so httpx's request logging is switched
  off and failures are logged by class name alone.
* One look: every message follows the ops-group template (the same as
  ops/ops-notify.sh in heylark-infra): `<emoji> <b>🎅 santa</b> · <word>`, a title
  line and an optional italic line, parse_mode HTML.
"""
from __future__ import annotations

import html
import logging
import os
import threading
import time
from collections import Counter, deque
from typing import Callable, Deque, Dict, List, Mapping, Optional, Sequence, Tuple

import httpx

logger = logging.getLogger("secret_santa.alerts")

ENV_TOKEN = "TG_LOG_BOT_TOKEN"
ENV_CHAT = "TG_LOG_CHAT_ID"
ENV_THREAD = "TG_LOG_THREAD_SANTA"

LABEL = "🎅 santa"                 # emoji and project key as in heylark-infra/ops/topics.env; the topic id is never spelled out here
TIMEOUT = 5.0                      # seconds for one Bot API call
MIN_INTERVAL = 15 * 60             # the same kind at most this often
BURST_COUNT = 3                    # 5xx answers ...
BURST_WINDOW = 5 * 60              # ... within this many seconds make one alert
BURST_QUIET = 10 * 60              # this long without a 5xx: "recovered"
BURST_TOP = 3                      # route/status pairs named in the alert
BURST_MIN_GAP = 60                 # a CHANGED picture is repeated at most this often


def _int(raw: str) -> Optional[int]:
    try:
        return int(raw.strip())
    except (ValueError, AttributeError):
        return None


def format_alert(emoji: str, word: str, title: str = "", body: str = "") -> str:
    """Header, title line, italic line: the same shape as error/warn/recovered in ops-notify.sh.
    Title and body are HTML-escaped (parse_mode is HTML)."""
    msg = f"{emoji} <b>{LABEL}</b> · {word}"
    if title:
        msg += "\n" + html.escape(title, quote=False)
    if body:
        msg += "\n<i>" + html.escape(body, quote=False) + "</i>"
    return msg


class Alerts:
    def __init__(self, token: str = "", chat_id: Optional[int] = None, thread_id: Optional[int] = None, *,
                 client: Optional[httpx.Client] = None, base_url: str = "https://api.telegram.org",
                 timeout: float = TIMEOUT, clock: Callable[[], float] = time.monotonic,
                 interval: float = MIN_INTERVAL, background: bool = True, silent: bool = False):
        # httpx logs every request URL at INFO, and the URL carries the token.
        for name in ("httpx", "httpcore"):
            logging.getLogger(name).setLevel(logging.WARNING)
        self._token = token
        self._chat_id = chat_id
        self._thread_id = thread_id
        self._base = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=timeout)
        self._clock = clock
        self._interval = interval
        self._background = background
        self._silent = silent               # no sound (the live test scripts/ops_test.py sends silently)
        self._last: Dict[str, float] = {}
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return "Alerts()"

    @property
    def enabled(self) -> bool:
        return bool(self._token and self._chat_id)

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None, *, warn: bool = True, **kwargs) -> "Alerts":
        """Build from TG_LOG_*; anything missing or malformed gives a disabled instance
        (alerts must never be the reason the app does not start)."""
        e = os.environ if env is None else env
        token = (e.get(ENV_TOKEN) or "").strip()
        chat_raw = (e.get(ENV_CHAT) or "").strip()
        thread_raw = (e.get(ENV_THREAD) or "").strip()
        chat_id = _int(chat_raw) if chat_raw else None
        thread_id = _int(thread_raw) if thread_raw else None
        if not token or not chat_raw:
            if warn:
                logger.warning("%s / %s are not set: operational alerts are disabled.", ENV_TOKEN, ENV_CHAT)
            return cls(**kwargs)
        if chat_id is None or (thread_raw and thread_id is None):
            if warn:
                logger.warning("%s or %s is not a number: operational alerts are disabled.",
                               ENV_CHAT, ENV_THREAD)
            return cls(**kwargs)
        return cls(token, chat_id, thread_id, **kwargs)

    # --- sending ---------------------------------------------------------------

    def send(self, kind: str, text: str, *, wait: bool = False, force: bool = False) -> bool:
        """Send `text` (already in the template) unless this `kind` went out within the interval.
        Returns whether it was accepted for sending. Never raises. `wait` sends in the calling
        thread (for the last words of a process that is about to exit). `force` skips the
        interval (the burst alert and its "recovered" have their own rules)."""
        try:
            if not self.enabled:
                return False
            with self._lock:
                now = self._clock()
                previous = self._last.get(kind)
                if not force and previous is not None and now - previous < self._interval:
                    return False
                self._last[kind] = now          # recorded before sending: a dead Telegram is not hammered
            if wait or not self._background:
                self._post(text)
            else:
                threading.Thread(target=self._post, args=(text,), daemon=True).start()
            return True
        except Exception:
            return False

    def deliver(self, text: str, *, silent: bool = False) -> bool:
        """Send `text` now, in the calling thread, with no interval rule, and say whether Telegram
        accepted it. For events that keep their own once-only record (the organizer's progress
        messages, see app/admin_alerts.py). Never raises."""
        try:
            return self.enabled and self._post(text, silent=silent)
        except Exception:
            return False

    def _post(self, text: str, silent: bool = False) -> bool:
        payload = {"chat_id": self._chat_id, "text": text, "parse_mode": "HTML",
                   "disable_web_page_preview": True}
        if self._thread_id is not None:
            payload["message_thread_id"] = self._thread_id
        if self._silent or silent:
            payload["disable_notification"] = True
        try:
            response = self._client.post(f"{self._base}/bot{self._token}/sendMessage", json=payload)
            if response.status_code != 200:
                logger.warning("alert not delivered (HTTP %d)", response.status_code)
                return False
            return True
        except Exception as exc:
            # Only the class: the message of an httpx error contains the URL, i.e. the token.
            logger.warning("alert not delivered (%s)", type(exc).__name__)
            return False

    # --- the events (counters, class names and route templates only) -----------

    def startup_failed(self, stage: str, error_class: str = "", missing: Sequence[str] = ()) -> None:
        parts = []
        if error_class:
            parts.append(f"ошибка: {error_class}")
        if missing:
            parts.append("не задано: " + ", ".join(missing))
        self.send(f"startup:{stage}",
                  format_alert("🔴", "error", f"не стартовал: {stage}", " · ".join(parts)), wait=True)

    def lock_not_set(self) -> None:
        self.send("lock_not_set", format_alert(
            "🟠", "warning", "PROFILES_LOCK_AT не задан",
            "карточки не закроются сами, жеребьёвку можно запустить в любой момент"))

    def draw_done(self, participants: int, incomplete: int, force: bool) -> None:
        self.send("draw_done", format_alert(
            "🎲", "draw", "жеребьёвка выполнена",
            f"участников: {participants} · карточек не заполнено: {incomplete} · force: {'да' if force else 'нет'}"))

    def mailing_problems(self, kind: str, failed: int, blocked: int) -> None:
        if failed > 0 or blocked > 0:
            self.send(f"mailing:{kind}", format_alert(
                "🟠", "warning", f"рассылка «{kind}» дошла не до всех",
                f"не доставлено (failed): {failed} · закрыли бота (blocked): {blocked}"))

    def task_failed(self, task: str, error_class: str) -> None:
        self.send(f"task:{task}", format_alert("🔴", "error", f"фоновая задача {task} упала", error_class))

    def error_burst(self, count: int, top: Sequence[Tuple[str, int, int]] = ()) -> None:
        """`top`: (route template, status, count) triples, most frequent first."""
        names = " · ".join(f"{route} {status} ×{n}" for route, status, n in top)
        self.send("error_burst", format_alert(
            "🔴", "error", f"всплеск ошибок 5xx: {count} за {BURST_WINDOW // 60} мин", names), force=True)

    def burst_recovered(self, total: int) -> None:
        self.send("error_burst_recovered", format_alert(
            "🟢", "recovered", f"ошибки 5xx прекратились (тихо {BURST_QUIET // 60} мин)",
            f"за время сбоя: {total}"), force=True)


class ErrorBurst:
    """Counts 5xx answers by (route template, status).

    * BURST_COUNT inside BURST_WINDOW make ONE alert that names the top BURST_TOP pairs
      ("POST /api/admin/draw 500 ×2 · GET /api/me 502 ×1"): templates, never real paths.
    * It repeats only when the picture CHANGES (the set of top pairs differs); more of the
      same stays silent.
    * After BURST_QUIET without a single 5xx, `tick()` sends one "🟢 recovered" and resets.
    """

    def __init__(self, alerts: Alerts, clock: Callable[[], float] = time.monotonic):
        self._alerts = alerts
        self._clock = clock
        self._events: Deque[Tuple[float, Tuple[str, int]]] = deque()
        self._signature: Optional[frozenset] = None      # the top pairs of the last alert; None = no incident
        self._last_event = 0.0
        self._last_alert = 0.0
        self._total = 0                                  # 5xx since the incident began
        self._lock = threading.Lock()

    def record(self, route: str = "(unmatched)", status: int = 500) -> None:
        try:
            alert = None
            with self._lock:
                now = self._clock()
                self._events.append((now, (route, int(status))))
                while self._events and now - self._events[0][0] > BURST_WINDOW:
                    self._events.popleft()
                self._last_event = now
                if self._signature is not None:
                    self._total += 1
                if len(self._events) >= BURST_COUNT:
                    counts = Counter(key for _, key in self._events)
                    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:BURST_TOP]
                    signature = frozenset(key for key, _ in top)
                    if signature != self._signature and (
                            self._signature is None or now - self._last_alert >= BURST_MIN_GAP):
                        if self._signature is None:
                            self._total = len(self._events)
                        self._signature = signature
                        self._last_alert = now
                        alert = (len(self._events), [(r, s, n) for (r, s), n in top])
            if alert:
                self._alerts.error_burst(*alert)
        except Exception:
            pass

    def tick(self) -> None:
        """Called every minute or so: "recovered" once BURST_QUIET passed without a 5xx."""
        try:
            total = 0
            with self._lock:
                if self._signature is None or self._clock() - self._last_event < BURST_QUIET:
                    return
                total = self._total
                self._signature = None
                self._total = 0
                self._events.clear()
            self._alerts.burst_recovered(total)
        except Exception:
            pass


def missing_required_env(env: Optional[Mapping[str, str]] = None) -> List[str]:
    """Names (never values) of the variables the app cannot start without."""
    e = os.environ if env is None else env

    def has(key: str) -> bool:
        return bool((e.get(key) or "").strip())

    missing = [] if has("DATABASE_URL") else ["DATABASE_URL"]
    if ((e.get("AUTH_ADAPTER") or "heylark").strip() or "heylark") == "heylark":
        missing += [k for k in ("SESSION_SECRET", "AUTH_DATABASE_URL", "AUTH_APP_NAME") if not has(k)]
    return missing

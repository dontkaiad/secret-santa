"""Operational alerts to a Telegram ops chat: things only the app can see.

* Optional. Without TG_LOG_BOT_TOKEN and TG_LOG_CHAT_ID every call is a no-op (one
  WARNING at startup), so a fork runs fine without it. This is an ops bot, not
  the NOTIFY_BOT_TOKEN one that messages participants.
* Never in the way: a short timeout, every error swallowed, and delivery runs in
  a background thread (except at startup, where the process is about to die).
* Never spammy: the same kind is sent at most once per 15 minutes (in-process; the
  app runs one worker).
* Never revealing: texts are built from counters and exception CLASS names only.
  No names, ids, addresses, pairs, tokens or exception messages go in, so there
  is nothing to leak. The Bot API URL carries the token, so httpx's request
  logging is switched off and failures are logged by class name alone.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from typing import Callable, Deque, Dict, List, Mapping, Optional, Sequence

import httpx

logger = logging.getLogger("secret_santa.alerts")

ENV_TOKEN = "TG_LOG_BOT_TOKEN"
ENV_CHAT = "TG_LOG_CHAT_ID"
ENV_THREAD = "TG_LOG_THREAD_SANTA"

TIMEOUT = 5.0                      # seconds for one Bot API call
MIN_INTERVAL = 15 * 60             # the same kind at most this often
BURST_COUNT = 5                    # 5xx answers ...
BURST_WINDOW = 5 * 60              # ... within this many seconds make one alert


def _int(raw: str) -> Optional[int]:
    try:
        return int(raw.strip())
    except (ValueError, AttributeError):
        return None


class Alerts:
    def __init__(self, token: str = "", chat_id: Optional[int] = None, thread_id: Optional[int] = None, *,
                 client: Optional[httpx.Client] = None, base_url: str = "https://api.telegram.org",
                 timeout: float = TIMEOUT, clock: Callable[[], float] = time.monotonic,
                 interval: float = MIN_INTERVAL, background: bool = True):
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

    def send(self, kind: str, text: str, *, wait: bool = False) -> bool:
        """Send `text` unless this `kind` went out within the interval. Returns whether
        it was accepted for sending. Never raises. `wait` sends in the calling thread
        (for the last words of a process that is about to exit)."""
        try:
            if not self.enabled:
                return False
            with self._lock:
                now = self._clock()
                previous = self._last.get(kind)
                if previous is not None and now - previous < self._interval:
                    return False
                self._last[kind] = now          # recorded before sending: a dead Telegram is not hammered
            if wait or not self._background:
                self._post(text)
            else:
                threading.Thread(target=self._post, args=(text,), daemon=True).start()
            return True
        except Exception:
            return False

    def _post(self, text: str) -> None:
        payload = {"chat_id": self._chat_id, "text": text, "disable_web_page_preview": True}
        if self._thread_id is not None:
            payload["message_thread_id"] = self._thread_id
        try:
            response = self._client.post(f"{self._base}/bot{self._token}/sendMessage", json=payload)
            if response.status_code != 200:
                logger.warning("alert not delivered (HTTP %d)", response.status_code)
        except Exception as exc:
            # Only the class: the message of an httpx error contains the URL, i.e. the token.
            logger.warning("alert not delivered (%s)", type(exc).__name__)

    # --- the events (counters and class names only) --------------------------

    def startup_failed(self, stage: str, error_class: str = "", missing: Sequence[str] = ()) -> None:
        parts = [f"🚨 Санта не стартовал: {stage}"]
        if error_class:
            parts.append(f"ошибка: {error_class}")
        if missing:
            parts.append("не задано: " + ", ".join(missing))
        self.send(f"startup:{stage}", ". ".join(parts), wait=True)

    def lock_not_set(self) -> None:
        self.send("lock_not_set", "⚠️ Санта: PROFILES_LOCK_AT не задан, карточки не закроются сами, "
                                  "жеребьёвку можно запустить в любой момент.")

    def draw_done(self, participants: int, incomplete: int, force: bool) -> None:
        self.send("draw_done", f"🎲 Санта: жеребьёвка выполнена. Участников: {participants}. "
                               f"Карточек не заполнено: {incomplete}. Force: {'да' if force else 'нет'}.")

    def mailing_problems(self, kind: str, failed: int, blocked: int) -> None:
        if failed > 0 or blocked > 0:
            self.send(f"mailing:{kind}", f"📭 Санта: рассылка «{kind}» дошла не до всех. "
                                         f"Не доставлено (failed): {failed}. Закрыли бота (blocked): {blocked}.")

    def task_failed(self, task: str, error_class: str) -> None:
        self.send(f"task:{task}", f"💥 Санта: фоновая задача {task} упала: {error_class}.")

    def error_burst(self, count: int) -> None:
        self.send("error_burst", f"🔥 Санта: всплеск ошибок 5xx, {count} за {BURST_WINDOW // 60} мин.")


class ErrorBurst:
    """Counts 5xx answers; BURST_COUNT inside BURST_WINDOW make one alert."""

    def __init__(self, alerts: Alerts, clock: Callable[[], float] = time.monotonic):
        self._alerts = alerts
        self._clock = clock
        self._times: Deque[float] = deque()
        self._lock = threading.Lock()

    def record(self) -> None:
        try:
            with self._lock:
                now = self._clock()
                self._times.append(now)
                while self._times and now - self._times[0] > BURST_WINDOW:
                    self._times.popleft()
                if len(self._times) < BURST_COUNT:
                    return
                count = len(self._times)
                self._times.clear()
            self._alerts.error_burst(count)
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

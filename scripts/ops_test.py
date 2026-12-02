"""Живая проверка алертов: аналог OPS_TEST из heylark-infra/ops/ops-notify.sh, для Python.

Шлёт настоящие алерты настоящего Alerts/ErrorBurst в настоящий топик БЕЗ ЗВУКА (все события: сбой старта,
lock, жеребьёвка, рассылка, фоновая задача, всплеск 5xx с шаблонами маршрутов, «восстановлено»), ждёт TTL
секунд и удаляет каждое сообщение через deleteMessage. Токен, chat_id и топик берутся из окружения
(TG_LOG_BOT_TOKEN, TG_LOG_CHAT_ID, TG_LOG_THREAD_SANTA), как в приложении. message_id живёт только в памяти,
токен нигде не печатается. Код выхода 3, если хоть одно сообщение не отправилось или не удалилось.

    TG_LOG_BOT_TOKEN=... TG_LOG_CHAT_ID=... [TG_LOG_THREAD_SANTA=<id темы>] python scripts/ops_test.py [TTL]
"""
from __future__ import annotations

import os
import sys
import time

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.alerts import BURST_QUIET, Alerts, ErrorBurst  # noqa: E402


class _Capture(httpx.HTTPTransport):
    """Настоящий транспорт, который заодно запоминает message_id из ответа sendMessage."""

    def __init__(self) -> None:
        super().__init__()
        self.ids = []

    def close(self) -> None:           # один общий клиент на весь прогон
        pass

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = super().handle_request(request)
        if str(request.url).endswith("/sendMessage"):
            response.read()
            try:
                self.ids.append(int(response.json()["result"]["message_id"]))
            except Exception:  # noqa: BLE001 — нет id значит отправка не удалась, это увидит счётчик ниже
                pass
        return response


def main(ttl: float) -> int:
    token = os.environ.get("TG_LOG_BOT_TOKEN", "").strip()
    chat = os.environ.get("TG_LOG_CHAT_ID", "").strip()
    thread = os.environ.get("TG_LOG_THREAD_SANTA", "").strip()
    if not token or not chat:
        print("OPS_TEST: TG_LOG_BOT_TOKEN / TG_LOG_CHAT_ID are not set", file=sys.stderr)
        return 3
    cap = _Capture()
    clock = {"t": 1000.0}
    alerts = Alerts(token, int(chat), int(thread) if thread else None, client=httpx.Client(transport=cap, timeout=10.0),
                    background=False, silent=True, clock=lambda: clock["t"])
    alerts.startup_failed("ops-test", "OperationalError", ["DATABASE_URL"])
    alerts.lock_not_set()
    alerts.draw_done(5, 1, False)
    alerts.mailing_problems("ops-test", 2, 1)
    alerts.task_failed("ops-test", "RuntimeError")
    burst = ErrorBurst(alerts, lambda: clock["t"])
    burst.record("POST /api/admin/draw", 500)
    burst.record("POST /api/admin/draw", 500)
    burst.record("GET /api/me", 502)
    clock["t"] += BURST_QUIET
    burst.tick()
    expected = 7
    print(f"OPS_TEST: sent {len(cap.ids)}/{expected} silent messages to thread={thread or 'general'}")
    failures = expected - len(cap.ids)
    deleted = 0
    time.sleep(ttl)
    with httpx.Client(timeout=15.0) as client:
        for mid in cap.ids:
            try:
                r = client.post(f"https://api.telegram.org/bot{token}/deleteMessage",
                                json={"chat_id": chat, "message_id": mid})
                ok = r.status_code == 200 and r.json().get("ok") is True
            except Exception as exc:  # noqa: BLE001 — текст исключения httpx содержит URL с токеном
                print(f"OPS_TEST: delete error ({type(exc).__name__})", file=sys.stderr)
                ok = False
            if ok:
                deleted += 1
            else:
                failures += 1
                print("OPS_TEST: DELETE FAILED: a message is still in the topic", file=sys.stderr)
    print(f"OPS_TEST: deleted {deleted}/{len(cap.ids)} after {ttl:g}s, failures={failures}")
    return 3 if failures else 0


if __name__ == "__main__":
    sys.exit(main(float(sys.argv[1]) if len(sys.argv) > 1 else 8.0))

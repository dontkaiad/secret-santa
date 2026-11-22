"""Shared test helpers: a fake auth adapter, a fake Telegram Bot API and a World
that wires the app to a scratch PostgreSQL."""
import json
import os
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

from app import db
from app.alerts import Alerts
from app.auth.base import Participant
from app.config import Settings
from app.main import create_app
from app.notify import BotApiSender, Notifier

DSN = os.environ.get("TEST_DATABASE_URL", "")
SITE = "https://santa.example.test"
NAMES = {1001: "Анна", 1002: "Борис", 1003: "Вера", 1004: "Глеб", 1005: "Дина"}
ADMIN = 1001
OUTSIDER = 9999
T0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
LOCK = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
AFTER_LOCK = LOCK + timedelta(hours=1)


class FakeAdapter:
    def __init__(self, names):
        self.names = names

    def get_tg_id(self, request):
        raw = request.headers.get("x-user-id")
        return int(raw) if raw else None

    def has_access(self, tg_id):
        return tg_id in self.names

    def get_display_name(self, tg_id):
        return self.names.get(tg_id)

    def list_participants(self):
        return [Participant(i, n) for i, n in self.names.items()]


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


class World:
    def __init__(self, notify=False, alerts=None, **overrides):
        self.clock = Clock()
        values = dict(
            database_url=DSN, admin_tg_ids=[ADMIN], site_url=SITE, event_name="Тест",
            budget="1000", profiles_lock_at=LOCK, draw_at=LOCK + timedelta(days=1),
            gift_deadline=LOCK + timedelta(days=10),
        )
        values.update(overrides)
        self.settings = Settings(**values)
        self.bot = FakeBotApi()
        self.notifier = Notifier(
            BotApiSender(TOKEN, client=httpx.Client(transport=httpx.MockTransport(self.bot.handler))),
            lambda: db.connect(DSN), self.settings, pause=0, retry_pause=0, sleep=self.bot.sleep,
            alerts=alerts,
        ) if notify else None
        self.app = create_app(self.settings, FakeAdapter(NAMES), lambda: db.connect(DSN), self.clock,
                              notifier=self.notifier, alerts=alerts or Alerts())
        self.client = TestClient(self.app, base_url=SITE)
        self.db = db.connect(DSN)

    def close(self):
        self.db.close()
        self.client.close()

    def call(self, method, path, user=None, json=None, origin=SITE, headers=None, **kw):
        h = dict(headers or {})
        if user is not None:
            h["x-user-id"] = str(user)
        if origin is not None:
            h["origin"] = origin
        if json is None and method in ("POST", "PUT"):
            json = {}
        return self.client.request(method, path, headers=h, json=json, **kw)

    def get(self, path, user=None, **kw):
        return self.call("GET", path, user, **kw)

    def fill(self, *ids):
        for i in ids or NAMES:
            r = self.call("PUT", "/api/me", i, json={
                "likes": f"секрет-{i}", "addr_fio": f"фио-{i}", "addr_country": "Страна",
                "addr_city": "Город", "addr_zip": "000", "addr_line": f"улица-{i}",
                "addr_phone": "+0"})
            assert r.status_code == 200, r.text

    def draw(self, force=False):
        self.clock.now = AFTER_LOCK
        r = self.call("POST", "/api/admin/draw", ADMIN, json={"force": force})
        assert r.status_code == 200, r.text
        return r

    def pairs(self):
        self.db.rollback()
        return {r["giver_tg_id"]: r["receiver_tg_id"]
                for r in self.db.execute("SELECT giver_tg_id, receiver_tg_id FROM draw")}

    def scalar(self, query):
        self.db.rollback()
        return list(self.db.execute(query).fetchone().values())[0]




TOKEN = "123456:SECRET-TOKEN-xyz"


class FakeBotApi:
    """Stands in for api.telegram.org. Records messages; behaviour is scripted per chat.

    script[chat] is a list of steps consumed in order; always[chat] is a step used
    when the list is empty. Steps: "ok", "forbidden", "chat_not_found", "500",
    "network", ("429", retry_after).
    """

    def __init__(self):
        self.requests = []          # (chat_id, text) for every HTTP call
        self.payloads = []          # the whole JSON body of every call (to check there is no parse_mode)
        self.script = {}
        self.always = {}
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)

    def handler(self, request):
        assert request.url.path == f"/bot{TOKEN}/sendMessage"
        body = json.loads(request.content)
        chat = body["chat_id"]
        self.requests.append((chat, body["text"]))
        self.payloads.append(body)
        queue = self.script.get(chat) or []
        step = queue.pop(0) if queue else self.always.get(chat, "ok")
        if step == "ok":
            return httpx.Response(200, json={"ok": True, "result": {}})
        if step == "forbidden":
            return httpx.Response(403, json={
                "ok": False, "error_code": 403, "description": "Forbidden: bot can't initiate conversation"})
        if step == "chat_not_found":
            return httpx.Response(400, json={
                "ok": False, "error_code": 400, "description": "Bad Request: chat not found"})
        if step == "500":
            return httpx.Response(500, json={"ok": False, "description": "Internal"})
        if step == "network":
            raise httpx.ConnectError(f"connection failed: https://api.telegram.org/bot{TOKEN}/sendMessage")
        kind, retry_after = step
        assert kind == "429"
        return httpx.Response(429, json={
            "ok": False, "error_code": 429, "description": "Too Many Requests",
            "parameters": {"retry_after": retry_after}})

    def messages_to(self, chat_id):
        return [t for c, t in self.requests if c == chat_id]

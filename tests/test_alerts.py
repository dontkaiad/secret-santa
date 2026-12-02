"""Ops alerts: optional, never in the way, never revealing, never spammy."""
import json
import logging
import re
import threading
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import migrate
from app.alerts import (
    BURST_COUNT, BURST_MIN_GAP, BURST_QUIET, BURST_WINDOW, MIN_INTERVAL, TIMEOUT, Alerts, ErrorBurst,
    format_alert, missing_required_env,
)
from app.config import Settings
from app.main import create_app
from tests.support import ADMIN, LOCK, NAMES, SITE, FakeAdapter

OPS_TOKEN = "777888:OPS-TOKEN-abc"
OPS_CHAT = -1001234567890
OPS_THREAD = 42


class FakeOps:
    """Stands in for api.telegram.org for the ops bot."""

    def __init__(self, mode="ok"):
        self.mode = mode
        self.calls = []

    def handler(self, request):
        assert request.url.path == f"/bot{OPS_TOKEN}/sendMessage"
        self.calls.append(json.loads(request.content))
        if self.mode == "network":
            raise httpx.ConnectError(f"boom https://api.telegram.org/bot{OPS_TOKEN}/sendMessage")
        if self.mode == "500":
            return httpx.Response(500, text=f"upstream said {OPS_TOKEN}")
        return httpx.Response(200, json={"ok": True})

    @property
    def texts(self):
        return [c["text"] for c in self.calls]


class Ticker:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(ops, clock=None, **kw):
    kw.setdefault("background", False)
    return Alerts(OPS_TOKEN, OPS_CHAT, OPS_THREAD,
                  client=httpx.Client(transport=httpx.MockTransport(ops.handler)),
                  clock=clock or Ticker(), **kw)


# --- optional ------------------------------------------------------------------

@pytest.mark.parametrize("env", [
    {}, {"TG_LOG_BOT_TOKEN": OPS_TOKEN}, {"TG_LOG_CHAT_ID": "-100"},
    {"TG_LOG_BOT_TOKEN": OPS_TOKEN, "TG_LOG_CHAT_ID": "not-a-number"},
    {"TG_LOG_BOT_TOKEN": OPS_TOKEN, "TG_LOG_CHAT_ID": "-100", "TG_LOG_THREAD_SANTA": "x"},
])
def test_without_a_complete_config_alerts_do_nothing_and_never_fail(env, caplog):
    with caplog.at_level(logging.WARNING, logger="secret_santa.alerts"):
        alerts = Alerts.from_env(env)
    assert not alerts.enabled
    assert alerts.send("anything", "text") is False
    alerts.draw_done(5, 0, False)
    alerts.startup_failed("миграции", "X")
    assert "WARNING" in [r.levelname for r in caplog.records]
    assert "not-a-number" not in caplog.text and OPS_TOKEN not in caplog.text    # values are not echoed


def test_a_disabled_alerts_makes_no_network_call(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(httpx.Client, "post", forbidden)
    alerts = Alerts.from_env({}, warn=False)
    alerts.send("k", "t", wait=True)
    alerts.error_burst(7)


def test_the_app_starts_without_alerts_and_warns_once(caplog):
    with caplog.at_level(logging.WARNING, logger="secret_santa.alerts"):
        create_app(Settings(site_url=SITE, profiles_lock_at=None, allow_dev_auth=True),
                   FakeAdapter(NAMES), lambda: None)
    warnings = [r for r in caplog.records if "alerts are disabled" in r.getMessage()]
    assert len(warnings) == 1


def test_configured_alerts_go_to_the_chat_and_the_santa_topic():
    ops = FakeOps()
    alerts = Alerts.from_env({"TG_LOG_BOT_TOKEN": OPS_TOKEN, "TG_LOG_CHAT_ID": str(OPS_CHAT),
                              "TG_LOG_THREAD_SANTA": str(OPS_THREAD)}, background=False,
                             client=httpx.Client(transport=httpx.MockTransport(ops.handler)))
    assert alerts.enabled
    alerts.draw_done(3, 0, False)
    assert ops.calls[0]["chat_id"] == OPS_CHAT and ops.calls[0]["message_thread_id"] == OPS_THREAD


def test_the_topic_comes_from_the_environment_only():
    """No TG_LOG_THREAD_SANTA: no topic at all, not a built-in default."""
    ops = FakeOps()
    alerts = Alerts.from_env({"TG_LOG_BOT_TOKEN": OPS_TOKEN, "TG_LOG_CHAT_ID": str(OPS_CHAT)}, background=False,
                             client=httpx.Client(transport=httpx.MockTransport(ops.handler)))
    assert alerts.enabled
    alerts.draw_done(3, 0, False)
    assert "message_thread_id" not in ops.calls[0]


def test_no_real_topic_id_is_written_into_the_sources():
    """The id of the maintainer's ops topic belongs to the server's .env, never to the repository.
    It is built from parts here so that this file does not spell it out either."""
    real_topic = str(1600 + 90)
    root = Path(__file__).resolve().parent.parent
    hits = [str(p.relative_to(root))
            for folder in ("app", "scripts", "deploy", "docs", ".github", "frontend/src")
            for p in (root / folder).rglob("*")
            if p.is_file() and p.suffix in {".py", ".sh", ".md", ".yml", ".yaml", ".js", ".jsx", ".css", ".html"}
            and re.search(rf"(?<![\w.]){real_topic}(?![\w.])", p.read_text(encoding="utf-8"))]
    hits += [name for name in ("README.md", ".env.example", "docker-compose.yml", "docker-compose.heylark.yml")
             if (root / name).exists()
             and re.search(rf"(?<![\w.]){real_topic}(?![\w.])", (root / name).read_text(encoding="utf-8"))]
    assert hits == []


def test_the_topic_is_optional():
    ops = FakeOps()
    alerts = Alerts(OPS_TOKEN, OPS_CHAT, None, client=httpx.Client(transport=httpx.MockTransport(ops.handler)),
                    background=False)
    alerts.draw_done(3, 0, False)
    assert "message_thread_id" not in ops.calls[0]


# --- never in the way ----------------------------------------------------------

def test_the_timeout_is_five_seconds():
    assert TIMEOUT == 5.0
    assert Alerts(OPS_TOKEN, OPS_CHAT)._client.timeout == httpx.Timeout(5.0)


@pytest.mark.parametrize("mode", ["network", "500"])
def test_a_failing_send_is_swallowed(mode):
    ops = FakeOps(mode)
    alerts = make(ops)
    assert alerts.send("k", "text") is True            # accepted; the failure stays inside
    alerts.draw_done(3, 0, True)
    assert ops.calls


def test_sending_runs_in_the_background_and_does_not_wait_for_telegram():
    release = threading.Event()
    started = threading.Event()

    def slow(request):
        started.set()
        release.wait(5)
        return httpx.Response(200, json={"ok": True})

    alerts = Alerts(OPS_TOKEN, OPS_CHAT, client=httpx.Client(transport=httpx.MockTransport(slow)))
    t0 = time.monotonic()
    assert alerts.send("k", "text") is True
    assert time.monotonic() - t0 < 1.0
    assert started.wait(2)
    release.set()


def test_a_dead_ops_chat_does_not_break_the_draw_request(make_world):
    ops = FakeOps("network")
    w = make_world(alerts=make(ops))
    w.fill()
    r = w.draw()
    assert r.status_code == 200 and r.json()["participants"] == len(NAMES)
    assert ops.calls                                            # it tried


def test_the_token_is_never_logged(caplog):
    caplog.set_level(logging.DEBUG)                             # every logger, every level
    for mode in ("network", "500", "ok"):
        ops = FakeOps(mode)
        alerts = make(ops)
        alerts.draw_done(3, 1, True)
    assert OPS_TOKEN not in caplog.text
    assert "SECRET" not in caplog.text and str(OPS_CHAT) not in caplog.text
    assert "ConnectError" in caplog.text                        # the class is what we keep


def test_the_token_is_not_in_the_object_either():
    assert OPS_TOKEN not in repr(make(FakeOps()))


# --- never spammy --------------------------------------------------------------

def test_the_same_kind_goes_out_once_per_fifteen_minutes():
    ops, clock = FakeOps(), Ticker()
    alerts = make(ops, clock)
    assert MIN_INTERVAL == 15 * 60
    assert alerts.send("a", "1") is True
    clock.t += MIN_INTERVAL - 1
    assert alerts.send("a", "2") is False
    clock.t += 2
    assert alerts.send("a", "3") is True
    assert ops.texts == ["1", "3"]


def test_different_kinds_do_not_block_each_other():
    ops = FakeOps()
    alerts = make(ops)
    alerts.send("a", "1")
    alerts.send("b", "2")
    alerts.send("a", "3")
    assert ops.texts == ["1", "2"]


def test_a_failed_attempt_still_counts_so_a_dead_telegram_is_not_hammered():
    ops = FakeOps("network")
    alerts = make(ops)
    alerts.send("a", "1")
    alerts.send("a", "2")
    assert len(ops.calls) == 1


# --- the events -----------------------------------------------------------------

def test_draw_alert_has_only_numbers_no_names_ids_or_pairs(make_world):
    ops = FakeOps()
    w = make_world(alerts=make(ops))
    w.fill(1001, 1002, 1003, 1004)                              # the fifth card stays empty
    w.draw(force=True)
    pairs = w.pairs()
    assert len(ops.calls) == 1
    text = ops.texts[0]
    assert "участников: 5" in text and "не заполнено: 1" in text and "force: да" in text
    assert text.startswith("🎲 <b>🎅 santa</b> · draw\nжеребьёвка выполнена")
    for name in NAMES.values():
        assert name not in text
    for giver, receiver in pairs.items():
        assert str(giver) not in text and str(receiver) not in text
        assert f"{giver}:{receiver}" not in text
    for secret in ("секрет", "фио", "улица", OPS_TOKEN):
        assert secret not in text


def test_draw_alert_says_no_force_when_not_forced(make_world):
    ops = FakeOps()
    w = make_world(alerts=make(ops))
    w.fill()
    w.draw()
    assert "force: нет" in ops.texts[0] and "не заполнено: 0" in ops.texts[0]


def test_a_refused_draw_sends_nothing(make_world):
    ops = FakeOps()
    w = make_world(alerts=make(ops))
    w.fill(1001)
    w.clock.now = w.clock.now.replace(year=2030)
    r = w.call("POST", "/api/admin/draw", ADMIN, json={"force": False})
    assert r.status_code != 200 and ops.calls == []


def test_lock_not_set_in_production_is_reported_but_not_in_dev():
    ops = FakeOps()
    create_app(Settings(site_url=SITE, profiles_lock_at=None), FakeAdapter(NAMES), lambda: None,
               alerts=make(ops))
    assert len(ops.calls) == 1 and "PROFILES_LOCK_AT" in ops.texts[0]
    dev = FakeOps()
    create_app(Settings(site_url=SITE, profiles_lock_at=None, allow_dev_auth=True), FakeAdapter(NAMES),
               lambda: None, alerts=make(dev))
    assert dev.calls == []


def test_no_alert_when_the_lock_is_set():
    ops = FakeOps()
    create_app(Settings(site_url=SITE, profiles_lock_at=LOCK), FakeAdapter(NAMES), lambda: None,
               alerts=make(ops))
    assert ops.calls == []


def test_startup_with_a_broken_adapter_alerts_then_fails_as_before(monkeypatch):
    for k in ("DATABASE_URL", "SESSION_SECRET", "AUTH_DATABASE_URL", "AUTH_APP_NAME", "AUTH_ADAPTER"):
        monkeypatch.delenv(k, raising=False)
    ops = FakeOps()
    with pytest.raises(RuntimeError):
        create_app(Settings(site_url=SITE, profiles_lock_at=LOCK, auth_adapter="heylark"),
                   alerts=make(ops))
    text = ops.texts[0]
    assert "RuntimeError" in text
    for name in ("DATABASE_URL", "SESSION_SECRET", "AUTH_DATABASE_URL", "AUTH_APP_NAME"):
        assert name in text
    assert "required" not in text                               # the exception's own text is not used


def test_startup_with_a_malformed_value_alerts_with_the_class_only(monkeypatch):
    monkeypatch.setenv("PROFILES_LOCK_AT", "garbage-value-123")
    ops = FakeOps()
    with pytest.raises(SystemExit):                  # a plain refusal, not a traceback
        create_app(alerts=make(ops))
    assert "ConfigError" in ops.texts[0] and "garbage-value-123" not in ops.texts[0]


def test_missing_required_env_lists_names_never_values():
    env = {"DATABASE_URL": "postgresql://u:pw@h/db", "SESSION_SECRET": "s3cret"}
    assert missing_required_env(env) == ["AUTH_DATABASE_URL", "AUTH_APP_NAME"]
    assert missing_required_env({"AUTH_ADAPTER": "dev", "DATABASE_URL": "x"}) == []
    assert missing_required_env({"AUTH_ADAPTER": "dev"}) == ["DATABASE_URL"]


def test_migration_failures_alert_and_keep_their_exit_codes(tmp_path):
    ops = FakeOps()
    assert migrate.run("", alerts=make(ops)) == 2
    assert "DATABASE_URL" in ops.texts[0]
    ops2 = FakeOps()
    code = migrate.run("postgresql://nobody:pw@127.0.0.1:1/none", attempts=1, sleep=lambda s: None,
                       alerts=make(ops2))
    assert code == 3 and "OperationalError" in ops2.texts[0]
    assert "nobody" not in ops2.texts[0] and "pw@" not in ops2.texts[0]


def test_a_failed_migration_alerts_with_the_class_only(make_world, tmp_path):
    from tests.support import DSN
    (tmp_path / "001_bad.sql").write_text("THIS IS NOT SQL secret-detail;")
    ops = FakeOps()
    assert migrate.run(DSN, tmp_path, alerts=make(ops)) == 1
    assert "миграции" in ops.texts[0] and "secret-detail" not in ops.texts[0]


def test_mailing_alert_counts_failed_and_blocked_only(make_world):
    ops = FakeOps()
    w = make_world(notify=True, alerts=make(ops))
    w.bot.always[1002] = "forbidden"
    w.bot.always[1003] = "forbidden"
    w.bot.always[1004] = "500"
    w.fill()
    w.draw()
    mailing = [t for t in ops.texts if "рассылка" in t]
    assert len(mailing) == 1
    assert "(failed): 1" in mailing[0] and "(blocked): 2" in mailing[0]
    assert mailing[0].startswith("🟠 <b>🎅 santa</b> · warning\n")
    for name in NAMES.values():
        assert name not in mailing[0]
    for tg_id in NAMES:
        assert str(tg_id) not in mailing[0]


def test_a_clean_mailing_sends_no_alert(make_world):
    ops = FakeOps()
    w = make_world(notify=True, alerts=make(ops))
    w.fill()
    w.draw()
    assert not [t for t in ops.texts if "рассылка" in t]


def test_a_failing_reminder_task_alerts_with_names_of_classes_only(make_world):
    class Boom(Exception):
        pass

    ops = FakeOps()
    w = make_world(alerts=make(ops), notify=True)

    class BadAdapter(FakeAdapter):
        def list_participants(self):
            raise Boom("secret-detail 1001 Анна")

    w.app.state.adapter = BadAdapter(NAMES)
    import asyncio

    async def run_once():
        app = create_app(w.settings, BadAdapter(NAMES), lambda: None, w.clock, notifier=w.notifier,
                         reminder_interval=0.01, alerts=make(ops))
        async with app.router.lifespan_context(app):
            await asyncio.sleep(0.2)

    # reminder_tick only calls the adapter inside its time window
    w.clock.now = w.settings.profiles_lock_at.replace(hour=11)
    asyncio.run(run_once())
    text = [t for t in ops.texts if "reminder_tick" in t][0]
    assert "Boom" in text
    assert "secret-detail" not in text and "Анна" not in text and "1001" not in text


# --- the 5xx burst ----------------------------------------------------------------

def test_three_server_errors_in_five_minutes_make_exactly_one_alert():
    assert BURST_COUNT == 3
    ops, clock = FakeOps(), Ticker()
    burst = ErrorBurst(make(ops, clock), clock)
    for _ in range(BURST_COUNT - 1):
        burst.record("GET /api/me", 500)
    assert ops.calls == []
    burst.record("GET /api/me", 500)
    assert len(ops.calls) == 1 and "5xx" in ops.texts[0] and "3 за 5 мин" in ops.texts[0]
    for _ in range(20):
        burst.record("GET /api/me", 500)
    assert len(ops.calls) == 1                                  # the same picture again: silent


def test_slow_errors_do_not_add_up():
    ops, clock = FakeOps(), Ticker()
    burst = ErrorBurst(make(ops, clock), clock)
    for _ in range(10):
        burst.record()
        clock.t += BURST_WINDOW / 2 + 1                         # never 3 inside one window
    assert ops.calls == []


def test_real_500s_through_the_app_raise_one_alert_without_leaking_the_error():
    class Broken(FakeAdapter):
        def get_tg_id(self, request):
            raise RuntimeError("secret-detail 1001 Анна")

    ops = FakeOps()
    app = create_app(Settings(site_url=SITE, profiles_lock_at=None, allow_dev_auth=True), Broken(NAMES),
                     lambda: None, alerts=make(ops))
    client = TestClient(app, base_url=SITE, raise_server_exceptions=False)
    for _ in range(BURST_COUNT + 3):
        assert client.get("/api/me").status_code == 500
    assert len(ops.calls) == 1
    assert "secret-detail" not in ops.texts[0] and "Анна" not in ops.texts[0] and "1001" not in ops.texts[0]
    assert "GET /api/me 500 ×3" in ops.texts[0]               # the route template and the status are named


# --- the ops-group template --------------------------------------------------------

def test_format_alert_is_the_ops_template():
    assert format_alert("🔴", "error", "title", "body") == "🔴 <b>🎅 santa</b> · error\ntitle\n<i>body</i>"
    assert format_alert("🟢", "recovered") == "🟢 <b>🎅 santa</b> · recovered"
    assert "a &lt;b&gt; &amp; c" in format_alert("🟠", "warning", "a <b> & c")


def test_every_event_uses_the_template_with_html_mode_and_the_santa_topic():
    ops = FakeOps()
    a = make(ops)
    a.startup_failed("миграции", "OperationalError", ["DATABASE_URL"])
    a.lock_not_set()
    a.draw_done(5, 1, True)
    a.mailing_problems("draw", 2, 1)
    a.task_failed("reminder_tick", "RuntimeError")
    a.error_burst(3, [("GET /api/me", 500, 3)])
    a.burst_recovered(7)
    assert len(ops.calls) == 7
    for call in ops.calls:
        assert call["parse_mode"] == "HTML" and call["message_thread_id"] == OPS_THREAD
        assert call["text"].startswith(("🔴 <b>🎅 santa</b> · error\n", "🟠 <b>🎅 santa</b> · warning\n",
                                        "🎲 <b>🎅 santa</b> · draw\n", "🟢 <b>🎅 santa</b> · recovered\n"))
    words = [t.split("\n")[0].split(" · ")[1] for t in ops.texts]
    assert words == ["error", "warning", "draw", "warning", "error", "error", "recovered"]


def test_a_silent_alerts_sends_without_a_sound():
    ops = FakeOps()
    make(ops, silent=True).lock_not_set()
    make(ops).lock_not_set()
    assert ops.calls[0]["disable_notification"] is True and "disable_notification" not in ops.calls[1]


# --- the 5xx burst: top pairs, repeat only on change, recovered ---------------------

def burst_with(ops, clock):
    return ErrorBurst(make(ops, clock), clock)


def test_the_burst_names_the_top_three_route_status_pairs_and_nothing_else():
    ops, clock = FakeOps(), Ticker()
    burst = burst_with(ops, clock)
    burst.record("POST /api/admin/draw", 500)
    burst.record("POST /api/admin/draw", 500)
    burst.record("GET /api/me", 502)
    assert len(ops.calls) == 1
    body = ops.texts[0].split("\n")[-1]
    assert body == "<i>POST /api/admin/draw 500 ×2 · GET /api/me 502 ×1</i>"
    assert ops.texts[0].startswith("🔴 <b>🎅 santa</b> · error\nвсплеск ошибок 5xx: 3 за 5 мин")


def test_only_three_pairs_are_named():
    ops, clock = FakeOps(), Ticker()
    burst = burst_with(ops, clock)
    for _ in range(3):
        burst.record("GET /a", 500)
    assert len(ops.calls) == 1
    clock.t += 5
    for route in ("GET /b", "GET /c", "GET /d"):                # three more pairs, inside the minimum gap: silent
        burst.record(route, 500)
    assert len(ops.calls) == 1
    clock.t += BURST_MIN_GAP
    burst.record("GET /a", 500)                                 # four different pairs are in the window now
    assert len(ops.calls) == 2
    assert ops.texts[1].count("×") == 3 and "GET /d" not in ops.texts[1]


def test_the_same_picture_is_not_repeated_but_a_changed_one_is():
    ops, clock = FakeOps(), Ticker()
    burst = burst_with(ops, clock)
    for _ in range(3):
        burst.record("GET /api/me", 500)
    assert len(ops.calls) == 1
    clock.t += 5
    burst.record("GET /api/me", 500)                            # more of the same: silent
    assert len(ops.calls) == 1
    burst.record("POST /api/admin/draw", 503)                   # a new pair, but inside the minimum gap
    assert len(ops.calls) == 1
    clock.t += BURST_MIN_GAP
    burst.record("POST /api/admin/draw", 503)                   # the picture changed: ONE more alert
    assert len(ops.calls) == 2 and "POST /api/admin/draw 503" in ops.texts[1]
    burst.record("POST /api/admin/draw", 503)
    assert len(ops.calls) == 2
    clock.t += BURST_MIN_GAP * 3                                # long after the last alert, the SAME picture
    burst.record("GET /api/me", 500)
    burst.record("POST /api/admin/draw", 503)
    assert len(ops.calls) == 2                                  # still silent: only a change is repeated


def test_recovered_after_ten_quiet_minutes_and_only_once():
    ops, clock = FakeOps(), Ticker()
    burst = burst_with(ops, clock)
    for _ in range(3):
        burst.record("GET /api/me", 500)
    clock.t += BURST_QUIET - 1
    burst.tick()
    assert len(ops.calls) == 1                                  # not yet
    clock.t += 1
    burst.tick()
    assert len(ops.calls) == 2
    assert ops.texts[1].startswith("🟢 <b>🎅 santa</b> · recovered\nошибки 5xx прекратились (тихо 10 мин)")
    assert "за время сбоя: 3" in ops.texts[1]
    clock.t += BURST_QUIET
    burst.tick()
    assert len(ops.calls) == 2                                  # once


def test_an_error_inside_the_quiet_time_postpones_the_recovery():
    ops, clock = FakeOps(), Ticker()
    burst = burst_with(ops, clock)
    for _ in range(3):
        burst.record("GET /api/me", 500)
    clock.t += BURST_QUIET - 10
    burst.record("GET /api/me", 500)
    clock.t += 20
    burst.tick()
    assert len(ops.calls) == 1
    clock.t += BURST_QUIET
    burst.tick()
    assert len(ops.calls) == 2 and "за время сбоя: 4" in ops.texts[1]


def test_a_new_burst_after_the_recovery_alerts_again():
    ops, clock = FakeOps(), Ticker()
    burst = burst_with(ops, clock)
    for _ in range(3):
        burst.record("GET /api/me", 500)
    clock.t += BURST_QUIET
    burst.tick()
    clock.t += 3600
    for _ in range(3):
        burst.record("GET /api/me", 500)
    assert len(ops.calls) == 3 and "всплеск" in ops.texts[2]


def test_the_alert_carries_route_templates_never_the_real_path_or_the_error_text():
    class Broken(FakeAdapter):
        def get_tg_id(self, request):
            raise RuntimeError("secret-detail 1001 Анна")

    ops = FakeOps()
    app = create_app(Settings(site_url=SITE, profiles_lock_at=None, allow_dev_auth=True), Broken(NAMES),
                     lambda: None, alerts=make(ops))

    @app.get("/api/boom/{item}")
    def boom(item: str):
        raise RuntimeError("secret-detail " + item)

    client = TestClient(app, base_url=SITE, raise_server_exceptions=False)
    for _ in range(3):
        assert client.get("/api/boom/7654321-token-xyz").status_code == 500
    assert len(ops.calls) == 1
    text = ops.texts[0]
    assert "GET /api/boom/{item} 500 ×3" in text
    assert "7654321" not in text and "token-xyz" not in text and "secret-detail" not in text


def test_a_missing_route_is_named_as_unmatched():
    ops, clock = FakeOps(), Ticker()
    burst = burst_with(ops, clock)
    for _ in range(3):
        burst.record()
    assert "(unmatched) 500 ×3" in ops.texts[0]


def test_the_app_with_enabled_alerts_starts_and_stops_its_burst_loop_cleanly(monkeypatch):
    from app import main as app_main
    monkeypatch.setattr(app_main, "admin_tick", lambda *a, **k: [])   # this app has no database; that loop has its own tests
    ops = FakeOps()
    app = create_app(Settings(site_url=SITE, profiles_lock_at=None, allow_dev_auth=True), FakeAdapter(NAMES),
                     lambda: None, alerts=make(ops))
    with TestClient(app, base_url=SITE) as client:
        assert client.get("/api/me").status_code in (200, 401, 403)
    assert ops.calls == []

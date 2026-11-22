import logging
from datetime import timedelta

import httpx
import pytest

from app import db
from app.config import Settings
from app.notify import (
    DRAW_DONE, FILL_REMINDER, GIFT_SENT, MAX_ATTEMPTS, BotApiSender, SendResult,
    draw_done_text, fill_reminder_text, gift_sent_text,
)
from app.reminders import reminder_tick
from tests.support import (
    ADMIN, AFTER_LOCK, DSN, LOCK, NAMES, SITE, TOKEN, FakeAdapter, FakeBotApi,
)

IDS = list(NAMES)
SECRET_PART = "SECRET-TOKEN-xyz"


class Crash(BaseException):
    """Simulates the process being killed in the middle of a send."""


def sender_for(bot):
    return BotApiSender(TOKEN, client=httpx.Client(transport=httpx.MockTransport(bot.handler)))


def rows(world):
    world.db.rollback()
    return {(r["kind"], r["tg_id"]): r for r in world.db.execute("SELECT * FROM notify_log")}


def status_of(world, kind, tg_id):
    return rows(world)[(kind, tg_id)]["status"]


# --- the Bot API client ---------------------------------------------------------

def test_sender_maps_responses():
    bot = FakeBotApi()
    s = sender_for(bot)
    bot.script[1] = ["ok", "forbidden", "chat_not_found", "500", "network", ("429", 7)]
    out = [s.send(1, "hi") for _ in range(6)]
    assert out[0].ok
    assert (out[1].ok, out[1].permanent, out[1].code) == (False, True, "forbidden")
    assert (out[2].permanent, out[2].code) == (True, "chat_not_found")
    assert (out[3].permanent, out[3].code) == (False, "server_error")
    assert (out[4].permanent, out[4].code) == (False, "network_error")
    assert (out[5].permanent, out[5].code, out[5].retry_after) == (False, "rate_limited", 7.0)


def test_results_and_sender_repr_never_contain_the_token():
    bot = FakeBotApi()
    s = sender_for(bot)
    bot.script[1] = ["network", "forbidden", "500"]
    for _ in range(3):
        assert SECRET_PART not in repr(s.send(1, "hi"))
    assert SECRET_PART not in repr(s) and SECRET_PART not in str(s)


# --- the time in the lock reminder: the zone the site shows ---------------------------------

def reminder_text(zone=None):
    kwargs = {"display_timezone": zone} if zone else {}
    return fill_reminder_text(Settings(site_url=SITE, **kwargs), LOCK)


def test_the_lock_reminder_gives_moscow_time_and_msk_by_default():
    text = reminder_text()
    assert "Карточки закроются 01.12.2026 15:00 МСК." in text
    assert "UTC" not in text and "12:00" not in text


def test_the_lock_reminder_follows_display_timezone():
    assert "Карточки закроются 01.12.2026 12:00 UTC." in reminder_text("UTC")
    assert "Карточки закроются 01.12.2026 21:00 JST." in reminder_text("Asia/Tokyo")
    assert "Карточки закроются 01.12.2026 07:00 EST." in reminder_text("America/New_York")
    assert "МСК" not in reminder_text("UTC")


def test_a_zone_without_letters_is_named_like_the_site_names_it():
    assert "01.12.2026 16:00 GMT+4." in reminder_text("Asia/Dubai")
    assert "01.12.2026 17:45 GMT+5:45." in reminder_text("Asia/Kathmandu")


def test_the_date_follows_the_zone_too():
    from datetime import datetime, timezone
    from app.timefmt import format_moment
    late = datetime(2026, 12, 1, 22, 30, tzinfo=timezone.utc)
    assert format_moment(late, "Europe/Moscow") == "02.12.2026 01:30 МСК"
    assert format_moment(late, "UTC") == "01.12.2026 22:30 UTC"


def test_the_reminder_that_is_actually_sent_carries_the_moscow_time(make_world):
    w = make_world(notify=True)
    tick(w, LOCK - timedelta(hours=47))
    assert w.bot.requests and all("01.12.2026 15:00 МСК" in t and "UTC" not in t for _, t in w.bot.requests)


# --- delivery, claims and duplicates --------------------------------------------

def test_batch_delivers_once_and_a_second_run_sends_nothing(make_world):
    w = make_world(notify=True)
    w.notifier.notify_draw_done(IDS)
    assert sorted(c for c, _ in w.bot.requests) == IDS
    w.notifier.notify_draw_done(IDS)
    assert len(w.bot.requests) == 5
    assert all(r["status"] == "sent" and r["attempts"] == 1 for r in rows(w).values())


def test_restart_in_the_middle_of_a_mailing_never_repeats(make_world):
    w = make_world(notify=True)

    class DiesAfterTwo:
        def __init__(self):
            self.sent = []

        def send(self, chat_id, text):
            if len(self.sent) == 2:
                raise Crash()
            self.sent.append(chat_id)
            return SendResult(True)

    dying = DiesAfterTwo()
    w.notifier.sender = dying
    with pytest.raises(Crash):
        w.notifier.notify_draw_done(IDS)
    first_two = list(dying.sent)
    assert len(first_two) == 2
    assert status_of(w, DRAW_DONE, IDS[2]) == "sending"       # claimed, outcome unknown

    w.notifier.sender = sender_for(w.bot)                       # "the container restarted"
    w.notifier.notify_draw_done(IDS)
    got = [c for c, _ in w.bot.requests]
    assert sorted(got) == sorted(IDS[3:])                       # only the not-yet-claimed ones
    assert not set(got) & set(first_two) and IDS[2] not in got  # nobody got a repeat
    assert status_of(w, DRAW_DONE, IDS[2]) == "sending"        # reported, not resent


def test_two_workers_cannot_claim_the_same_recipient(make_world):
    w = make_world(notify=True)
    c1, c2 = db.connect(DSN), db.connect(DSN)
    try:
        assert w.notifier._claim(c1, DRAW_DONE, 1002, ["failed"], 3) is True
        assert w.notifier._claim(c2, DRAW_DONE, 1002, ["failed"], 3) is False
    finally:
        c1.close(); c2.close()


def test_forbidden_is_not_retried(make_world):
    w = make_world(notify=True)
    w.bot.always[1003] = "forbidden"
    w.notifier.notify_draw_done([1003])
    assert w.bot.messages_to(1003).__len__() == 1
    row = rows(w)[(DRAW_DONE, 1003)]
    assert (row["status"], row["attempts"], row["error"]) == ("blocked", 1, "forbidden")
    w.notifier.notify_draw_done([1003])
    assert len(w.bot.messages_to(1003)) == 1


def test_chat_not_found_is_not_retried(make_world):
    w = make_world(notify=True)
    w.bot.always[1003] = "chat_not_found"
    w.notifier.notify_draw_done([1003])
    assert len(w.bot.messages_to(1003)) == 1
    assert rows(w)[(DRAW_DONE, 1003)]["error"] == "chat_not_found"


def test_network_failure_is_retried_three_times_then_given_up(make_world):
    w = make_world(notify=True)
    w.bot.always[1003] = "network"
    w.notifier.notify_draw_done([1003])
    assert len(w.bot.messages_to(1003)) == MAX_ATTEMPTS == 3
    assert w.notifier.retry_pause in w.bot.sleeps or w.notifier.retry_pause == 0
    row = rows(w)[(DRAW_DONE, 1003)]
    assert (row["status"], row["attempts"], row["error"]) == ("failed", 3, "network_error")
    w.notifier.notify_draw_done([1003])                          # automatic runs stop at the limit
    assert len(w.bot.messages_to(1003)) == 3


def test_transient_failure_then_success(make_world):
    w = make_world(notify=True)
    w.bot.script[1003] = ["500", "network"]
    w.notifier.notify_draw_done([1003])
    assert len(w.bot.messages_to(1003)) == 3
    row = rows(w)[(DRAW_DONE, 1003)]
    assert (row["status"], row["attempts"], row["error"]) == ("sent", 3, "")


def test_retry_round_waits_between_attempts(make_world):
    w = make_world(notify=True)
    w.notifier.retry_pause = 42
    w.bot.script[1003] = ["500"]
    w.notifier.notify_draw_done([1003])
    assert 42 in w.bot.sleeps


def test_rate_limit_waits_retry_after_and_delivers_once(make_world):
    w = make_world(notify=True)
    w.bot.script[1003] = [("429", 3), ("429", 2)]
    w.notifier.notify_draw_done([1003])
    assert [s for s in w.bot.sleeps if s in (3.0, 2.0)] == [3.0, 2.0]
    assert len(w.bot.messages_to(1003)) == 3
    row = rows(w)[(DRAW_DONE, 1003)]
    assert (row["status"], row["attempts"]) == ("sent", 1)       # waiting is not a failed attempt


def test_endless_rate_limit_is_bounded(make_world):
    w = make_world(notify=True)
    w.bot.always[1003] = ("429", 1)
    w.notifier.notify_draw_done([1003])
    assert len(w.bot.requests) <= 5 * MAX_ATTEMPTS
    assert status_of(w, DRAW_DONE, 1003) == "failed"


def test_huge_retry_after_is_capped(make_world):
    w = make_world(notify=True)
    w.bot.script[1003] = [("429", 100000)]
    w.notifier.notify_draw_done([1003])
    assert max(w.bot.sleeps) <= 60


def test_pause_between_messages(make_world):
    w = make_world(notify=True)
    w.notifier.pause = 0.25
    w.notifier.notify_draw_done(IDS)
    assert w.bot.sleeps.count(0.25) == 5


def test_a_buggy_sender_does_not_escape_or_leak(make_world, caplog):
    w = make_world(notify=True)

    class Buggy:
        def send(self, chat_id, text):
            raise RuntimeError(f"boom https://api.telegram.org/bot{TOKEN}/sendMessage")

    w.notifier.sender = Buggy()
    with caplog.at_level(logging.DEBUG):
        w.notifier.notify_draw_done([1002])
    assert status_of(w, DRAW_DONE, 1002) == "failed"
    assert SECRET_PART not in caplog.text
    assert SECRET_PART not in repr(rows(w)[(DRAW_DONE, 1002)])


# --- the token never leaks ----------------------------------------------------------

def test_token_is_nowhere_after_network_errors_and_403s(make_world, caplog):
    w = make_world(notify=True)
    w.fill()
    w.bot.always[1002] = "network"
    w.bot.always[1003] = "forbidden"
    w.bot.always[1004] = "500"
    w.bot.always[1005] = ("429", 1)
    with caplog.at_level(logging.DEBUG):                       # every logger, every level
        w.draw()
        w.notifier.notify_draw_done(IDS, manual=True)
        status = w.get("/api/admin/status", ADMIN)
        resend = w.call("POST", "/api/admin/notify/resend", ADMIN, json={"kind": "draw_done"})
    everything = [caplog.text, status.text, resend.text, repr(rows(w)), repr(w.settings), repr(w.notifier.sender)]
    everything += [str(v) for v in w.db.execute("SELECT * FROM notify_log").fetchall()]
    for blob in everything:
        assert SECRET_PART not in blob
        assert TOKEN not in blob
        assert "/bot" not in blob


# --- texts ----------------------------------------------------------------------------

def test_texts_have_no_names_and_no_hints_about_pairs(world):
    texts = [draw_done_text(world.settings), gift_sent_text(world.settings),
             fill_reminder_text(world.settings, LOCK)]
    for text in texts:
        assert SITE in text
        for name in NAMES.values():
            assert name not in text
    assert "01.12.2026 15:00 МСК" in texts[2]                   # LOCK is 12:00 UTC: 15:00 in Moscow
    assert "жеребьёвка прошла" in texts[0].lower()
    assert "санта отправил" in texts[1]


def test_text_without_site_url_has_no_dangling_link(make_world):
    w = make_world(site_url="")
    assert draw_done_text(w.settings).endswith("сайт.")


# --- the draw is not undone by a failed mailing ---------------------------------------

def test_draw_sends_to_everyone_after_commit(make_world):
    w = make_world(notify=True)
    w.fill()
    r = w.draw()
    assert r.json() == {"ok": True, "participants": 5, "forced": False}
    assert sorted(c for c, _ in w.bot.requests) == IDS
    assert all(t == draw_done_text(w.settings) for _, t in w.bot.requests)


def test_draw_survives_a_completely_failing_mailing(make_world):
    w = make_world(notify=True)
    w.fill()
    for i in IDS:
        w.bot.always[i] = "network"
    r = w.draw()
    assert r.status_code == 200
    assert len(w.pairs()) == 5 and w.scalar("SELECT draw_done FROM settings") is True
    status = w.get("/api/admin/status", ADMIN).json()
    assert status["undelivered_count"] == 5 and len(status["undelivered"]) == 5
    assert status["draw_done"] is True


def test_draw_survives_a_sender_that_blows_up(make_world):
    w = make_world(notify=True)
    w.fill()

    class Explodes:
        def send(self, *a):
            raise RuntimeError("boom")

    w.notifier.sender = Explodes()
    assert w.draw().status_code == 200
    assert len(w.pairs()) == 5


def test_no_notifier_configured_still_draws(world):
    world.fill()
    assert world.draw().status_code == 200
    assert world.get("/api/admin/status", ADMIN).json()["notifications_enabled"] is False


def test_resend_is_idempotent_and_retries_the_failed(make_world):
    w = make_world(notify=True)
    w.fill()
    w.bot.always[1003] = "forbidden"            # has not pressed /start
    w.bot.always[1004] = "network"
    w.draw()
    before = len(w.bot.requests)
    assert status_of(w, DRAW_DONE, 1003) == "blocked" and status_of(w, DRAW_DONE, 1004) == "failed"

    w.bot.always.clear()                         # 1003 pressed /start, network is back
    assert w.call("POST", "/api/admin/notify/resend", ADMIN, json={"kind": "draw_done"}).status_code == 200
    resent = [c for c, _ in w.bot.requests[before:]]
    assert sorted(resent) == [1003, 1004]        # nobody who already got it
    assert w.get("/api/admin/status", ADMIN).json()["undelivered_count"] == 0

    again = len(w.bot.requests)
    w.call("POST", "/api/admin/notify/resend", ADMIN, json={"kind": "draw_done"})
    assert len(w.bot.requests) == again          # idempotent


def test_resend_skips_unconfirmed_unless_asked(make_world):
    w = make_world(notify=True)
    w.fill()
    w.draw()
    w.db.execute("UPDATE notify_log SET status = 'sending' WHERE tg_id = 1002")
    w.db.commit()
    before = len(w.bot.requests)
    w.call("POST", "/api/admin/notify/resend", ADMIN, json={"kind": "draw_done"})
    assert len(w.bot.requests) == before
    assert w.get("/api/admin/status", ADMIN).json()["notifications_unconfirmed"] == 1
    w.call("POST", "/api/admin/notify/resend", ADMIN,
           json={"kind": "draw_done", "include_unconfirmed": True})
    assert [c for c, _ in w.bot.requests[before:]] == [1002]


def test_resend_needs_a_draw_and_a_notifier(make_world):
    w = make_world(notify=True)
    r = w.call("POST", "/api/admin/notify/resend", ADMIN, json={"kind": "draw_done"})
    assert r.status_code == 409 and r.json() == {"error": "not_drawn"}
    plain = make_world()
    r = plain.call("POST", "/api/admin/notify/resend", ADMIN, json={"kind": "draw_done"})
    assert r.status_code == 409 and r.json() == {"error": "notifications_disabled"}
    assert w.call("POST", "/api/admin/notify/resend", ADMIN, json={"kind": "bogus"}).status_code == 422


def test_reset_clears_draw_mailings_but_keeps_reminders(make_world):
    w = make_world(notify=True)
    w.fill(1001)
    w.clock.now = LOCK - timedelta(hours=1)
    reminder_tick(w.settings, FakeAdapter(NAMES), lambda: db.connect(DSN), w.notifier, w.clock.now)
    w.fill()
    w.draw()
    w.call("POST", "/api/giftee/sent", 1002)
    kinds = {k for k, _ in rows(w)}
    assert kinds == {FILL_REMINDER, DRAW_DONE, GIFT_SENT}
    w.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True})
    assert {k for k, _ in rows(w)} == {FILL_REMINDER}
    sent_before = len(w.bot.requests)
    w.draw()
    assert len(w.bot.requests) == sent_before + 5              # a fresh draw is announced again


# --- "your santa sent it" --------------------------------------------------------------

def test_gift_sent_goes_to_the_receiver_once_without_the_givers_name(make_world):
    w = make_world(notify=True)
    w.fill()
    w.draw()
    pairs = w.pairs()
    w.bot.requests.clear()
    assert w.call("POST", "/api/giftee/sent", 1002).status_code == 200
    receiver = pairs[1002]
    assert [c for c, _ in w.bot.requests] == [receiver]
    text = w.bot.requests[0][1]
    assert text == gift_sent_text(w.settings) and NAMES[1002] not in text
    w.call("POST", "/api/giftee/sent", 1002)                    # pressing twice
    assert len(w.bot.requests) == 1


def test_gift_sent_failure_does_not_fail_the_request(make_world):
    w = make_world(notify=True)
    w.fill()
    w.draw()
    w.bot.always[w.pairs()[1002]] = "forbidden"
    r = w.call("POST", "/api/giftee/sent", 1002)
    assert r.status_code == 200 and r.json()["gift_status"] == "sent"
    status = w.get("/api/admin/status", ADMIN).json()
    assert status["undelivered_gift_sent"] == 1
    assert status["undelivered"] == []                          # never named: it would hint at a pair


# --- reminders ---------------------------------------------------------------------------

def tick(w, now):
    w.clock.now = now
    return reminder_tick(w.settings, FakeAdapter(NAMES), lambda: db.connect(DSN), w.notifier, now)


def test_reminder_only_inside_the_window_only_for_unready_once(make_world):
    w = make_world(notify=True)                                  # 48h before a lock at 12:00
    w.fill(1001, 1002)
    assert tick(w, LOCK - timedelta(hours=49)) == 0
    assert w.bot.requests == []
    assert tick(w, LOCK - timedelta(hours=47)) == 3
    assert sorted(c for c, _ in w.bot.requests) == [1003, 1004, 1005]
    assert all(t == fill_reminder_text(w.settings, LOCK) for _, t in w.bot.requests)
    tick(w, LOCK - timedelta(hours=40))
    tick(w, LOCK - timedelta(minutes=5))
    assert len(w.bot.requests) == 3                              # one reminder per person
    assert tick(w, LOCK) == 0                                    # the lock moment: too late


def test_reminder_not_sent_to_someone_who_filled_in_meanwhile(make_world):
    w = make_world(notify=True)
    tick(w, LOCK - timedelta(hours=47))
    assert len(w.bot.requests) == 5
    w.bot.requests.clear()
    w.fill(1003)
    tick(w, LOCK - timedelta(hours=1))
    assert w.bot.requests == []


def test_reminder_respects_configured_hours(make_world):
    w = make_world(notify=True, reminder_hours_before_lock=2)
    assert tick(w, LOCK - timedelta(hours=3)) == 0
    assert tick(w, LOCK - timedelta(hours=1)) == 5


def test_reminder_failures_are_retried_on_later_ticks_only_up_to_the_limit(make_world):
    w = make_world(notify=True)
    w.bot.always[1003] = "forbidden"
    w.bot.always[1004] = "network"
    tick(w, LOCK - timedelta(hours=40))
    assert len(w.bot.messages_to(1003)) == 1                     # blocked: no retries
    assert len(w.bot.messages_to(1004)) == 3                     # transient: three attempts
    tick(w, LOCK - timedelta(hours=30))
    assert len(w.bot.messages_to(1003)) == 1 and len(w.bot.messages_to(1004)) == 3


def test_no_reminders_after_the_draw_without_a_lock_or_without_a_notifier(make_world):
    w = make_world(notify=True)
    w.fill()
    w.draw()
    w.bot.requests.clear()
    assert tick(w, LOCK - timedelta(hours=1)) == 0
    open_ended = make_world(notify=True, profiles_lock_at=None)
    assert tick(open_ended, LOCK - timedelta(hours=1)) == 0
    plain = make_world()
    assert reminder_tick(plain.settings, FakeAdapter(NAMES), lambda: db.connect(DSN), None,
                         LOCK - timedelta(hours=1)) == 0


# --- background loop and workers -----------------------------------------------------------

def test_reminder_loop_runs_in_the_app_lifespan_and_stops(make_world):
    from fastapi.testclient import TestClient
    w = make_world(notify=True)
    with TestClient(w.app, base_url=SITE) as client:
        task = w.app.state.reminder_task
        assert task is not None and not task.done()
        assert client.get("/health").status_code == 200
    assert task.cancelled() or task.done()


def test_no_loop_without_notifier_or_lock(make_world):
    from fastapi.testclient import TestClient
    for kwargs in ({"notify": False}, {"notify": True, "profiles_lock_at": None}):
        w = make_world(**kwargs)
        with TestClient(w.app, base_url=SITE):
            assert w.app.state.reminder_task is None


def test_warns_about_several_workers(monkeypatch, caplog):
    from app.config import Settings
    from app.main import create_app
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    with caplog.at_level(logging.WARNING, logger="secret_santa"):
        create_app(Settings(site_url=SITE, profiles_lock_at=LOCK, notify_bot_token="x"),
                   FakeAdapter(NAMES), lambda: None)
    assert "single worker" in caplog.text

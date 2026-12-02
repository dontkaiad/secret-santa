"""The organizer's progress messages: five events, each once, counters only (app/admin_alerts.py)."""
import logging
import re
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import admin_alerts
from app.admin_alerts import (
    KIND_DRAW_TIME, KIND_LOCK_SOON, KIND_LOCKED, MAX_ATTEMPTS, PREFIX, Counts, admin_tick, due_events,
)
from app.alerts import Alerts
from tests.support import ADMIN, AFTER_LOCK, LOCK, NAMES, SITE, TOKEN
from tests.test_alerts import OPS_CHAT, OPS_THREAD, OPS_TOKEN, FakeOps, make

DRAW_AT = LOCK + timedelta(days=1)            # what tests.support.World configures
SOON = LOCK - timedelta(hours=24) + timedelta(minutes=1)      # a minute into the "24 hours before" window
FIVE = len(NAMES)
EARLY = LOCK - timedelta(days=5)                  # collecting, far from every deadline


class Crash(BaseException):
    """The process dying in the middle of a send."""


def tick(w, alerts, now):
    return admin_tick(w.settings, w.app.state.adapter, w.app.state.connect, alerts, now)


def log_rows(w):
    w.db.rollback()
    return {r["kind"]: r for r in w.db.execute("SELECT * FROM notify_log WHERE starts_with(kind, %s)", (PREFIX,))}


def body(text):
    """The message without its header line (`<emoji> <b>🎅 santa</b> · word`)."""
    return text.split("\n", 1)[1]


@pytest.fixture()
def ops():
    return FakeOps()


@pytest.fixture()
def alerts(ops):
    return make(ops)


# --- every event arrives, exactly once -----------------------------------------------

def test_progress_is_sent_once_for_every_number(make_world, alerts, ops):
    w = make_world()
    for count, ident in enumerate(NAMES, start=1):
        w.fill(ident)
        for _ in range(3):                                   # the check runs again and again
            tick(w, alerts, EARLY)
        if count < FIVE:
            assert body(ops.texts[-1]) == f"Санта: заполнено карточек {count} из {FIVE}"
    assert [body(t).split("\n")[0] for t in ops.texts if "карточек" in t and "все" not in t] == [
        f"Санта: заполнено карточек {n} из {FIVE}" for n in range(1, FIVE)]


def test_every_card_complete_is_its_own_message_and_replaces_the_progress_line(make_world, alerts, ops):
    w = make_world()
    w.fill(*list(NAMES)[:FIVE - 1])
    tick(w, alerts, EARLY)
    ops.calls.clear()
    w.fill(list(NAMES)[-1])
    assert tick(w, alerts, EARLY) == [f"{PREFIX}all_ready_{FIVE}"]
    assert [body(t) for t in ops.texts] == [f"Санта: все {FIVE} карточек заполнены, можно запускать жеребьёвку"]
    assert tick(w, alerts, EARLY) == [] and len(ops.calls) == 1


def test_a_roster_too_small_to_draw_never_hears_that_it_may(make_world, alerts, ops):
    w = make_world()
    w.app.state.adapter.names = {1001: "Анна", 1002: "Борис"}
    w.fill(1001, 1002)
    tick(w, alerts, EARLY)
    assert [body(t) for t in ops.texts] == ["Санта: заполнено карточек 2 из 2"]


def test_the_lock_message(make_world, alerts, ops):
    w = make_world()
    w.fill(1001, 1002, 1003)
    tick(w, alerts, LOCK + timedelta(minutes=1))
    assert "Санта: карточки закрыты. Заполнено 3 из 5, не заполнено 2" in [body(t).split("\n")[0] for t in ops.texts]
    assert not any("с опозданием" in t for t in ops.texts)


def test_the_draw_time_message_with_and_without_missing_cards(make_world, alerts, ops):
    w = make_world()
    w.fill(1001, 1002, 1003)
    tick(w, alerts, DRAW_AT + timedelta(minutes=1))
    assert ("Санта: время жеребьёвки. Заполнено 3 из 5. Запусти её в админке "
            "(не заполнено 2, без force жеребьёвка откажет)") in [t.split("\n")[1] for t in ops.texts if "время" in t]

    w2 = make_world()
    ops2 = FakeOps()
    w2.fill()
    tick(w2, make(ops2), DRAW_AT + timedelta(minutes=1))
    assert "Санта: время жеребьёвки. Заполнено 5 из 5. Запусти её в админке" in [t.split("\n")[1] for t in ops2.texts]
    assert not any("force" in t for t in ops2.texts)


def test_the_24_hour_warning_only_when_somebody_is_missing(make_world, alerts, ops):
    w = make_world()
    w.fill(1001, 1002)
    tick(w, alerts, SOON)
    warn = [t for t in ops.texts if "до закрытия" in t]
    assert [body(t) for t in warn] == ["Санта: до закрытия карточек 24 часа, не заполнено 3"]
    tick(w, alerts, SOON + timedelta(hours=3))
    assert len([t for t in ops.texts if "до закрытия" in t]) == 1

    w2 = make_world()
    ops2 = FakeOps()
    w2.fill()
    tick(w2, make(ops2), SOON)
    assert not any("до закрытия" in t for t in ops2.texts)


def test_the_24_hour_warning_is_not_sent_before_its_time_or_after_the_lock(make_world, alerts, ops):
    w = make_world()
    tick(w, alerts, LOCK - timedelta(hours=25))
    tick(w, alerts, LOCK + timedelta(minutes=1))
    assert not any("до закрытия" in t for t in ops.texts)


# --- a restart does not repeat anything ----------------------------------------------

def run_all_events(w, alerts):
    """Every kind of event, in the order time brings them."""
    w.fill(1001, 1002, 1003)
    for moment in (SOON, LOCK + timedelta(minutes=1), DRAW_AT + timedelta(minutes=1)):
        tick(w, alerts, moment)


def test_a_restart_repeats_nothing(make_world, ops):
    w = make_world()
    first = make(ops)
    run_all_events(w, first)
    sent = list(ops.texts)
    assert len(sent) == 4 and len(set(sent)) == 4        # progress, 24 hours, lock, draw time
    for _ in range(3):                                       # a new process: a fresh Alerts, a new connection, same database
        again = make(ops)
        for moment in (SOON, LOCK + timedelta(minutes=1), DRAW_AT + timedelta(minutes=1)):
            assert tick(w, again, moment) == []
    assert ops.texts == sent


def assert_each_event_goes_out_once(w, ops):
    """Run the whole timeline several times over with a fresh process each time: no text twice."""
    w.fill(1001, 1002, 1003)
    for _ in range(3):
        for moment in (EARLY, SOON, LOCK + timedelta(minutes=1), DRAW_AT + timedelta(minutes=1)):
            tick(w, make(ops), moment)
    assert len(ops.texts) == len(set(ops.texts)), "an event was sent twice"


def test_the_dedupe_check_goes_red_when_the_claim_is_broken(make_world, ops, monkeypatch):
    """The guard of the guard: with the claim switched off, the same check must fail."""
    assert_each_event_goes_out_once(make_world(), FakeOps())             # whole, it passes
    broken = FakeOps()
    monkeypatch.setattr(admin_alerts, "claim_slot", lambda *a, **k: True)
    with pytest.raises(AssertionError, match="sent twice"):
        assert_each_event_goes_out_once(make_world(), broken)


def test_the_dedupe_check_goes_red_when_the_slot_is_not_recorded_as_sent(make_world, monkeypatch):
    """A claim that always finds the slot free (a failed row is retried) is the other way to break it."""
    broken = FakeOps()
    real = admin_alerts.claim_slot
    monkeypatch.setattr(admin_alerts, "claim_slot", lambda conn, kind, slot, statuses, n: real(
        conn, kind, slot, ("failed", "sent", "sending"), None))
    with pytest.raises(AssertionError, match="sent twice"):
        assert_each_event_goes_out_once(make_world(), broken)


# --- late is better than never ---------------------------------------------------------

def test_a_deploy_long_after_the_lock_still_sends_once_and_says_it_is_late(make_world, alerts, ops):
    w = make_world()
    w.fill(1001, 1002, 1003)
    delivered = tick(w, alerts, DRAW_AT + timedelta(days=2))
    assert KIND_LOCKED in delivered and KIND_DRAW_TIME in delivered and KIND_LOCK_SOON not in delivered
    late = [t for t in ops.texts if "карточки закрыты" in t or "время жеребьёвки" in t]
    assert len(late) == 2 and all(t.endswith("<i>с опозданием</i>") for t in late)
    assert tick(w, make(ops), DRAW_AT + timedelta(days=3)) == []


def test_the_24_hour_warning_found_late_does_not_claim_24_hours_are_left(make_world, alerts, ops):
    w = make_world()
    tick(w, alerts, LOCK - timedelta(hours=5))
    [text] = [t for t in ops.texts if "до закрытия" in t]
    assert "меньше 24 часов" in text and "24 часа" not in text and text.endswith("<i>с опозданием</i>")


def test_on_time_messages_carry_no_late_note():
    counts = Counts(2, 5)
    for event in due_events(LOCK + timedelta(minutes=2), LOCK, DRAW_AT, counts):
        assert "с опозданием" not in event.text


def test_a_draw_time_before_the_lock_waits_for_the_lock():
    early = LOCK - timedelta(hours=3)
    assert not [e for e in due_events(LOCK - timedelta(hours=1), LOCK, early, Counts(5, 5)) if e.kind == KIND_DRAW_TIME]
    [e] = [e for e in due_events(LOCK + timedelta(minutes=1), LOCK, early, Counts(5, 5)) if e.kind == KIND_DRAW_TIME]
    assert "с опозданием" not in e.text


# --- nothing after the draw; a reset starts over ----------------------------------------

def test_nothing_is_sent_once_the_draw_has_run(make_world, alerts, ops):
    w = make_world(alerts=alerts)
    w.fill()
    w.draw()
    ops.calls.clear()                                         # the draw's own alert is not under test
    assert tick(w, alerts, DRAW_AT + timedelta(days=1)) == [] and ops.calls == []


def test_a_reset_clears_the_records_and_the_events_come_back(make_world, alerts, ops):
    w = make_world(alerts=alerts)
    w.fill()
    tick(w, alerts, AFTER_LOCK)
    assert log_rows(w)
    assert all(r["tg_id"] == 0 for r in log_rows(w).values())
    w.draw()
    w.db.execute("INSERT INTO notify_log (kind, tg_id, status) VALUES ('draw_done', 1002, 'sent')")
    w.db.commit()
    assert log_rows(w), "the draw itself must not clear them: only a reset does"
    assert w.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True}).status_code == 200
    assert log_rows(w) == {}
    assert w.scalar("SELECT count(*) FROM notify_log WHERE kind = 'reminder_x'") == 0
    ops.calls.clear()
    delivered = tick(w, alerts, AFTER_LOCK)
    assert f"{PREFIX}all_ready_{FIVE}" in delivered and KIND_LOCKED in delivered


def test_a_reset_leaves_the_participants_reminder_records_alone(make_world, alerts):
    w = make_world(alerts=alerts)
    w.fill()
    w.db.execute("INSERT INTO notify_log (kind, tg_id, status) VALUES ('fill_reminder', 1002, 'sent')")
    w.db.commit()
    w.draw()
    w.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True})
    assert w.scalar("SELECT count(*) FROM notify_log WHERE kind = 'fill_reminder'") == 1


def test_an_unconfirmed_organizer_message_is_not_reported_as_an_unconfirmed_notification(make_world):
    w = make_world()
    w.db.execute("INSERT INTO notify_log (kind, tg_id, status) VALUES ('admin_locked', 0, 'sending')")
    w.db.commit()
    assert w.get("/api/admin/status", ADMIN).json()["notifications_unconfirmed"] == 0


# --- trouble on the way -------------------------------------------------------------------

def test_a_failed_delivery_is_retried_and_then_stays_quiet(make_world):
    w = make_world()
    w.fill(1001)
    bad, good = FakeOps("500"), FakeOps()
    assert tick(w, make(bad), EARLY) == []
    assert log_rows(w)[f"{PREFIX}progress_1"]["status"] == "failed"
    assert tick(w, make(good), EARLY) == [f"{PREFIX}progress_1"]
    assert log_rows(w)[f"{PREFIX}progress_1"]["status"] == "sent" and log_rows(w)[f"{PREFIX}progress_1"]["attempts"] == 2
    assert tick(w, make(good), EARLY) == [] and len(good.calls) == 1


def test_delivery_is_given_up_after_a_few_tries(make_world):
    w = make_world()
    w.fill(1001)
    bad = FakeOps("network")
    for _ in range(MAX_ATTEMPTS + 3):
        tick(w, make(bad), EARLY)
    assert len(bad.calls) == MAX_ATTEMPTS
    assert log_rows(w)[f"{PREFIX}progress_1"]["attempts"] == MAX_ATTEMPTS


def test_a_crash_between_the_claim_and_the_send_does_not_send_twice(make_world, ops, monkeypatch):
    w = make_world()
    w.fill(1001)
    alerts = make(ops)
    monkeypatch.setattr(alerts, "deliver", lambda *a, **k: (_ for _ in ()).throw(Crash()))
    with pytest.raises(Crash):
        tick(w, alerts, EARLY)
    assert log_rows(w)[f"{PREFIX}progress_1"]["status"] == "sending"
    assert tick(w, make(ops), EARLY) == [] and ops.calls == []         # at most once: never resent


# --- without TG_LOG_* ----------------------------------------------------------------------

def test_without_the_ops_settings_nothing_happens_and_nothing_is_claimed(make_world):
    w = make_world()
    w.fill()
    disabled = Alerts()
    assert tick(w, disabled, DRAW_AT + timedelta(days=1)) == []
    assert log_rows(w) == {}


def test_the_background_task_only_exists_when_alerts_do(make_world, alerts):
    quiet = make_world()
    with TestClient(quiet.app, base_url=SITE):
        assert quiet.app.state.admin_alerts_task is None
    loud = make_world(alerts=alerts)
    with TestClient(loud.app, base_url=SITE):
        assert loud.app.state.admin_alerts_task is not None
    assert loud.app.state.admin_alerts_task.cancelled() or loud.app.state.admin_alerts_task.done()


def test_the_running_loop_sends_once_through_the_real_app(make_world, ops):
    import time
    w = make_world(alerts=make(ops, background=False))
    w.fill(1001)
    w.clock.now = EARLY
    with TestClient(w.app, base_url=SITE):
        deadline = time.time() + 5
        while time.time() < deadline and not ops.calls:
            time.sleep(0.05)
    assert [body(t) for t in ops.texts][:1] == [f"Санта: заполнено карточек 1 из {FIVE}"]
    assert len(ops.texts) == 1


def test_a_crashing_tick_is_reported_by_class_only_and_the_loop_survives(make_world, ops, monkeypatch):
    import time
    import app.main as main
    w = make_world()
    alerts = make(ops, background=False)

    def boom(*a, **k):
        raise RuntimeError("secret detail 1001 Анна")
    monkeypatch.setattr(main, "admin_tick", boom)
    app = main.create_app(w.settings, w.app.state.adapter, w.app.state.connect, w.clock, alerts=alerts,
                          admin_interval=0.05)
    with TestClient(app, base_url=SITE):
        deadline = time.time() + 5
        while time.time() < deadline and not any("admin_tick" in t for t in ops.texts):
            time.sleep(0.05)
    assert any("admin_tick" in t and "RuntimeError" in t for t in ops.texts)
    assert not any("secret detail" in t or "Анна" in t for t in ops.texts)


# --- counters only ------------------------------------------------------------------------------

TEMPLATES = [
    r"Санта: заполнено карточек \d+ из \d+",
    r"Санта: все \d+ карточек заполнены, можно запускать жеребьёвку",
    r"Санта: до закрытия карточек (24 часа|меньше 24 часов), не заполнено \d+",
    r"Санта: карточки закрыты\. Заполнено \d+ из \d+, не заполнено \d+",
    r"Санта: время жеребьёвки\. Заполнено \d+ из \d+\. Запусти её в админке"
    r"( \(не заполнено \d+, без force жеребьёвка откажет\))?",
]


def every_text(make_world):
    """All the texts the five events can produce, from a roster with real-looking data in it."""
    texts = []
    for filled in ((), (1001,), (1001, 1002, 1003), tuple(NAMES)):
        w = make_world()
        ops = FakeOps()
        if filled:
            w.fill(*filled)
        for moment in (EARLY, SOON, LOCK + timedelta(minutes=1), DRAW_AT + timedelta(minutes=1), DRAW_AT + timedelta(days=4)):
            tick(w, make(ops), moment)
        texts += ops.texts
    return texts


def test_the_texts_are_numbers_inside_fixed_words(make_world):
    texts = every_text(make_world)
    assert len(texts) > 12
    for text in texts:
        header, *rest = text.split("\n")
        assert re.fullmatch(r"[^\s]+ <b>🎅 santa</b> · [a-z]+", header), header
        assert any(re.fullmatch(t, rest[0]) for t in TEMPLATES), rest[0]
        assert len(rest) == 1 or rest[1] == "<i>с опозданием</i>", rest


def test_no_name_id_address_or_secret_is_in_any_text_or_log(make_world, caplog):
    caplog.set_level(logging.DEBUG)
    texts = every_text(make_world)
    forbidden = [*NAMES.values(), *map(str, NAMES), "секрет-", "фио-", "улица-", "Страна", "Город", "+0",
                 TOKEN, OPS_TOKEN, str(OPS_CHAT), "santa.example", "t.me"]
    blob = "\n".join(texts)
    logs = "\n".join(r.getMessage() for r in caplog.records)
    for word in forbidden:
        assert word not in blob, word
        assert word not in logs, word


def test_the_event_builder_takes_only_counters():
    """The builder cannot be handed a name: its inputs are moments and a Counts of two integers."""
    import inspect
    assert [f for f in Counts.__dataclass_fields__] == ["ready", "total"]
    assert list(inspect.signature(due_events).parameters) == ["now", "lock_at", "draw_at", "counts"]
    for event in due_events(LOCK + timedelta(minutes=1), LOCK, DRAW_AT, Counts(2, 5)):
        assert not re.search(r"[A-Za-z]{3,}\d{3,}", event.text)

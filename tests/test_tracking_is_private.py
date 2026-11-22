"""A tracking number is for the receiver (in the bot message) and for the giver who typed it (on their own
screen). It must leave no trace anywhere else: not in any admin answer, the audit log, the mailing log,
an ops alert, a log line, an error text or any other participant's answers. One story is run (marks,
refusals, a failed mailing, a resend, an edit, a reset) and every place that can be seen is searched."""
import logging

import pytest

from tests.support import ADMIN, AFTER_LOCK, NAMES
from tests.test_alerts import FakeOps, make as make_alerts

MARK = "TRK-9f3a-PRIVATE-001"                       # a giver's tracking number the receiver may see
XSS = "<img src=x onerror=alert(1)>TRK-XSS-77&amp;"
REFUSED = "TRK-REFUSED-" + "z" * 121                 # too long: refused, and must not be echoed back
CONTROL = "TRK-CTRL-5\nline"                         # a control character: refused
EARLY = "TRK-EARLY-42"                               # sent before any draw: refused (409)
ALL = (MARK, XSS, REFUSED, CONTROL, EARLY, "TRK-REFUSED", "TRK-CTRL", "TRK-XSS", "TRK-EARLY", "PRIVATE-001")
EVERYONE = (ADMIN, *NAMES)


@pytest.fixture()
def story(make_world, caplog):
    caplog.set_level(logging.DEBUG)
    ops = FakeOps()
    w = make_world(notify=True, alerts=make_alerts(ops))
    seen = []                                         # (label, who, status, text)

    def look(label, method, path, user=None, json=None):
        r = w.call(method, path, user, json=json)
        seen.append((label, user, r.status_code, r.text))
        return r

    w.fill()
    look("early", "POST", "/api/giftee/sent", 1002, {"tracking": EARLY})              # no draw yet
    w.clock.now = AFTER_LOCK
    look("draw", "POST", "/api/admin/draw", ADMIN, {"force": False})
    pairs = w.pairs()
    w.bot.always[pairs[1004]] = "forbidden"                                           # a failing mailing -> alert
    w.bot.always[pairs[1005]] = "500"
    w.bot.requests.clear()
    results = {
        "mark": look("mark", "POST", "/api/giftee/sent", 1002, {"tracking": MARK}),
        "xss": look("xss", "POST", "/api/giftee/sent", 1003, {"tracking": XSS}),
        "long": look("long", "POST", "/api/giftee/sent", 1004, {"tracking": REFUSED}),
        "ctrl": look("ctrl", "POST", "/api/giftee/sent", 1004, {"tracking": CONTROL}),
        "plain": look("plain", "POST", "/api/giftee/sent", 1004, {}),
        "again": look("again", "POST", "/api/giftee/sent", 1002, {"tracking": "TRK-AGAIN"}),
    }
    for user in EVERYONE:
        for path in ("/api/state", "/api/me", "/api/giftee", "/api/gift"):
            look(f"read {path}", "GET", path, user)
    look("status", "GET", "/api/admin/status", ADMIN)
    look("resend", "POST", "/api/admin/notify/resend", ADMIN, {"kind": "gift_sent"})
    look("resend all", "POST", "/api/admin/notify/resend", ADMIN, {"kind": "draw_done"})
    look("edit", "PUT", "/api/admin/profiles/1003", ADMIN, {"confirm": True, "addr_city": "Другой"})
    look("status 2", "GET", "/api/admin/status", ADMIN)

    w.db.rollback()
    tables = {}
    for row in w.db.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall():
        name = row["tablename"]
        tables[name] = repr(w.db.execute(f'SELECT * FROM "{name}"').fetchall())      # trusted names only
    stored = {r["giver_tg_id"]: r["tracking"] for r in w.db.execute("SELECT giver_tg_id, tracking FROM draw")}
    out = dict(w=w, ops=ops, seen=seen, results=results, pairs=pairs, tables=tables, stored=stored,
               caplog=caplog)
    yield out


def contains(text):
    return [m for m in ALL if m in text]


def test_the_story_really_stored_and_delivered_it(story):
    """The controls: without these the searches below would pass on an empty story."""
    r, w, pairs = story["results"], story["w"], story["pairs"]
    assert r["mark"].status_code == 200 and r["mark"].json()["tracking"] == MARK
    assert r["xss"].json()["tracking"] == XSS
    assert [r["long"].status_code, r["ctrl"].status_code, r["plain"].status_code] == [422, 422, 200]
    assert story["stored"][1002] == MARK and story["stored"][1003] == XSS and story["stored"][1004] is None
    assert story["stored"][1002] == MARK                                              # the first mark won
    texts = {}
    for chat, text in w.bot.requests:
        texts.setdefault(chat, []).append(text)
    assert any(f"Трек-номер: {MARK}" in t for t in texts[pairs[1002]])
    assert any(f"Трек-номер: {XSS}" in t for t in texts[pairs[1003]])
    assert [s for s in story["seen"] if s[0] == "early"][0][2] == 409
    assert story["ops"].texts                                                          # a mailing alert was sent


def test_it_is_only_in_the_one_column_of_the_giver_s_row(story):
    for name, dump in story["tables"].items():
        if name == "draw":
            assert not contains(dump.replace(MARK, "").replace(XSS, "")), name       # only the two stored values
        else:
            assert not contains(dump), name                                            # audit, mail log, cards, ...


def test_no_answer_to_anyone_else_has_it_and_no_answer_has_a_refused_one(story):
    pairs = story["pairs"]
    for label, user, status, text in story["seen"]:
        own_screen = label in ("read /api/giftee", "mark", "xss", "again") and user in (1002, 1003)
        if own_screen:
            continue                                                                   # the giver's own answers
        if label == "read /api/gift" and user in (pairs[1002], pairs[1003]):
            own = MARK if user == pairs[1002] else XSS                                 # a receiver: only their own gift
            assert own in text.replace("\\u003c", "<").replace("\\u003e", ">"), (label, user)
            assert [m for m in contains(text) if m not in (MARK, XSS, "PRIVATE-001", "TRK-XSS")] == [], user
            other = XSS if own == MARK else MARK
            assert other not in text and ("TRK-XSS" if other == XSS else "PRIVATE-001") not in text, user
            continue
        assert not contains(text), (label, user)


def test_a_refusal_names_the_field_and_never_echoes_the_value(story):
    for label in ("long", "ctrl"):
        body = story["results"][label].json()
        assert body == {"error": "invalid_request", "fields": ["tracking"]}
    early = [s for s in story["seen"] if s[0] == "early"][0]
    assert early[3] == '{"error":"not_drawn"}'


def test_the_giver_sees_only_their_own_value(story):
    own = {u: next(t for label, who, _, t in story["seen"] if label == "read /api/giftee" and who == u)
           for u in EVERYONE}
    assert MARK in own[1002] and XSS.replace("<", "\\u003c") not in own[1002] and MARK not in own[1003]
    assert "TRK-XSS" in own[1003] and "TRK-XSS" not in own[1002]
    for user in (1001, 1004, 1005, ADMIN):
        assert not contains(own[user]), user


def test_no_ops_alert_has_it(story):
    assert not contains(repr(story["ops"].texts))
    assert not contains(repr(story["ops"].calls))


def test_no_log_line_has_it(story):
    log = story["caplog"]
    records = [*log.get_records("setup"), *log.records]          # the story ran during setup
    lines = [r.getMessage() + (r.exc_text or "") for r in records]
    assert lines and not contains("\n".join(lines))


def test_the_mail_only_goes_to_the_right_receiver(story):
    pairs = story["pairs"]
    for chat, text in story["w"].bot.requests:
        if "Трек-номер" in text:
            assert chat in (pairs[1002], pairs[1003]), chat
            assert "TRK-REFUSED" not in text and "TRK-CTRL" not in text and "TRK-EARLY" not in text
    names = " ".join(NAMES.values())
    for chat, text in story["w"].bot.requests:
        assert not any(n in text for n in NAMES.values()), (chat, names)              # no giver's name in any text


def test_a_reset_leaves_no_trace_in_any_table(story):
    w = story["w"]
    assert w.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True}).status_code == 200
    w.db.rollback()
    for row in w.db.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall():
        dump = repr(w.db.execute(f'SELECT * FROM "{row["tablename"]}"').fetchall())
        assert not contains(dump), row["tablename"]
    for user in EVERYONE:
        assert not contains(w.get("/api/giftee", user).text)
        assert not contains(w.get("/api/gift", user).text)
        assert not contains(w.get("/api/admin/status", ADMIN).text)

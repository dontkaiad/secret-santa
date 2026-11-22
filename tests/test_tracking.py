"""The tracking number a giver may add when marking a gift as sent."""
from urllib.parse import unquote, urlsplit

import pytest

from app.notify import gift_sent_text
from tests.support import ADMIN, NAMES
from tests.test_tracking_link import HOSTILE

TRACK = "RB123456789CN"


def sent(w, giver=1002, **body):
    return w.call("POST", "/api/giftee/sent", giver, json=body)


@pytest.fixture()
def drawn(make_world):
    w = make_world(notify=True)
    w.fill()
    w.draw()
    w.bot.requests.clear()
    w.bot.payloads.clear()
    return w


# --- saved, and delivered to the receiver ----------------------------------------------------

def test_the_tracking_is_saved_shown_to_the_giver_and_sent_to_the_receiver(drawn):
    receiver = drawn.pairs()[1002]
    r = sent(drawn, tracking=TRACK)
    assert r.status_code == 200 and r.json()["tracking"] == TRACK and r.json()["gift_status"] == "sent"
    assert drawn.get("/api/giftee", 1002).json()["tracking"] == TRACK            # the giver's own screen
    assert drawn.scalar("SELECT tracking FROM draw WHERE giver_tg_id = 1002") == TRACK
    assert [(chat, text) for chat, text in drawn.bot.requests] == [(receiver, gift_sent_text(drawn.settings, TRACK))]
    text = drawn.bot.requests[0][1]
    assert f"Трек-номер: {TRACK}" in text and NAMES[1002] not in text            # still no name of the giver


def test_without_a_tracking_everything_works_as_before(drawn):
    receiver = drawn.pairs()[1002]
    for body in ({}, {"tracking": None}, {"tracking": ""}, {"tracking": "   "}):
        drawn.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True})
        drawn.draw()
        drawn.bot.requests.clear()
        receiver = drawn.pairs()[1002]
        r = sent(drawn, **body)
        assert r.status_code == 200 and r.json()["tracking"] is None
        assert drawn.get("/api/giftee", 1002).json()["tracking"] is None
        assert drawn.scalar("SELECT tracking FROM draw WHERE giver_tg_id = 1002") is None
        assert drawn.bot.requests == [(receiver, gift_sent_text(drawn.settings))]
        assert "Трек" not in drawn.bot.requests[0][1]


def test_the_edges_are_trimmed(drawn):
    assert sent(drawn, tracking=f"   {TRACK} 　 ").json()["tracking"] == TRACK
    assert drawn.scalar("SELECT tracking FROM draw WHERE giver_tg_id = 1002") == TRACK


def test_120_characters_are_fine_and_121_is_a_422_that_does_not_echo_it(drawn):
    assert sent(drawn, giver=1003, tracking="я" * 120).status_code == 200
    r = sent(drawn, tracking="Ж" * 121)
    assert r.status_code == 422 and r.json() == {"error": "invalid_request", "fields": ["tracking"]}
    assert "Ж" not in r.text
    assert drawn.get("/api/giftee", 1002).json()["gift_status"] == "pending"     # nothing was marked
    assert drawn.bot.requests == [(drawn.pairs()[1003], gift_sent_text(drawn.settings, "я" * 120))]


def test_the_limit_counts_after_trimming(drawn):
    assert sent(drawn, tracking="  " + "a" * 120 + "  ").status_code == 200


@pytest.mark.parametrize("bad", [
    "AB\n12", "AB\r12", "AB\t12", "AB\x0012", "AB\x1b[31m12", "AB\x7f12", "AB​12", "AB‮12",
    "AB 1", "AB­12", "﻿AB12",
])
def test_control_characters_are_refused(drawn, bad):
    r = sent(drawn, tracking=bad)
    assert r.status_code == 422 and r.json()["fields"] == ["tracking"]
    assert drawn.get("/api/giftee", 1002).json()["gift_status"] == "pending"
    assert drawn.bot.requests == []


@pytest.mark.parametrize("bad", [123456, True, ["a"], {"a": 1}, 1.5])
def test_only_text_is_accepted(drawn, bad):
    assert sent(drawn, tracking=bad).status_code == 422


def test_unknown_fields_are_refused(drawn):
    r = drawn.call("POST", "/api/giftee/sent", 1002, json={"tracking": TRACK, "giver": 1003})
    assert r.status_code == 422
    assert drawn.get("/api/giftee", 1002).json()["gift_status"] == "pending"


def test_unicode_text_and_punctuation_are_fine(drawn):
    value = "Почта России: 14 3 5 ✓ №7 (ЕМS) #12/ab"
    assert sent(drawn, tracking=value).json()["tracking"] == value


def test_the_first_mark_wins_a_second_one_neither_changes_nor_resends(drawn):
    sent(drawn, tracking=TRACK)
    again = sent(drawn, tracking="OTHER-999")
    assert again.status_code == 200 and again.json()["tracking"] == TRACK
    assert drawn.scalar("SELECT tracking FROM draw WHERE giver_tg_id = 1002") == TRACK
    assert len(drawn.bot.requests) == 1


# --- the message is plain text --------------------------------------------------------------

def test_the_message_is_plain_text_and_special_characters_arrive_as_typed(drawn):
    odd = "<b>x</b> & _a_ *b* [c](http://x.test) `d` \\ &lt;"
    sent(drawn, tracking=odd)
    payload = drawn.bot.payloads[0]
    assert "parse_mode" not in payload and "entities" not in payload
    assert f"Трек-номер: {odd}" in payload["text"]


def test_the_message_that_is_really_sent_has_the_number_and_a_link_to_follow_the_parcel(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, tracking=TRACK)
    (chat, text), = drawn.bot.requests
    assert chat == receiver
    lines = text.split("\n")
    assert lines[1] == f"Трек-номер: {TRACK}"
    assert lines[2] == "Проверить посылку: https://t.17track.net/ru#nums=RB123456789CN"
    assert "parse_mode" not in drawn.bot.payloads[0] and "entities" not in drawn.bot.payloads[0]
    assert NAMES[1002] not in text


@pytest.mark.parametrize("value", HOSTILE)
def test_whatever_the_giver_typed_the_link_that_reaches_the_bot_only_carries_it_encoded(drawn, value):
    assert sent(drawn, tracking=value).status_code == 200
    text = drawn.bot.requests[0][1]
    assert f"Трек-номер: {value}" in text
    link = text.split("\n")[2].removeprefix("Проверить посылку: ")
    parts = urlsplit(link)
    assert (parts.scheme, parts.netloc, parts.path, parts.query) == ("https", "t.17track.net", "/ru", "")
    assert unquote(parts.fragment[len("nums="):]) == value and parts.fragment.startswith("nums=")
    assert "parse_mode" not in drawn.bot.payloads[0]


def test_a_message_without_a_tracking_has_no_link_line(drawn):
    sent(drawn)
    assert drawn.bot.requests[0][1] == gift_sent_text(drawn.settings)
    assert "17track" not in drawn.bot.requests[0][1]


def test_a_resend_by_the_organizer_carries_the_tracking_too(drawn):
    receiver = drawn.pairs()[1002]
    drawn.bot.always[receiver] = "forbidden"            # the receiver has not pressed /start yet
    sent(drawn, tracking=TRACK)
    drawn.bot.always.pop(receiver)
    drawn.bot.requests.clear()
    assert drawn.call("POST", "/api/admin/notify/resend", ADMIN, json={"kind": "gift_sent"}).status_code == 200
    assert [(c, f"Трек-номер: {TRACK}" in t, "t.17track.net/ru#nums=RB123456789CN" in t)
            for c, t in drawn.bot.requests] == [(receiver, True, True)]


def test_each_receiver_gets_only_their_own_tracking(drawn):
    pairs = drawn.pairs()
    sent(drawn, giver=1002, tracking="AAA-1")
    sent(drawn, giver=1003, tracking="BBB-2")
    sent(drawn, giver=1004)
    texts = {chat: text for chat, text in drawn.bot.requests}
    assert "AAA-1" in texts[pairs[1002]] and "BBB-2" not in texts[pairs[1002]]
    assert "BBB-2" in texts[pairs[1003]] and "AAA-1" not in texts[pairs[1003]]
    assert "Трек" not in texts[pairs[1004]]


# --- who can see it ----------------------------------------------------------------------------

def test_nobody_else_sees_it_through_the_api(drawn):
    sent(drawn, tracking=TRACK)
    others = [u for u in (*NAMES, ADMIN) if u != 1002]
    assert drawn.pairs()[1002] in others                                        # the receiver is among them
    for user in others:
        for path in ("/api/state", "/api/me", "/api/giftee", "/api/admin/status"):
            assert TRACK not in drawn.get(path, user).text, (user, path)
    assert TRACK in drawn.get("/api/giftee", 1002).text                           # the giver's own screen


# --- reset ----------------------------------------------------------------------------------

def test_a_reset_clears_it_and_the_next_draw_starts_without_it(drawn):
    sent(drawn, tracking=TRACK)
    assert drawn.scalar("SELECT count(*) FROM draw WHERE tracking IS NOT NULL") == 1
    assert drawn.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True}).status_code == 200
    assert drawn.scalar("SELECT count(*) FROM draw") == 0
    assert drawn.scalar("SELECT count(*) FROM draw WHERE tracking IS NOT NULL") == 0
    drawn.draw()
    assert drawn.scalar("SELECT count(*) FROM draw WHERE tracking IS NOT NULL") == 0
    assert drawn.get("/api/giftee", 1002).json()["tracking"] is None

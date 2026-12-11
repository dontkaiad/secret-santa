"""Where to pick the parcel up: an optional text the giver may add when marking a gift as sent.
It is shown to the receiver as text and is never part of the parcel-tracking link."""
from urllib.parse import unquote, urlsplit

import pytest

from app.notify import gift_sent_text, tracking_url
from tests.support import ADMIN, NAMES

TRACK = "RB123456789CN"
PICK = "Пункт выдачи «Ёлочка», ул. Выдуманная, 7, ящик 12"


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


def stored(w, giver=1002):
    return w.scalar(f"SELECT pickup FROM draw WHERE giver_tg_id = {int(giver)}")


# --- saved, shown, delivered ---------------------------------------------------------------------

def test_the_pickup_is_saved_shown_to_the_giver_and_to_the_receiver(drawn):
    receiver = drawn.pairs()[1002]
    r = sent(drawn, tracking=TRACK, pickup=PICK)
    assert r.status_code == 200
    assert (r.json()["pickup"], r.json()["tracking"], r.json()["gift_status"]) == (PICK, TRACK, "sent")
    assert drawn.get("/api/giftee", 1002).json()["pickup"] == PICK                   # the giver's own screen
    assert stored(drawn) == PICK
    body = drawn.get("/api/gift", receiver).json()
    assert body["sent"] is True and body["pickup"] == PICK and body["tracking"] == TRACK
    assert set(body) == {"sent", "sent_at", "tracking", "pickup"}                    # nothing else, ever


def test_the_telegram_message_has_the_pickup_on_a_line_of_its_own(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, tracking=TRACK, pickup=PICK)
    (chat, text), = drawn.bot.requests
    assert chat == receiver and text == gift_sent_text(drawn.settings, TRACK, PICK)
    lines = text.split("\n")
    assert lines[1] == f"Трек-номер: {TRACK}"
    assert lines[2].startswith("Проверить посылку: https://t.17track.net/ru#nums=")
    assert lines[3] == f"Где забирать: {PICK}"
    assert NAMES[1002] not in text                                                   # still no name of the giver
    assert "parse_mode" not in drawn.bot.payloads[0] and "entities" not in drawn.bot.payloads[0]


def test_a_pickup_without_a_tracking_still_reaches_the_receiver(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, pickup=PICK)
    body = drawn.get("/api/gift", receiver).json()
    assert body["tracking"] is None and body["pickup"] == PICK
    (_, text), = drawn.bot.requests
    assert f"Где забирать: {PICK}" in text
    assert "Трек" not in text and "17track" not in text                              # no link without a number


def test_a_tracking_without_a_pickup_is_exactly_what_it_was(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, tracking=TRACK)
    assert drawn.bot.requests == [(receiver, gift_sent_text(drawn.settings, TRACK))]
    assert "Где забирать" not in drawn.bot.requests[0][1]
    assert drawn.get("/api/gift", receiver).json()["pickup"] is None


# --- optional, and empty means NULL --------------------------------------------------------------

def test_the_pickup_is_optional_and_empty_or_blank_is_null(drawn):
    for body in ({}, {"pickup": None}, {"pickup": ""}, {"pickup": "   "}, {"pickup": "　"}):
        drawn.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True})
        drawn.draw()
        drawn.bot.requests.clear()
        receiver = drawn.pairs()[1002]
        r = sent(drawn, **body)
        assert r.status_code == 200 and r.json()["pickup"] is None, body
        assert stored(drawn) is None, body                                           # NULL, never ''
        assert drawn.get("/api/giftee", 1002).json()["pickup"] is None
        assert drawn.get("/api/gift", receiver).json()["pickup"] is None
        assert drawn.bot.requests == [(receiver, gift_sent_text(drawn.settings))], body
        assert "Где забирать" not in drawn.bot.requests[0][1]


def test_the_edges_are_trimmed(drawn):
    assert sent(drawn, pickup=f"   {PICK} 　 ").json()["pickup"] == PICK
    assert stored(drawn) == PICK


# --- length --------------------------------------------------------------------------------------

def test_200_characters_are_fine_and_201_is_a_422_that_does_not_echo_it(drawn):
    assert sent(drawn, giver=1003, pickup="я" * 200).status_code == 200
    assert stored(drawn, 1003) == "я" * 200
    drawn.bot.requests.clear()
    r = sent(drawn, pickup="Ж" * 201)
    assert r.status_code == 422 and r.json() == {"error": "invalid_request", "fields": ["pickup"]}
    assert "Ж" not in r.text
    assert drawn.get("/api/giftee", 1002).json()["gift_status"] == "pending"         # nothing was marked
    assert drawn.bot.requests == []


def test_the_limit_counts_after_trimming(drawn):
    assert sent(drawn, pickup="  " + "a" * 200 + "  ").status_code == 200


def test_a_refused_pickup_does_not_lose_a_good_tracking_but_marks_nothing(drawn):
    r = sent(drawn, tracking=TRACK, pickup="Ж" * 201)
    assert r.status_code == 422 and r.json()["fields"] == ["pickup"]
    assert drawn.scalar("SELECT count(*) FROM draw WHERE gift_status = 'sent'") == 0
    assert drawn.scalar("SELECT count(*) FROM draw WHERE tracking IS NOT NULL OR pickup IS NOT NULL") == 0


# --- control characters and types ------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    "ул. А\nд. 1", "ул. А\rд. 1", "ул. А\tд. 1", "ул. А\x00д. 1", "ул. А\x1b[31mд. 1", "ул. А\x7fд. 1",
    "ул. А\u200bд. 1",      # zero-width space (Cf)
    "ул. А\u202eд. 1",      # right-to-left override (Cf)
    "ул. А\u2028д. 1",      # line separator (Zl)
    "ул. А\u2029д. 1",      # paragraph separator (Zp)
    "ул. А\u00adд. 1",      # soft hyphen (Cf)
    "\ufeffул. А",          # byte order mark (Cf)
])
def test_control_characters_are_refused(drawn, bad):
    r = sent(drawn, pickup=bad)
    assert r.status_code == 422 and r.json() == {"error": "invalid_request", "fields": ["pickup"]}
    assert drawn.get("/api/giftee", 1002).json()["gift_status"] == "pending"
    assert drawn.bot.requests == []


def test_both_fields_refused_are_both_named_and_neither_is_echoed(drawn):
    r = sent(drawn, tracking="A\nB", pickup="C\nD")
    assert r.status_code == 422 and r.json() == {"error": "invalid_request", "fields": ["pickup", "tracking"]}


@pytest.mark.parametrize("bad", [123456, True, ["a"], {"a": 1}, 1.5])
def test_only_text_is_accepted(drawn, bad):
    assert sent(drawn, pickup=bad).status_code == 422


def test_unicode_text_and_punctuation_are_fine(drawn):
    value = "Почта: «Ёлочка» №7 (окно 3) #12/ab, пн–пт 9:00–18:00 ✓"
    assert sent(drawn, pickup=value).json()["pickup"] == value


def test_the_first_mark_wins_a_second_one_neither_changes_nor_resends(drawn):
    sent(drawn, pickup=PICK)
    again = sent(drawn, pickup="Другое место")
    assert again.status_code == 200 and again.json()["pickup"] == PICK
    assert stored(drawn) == PICK
    assert len(drawn.bot.requests) == 1


# --- the pickup is text, and never part of the parcel link ---------------------------------------

def test_the_message_is_plain_text_and_special_characters_arrive_as_typed(drawn):
    odd = "<b>x</b> & _a_ *b* [c](http://x.test) `d` \\ &lt;"
    sent(drawn, pickup=odd)
    payload = drawn.bot.payloads[0]
    assert "parse_mode" not in payload and "entities" not in payload
    assert f"Где забирать: {odd}" in payload["text"]


def test_the_tracking_site_link_has_the_tracking_and_nothing_of_the_pickup(drawn):
    sent(drawn, tracking=TRACK, pickup=PICK)
    text = drawn.bot.requests[0][1]
    link_line = next(line for line in text.split("\n") if line.startswith("Проверить посылку: "))
    link = link_line.removeprefix("Проверить посылку: ")
    assert link == tracking_url(TRACK) == "https://t.17track.net/ru#nums=RB123456789CN"
    parts = urlsplit(link)
    assert unquote(parts.fragment) == f"nums={TRACK}"
    for piece in ("Ёлочка", "Выдуманная", "ящик", "%D0"):
        assert piece not in link
    assert [line for line in text.split("\n") if "17track" in line] == [link_line]    # the one line with the link
    assert "Где забирать" not in link_line


@pytest.mark.parametrize("pickup", ["https://evil.test/x", "javascript:alert(1)", "a#b?c&d", "nums=EVIL1"])
def test_a_url_shaped_pickup_is_just_text_and_does_not_reach_the_link(drawn, pickup):
    assert sent(drawn, tracking=TRACK, pickup=pickup).status_code == 200
    text = drawn.bot.requests[0][1]
    assert f"Где забирать: {pickup}" in text
    assert text.split("\n")[2] == f"Проверить посылку: {tracking_url(TRACK)}"
    assert gift_sent_text(drawn.settings, TRACK, pickup).count("17track") == 1


def test_the_message_function_does_not_let_the_pickup_change_the_link():
    from app.config import Settings
    settings = Settings(site_url="https://santa.example.test")
    with_pickup = gift_sent_text(settings, TRACK, PICK).split("\n")
    without = gift_sent_text(settings, TRACK).split("\n")
    assert with_pickup[:3] == without[:3]
    assert with_pickup[3] == f"Где забирать: {PICK}" and with_pickup[4:] == without[3:]


# --- a resend, several receivers ------------------------------------------------------------------

def test_a_resend_by_the_organizer_carries_the_pickup_too(drawn):
    receiver = drawn.pairs()[1002]
    drawn.bot.always[receiver] = "forbidden"            # the receiver has not pressed /start yet
    sent(drawn, tracking=TRACK, pickup=PICK)
    drawn.bot.always.pop(receiver)
    drawn.bot.requests.clear()
    assert drawn.call("POST", "/api/admin/notify/resend", ADMIN, json={"kind": "gift_sent"}).status_code == 200
    assert drawn.bot.requests == [(receiver, gift_sent_text(drawn.settings, TRACK, PICK))]


def test_each_receiver_gets_only_their_own_pickup(drawn):
    pairs = drawn.pairs()
    sent(drawn, giver=1002, pickup="AAA-ящик-1")
    sent(drawn, giver=1003, pickup="BBB-ящик-2")
    sent(drawn, giver=1004)
    texts = {chat: text for chat, text in drawn.bot.requests}
    assert "AAA-ящик-1" in texts[pairs[1002]] and "BBB-ящик-2" not in texts[pairs[1002]]
    assert "BBB-ящик-2" in texts[pairs[1003]] and "AAA-ящик-1" not in texts[pairs[1003]]
    assert "Где забирать" not in texts[pairs[1004]]
    assert drawn.get("/api/gift", pairs[1002]).json()["pickup"] == "AAA-ящик-1"
    assert drawn.get("/api/gift", pairs[1003]).json()["pickup"] == "BBB-ящик-2"
    assert drawn.get("/api/gift", pairs[1004]).json()["pickup"] is None


# --- who can see it ---------------------------------------------------------------------------------

def test_nobody_else_sees_it_through_the_api(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, tracking=TRACK, pickup=PICK)
    others = [u for u in (*NAMES, ADMIN) if u != 1002]
    assert receiver in others
    for user in others:
        for path in ("/api/state", "/api/me", "/api/giftee", "/api/admin/status"):
            assert "Ёлочка" not in drawn.get(path, user).text, (user, path)
        if user != receiver:
            assert "Ёлочка" not in drawn.get("/api/gift", user).text, user
    assert "Ёлочка" in drawn.get("/api/giftee", 1002).text                           # the giver's own screen
    assert "Ёлочка" in drawn.get("/api/gift", receiver).text                         # and the receiver's block


def test_a_bystander_gets_the_empty_answer_whatever_they_ask(drawn):
    receiver = drawn.pairs()[1002]
    bystander = next(u for u in NAMES if u not in (1002, receiver))
    sent(drawn, pickup=PICK)
    empty = {"sent": False, "sent_at": None, "tracking": None, "pickup": None}
    for key in ("tg_id", "id", "user", "receiver", "giver", "giftee", "pickup"):
        r = drawn.get("/api/gift", bystander, params={key: receiver})
        assert r.status_code == 200 and r.json() == empty
    assert drawn.get("/api/gift", 1002).json() == empty        # nobody has sent anything to the giver yet


def test_the_pickup_does_not_point_at_the_giver(drawn):
    pairs = drawn.pairs()
    sent(drawn, giver=1002, pickup=PICK)
    text = drawn.get("/api/gift", pairs[1002]).text
    assert "1002" not in text and NAMES[1002] not in text


def test_a_reset_clears_it_and_the_next_draw_starts_without_it(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, pickup=PICK)
    assert drawn.scalar("SELECT count(*) FROM draw WHERE pickup IS NOT NULL") == 1
    assert drawn.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True}).status_code == 200
    assert drawn.scalar("SELECT count(*) FROM draw") == 0
    drawn.draw()
    assert drawn.scalar("SELECT count(*) FROM draw WHERE pickup IS NOT NULL") == 0
    assert drawn.get("/api/giftee", 1002).json()["pickup"] is None
    assert drawn.get("/api/gift", receiver).json()["pickup"] is None

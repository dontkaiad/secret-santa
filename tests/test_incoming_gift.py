"""GET /api/gift: what a receiver may know about the gift coming to them, and nothing about who sends it."""
import pytest

from tests.support import ADMIN, NAMES
from tests.test_pinned_is_invisible import shape

KEYS = {"sent", "sent_at", "tracking", "pickup"}
NOTHING = {"sent": False, "sent_at": None, "tracking": None, "pickup": None}
TRACK = "RB123456789CN"
EVERYONE = (ADMIN, *NAMES)


def gift(w, user):
    r = w.get("/api/gift", user)
    assert r.status_code == 200, r.text
    return r.json()


def sent(w, giver, **body):
    r = w.call("POST", "/api/giftee/sent", giver, json=body)
    assert r.status_code == 200, r.text
    return r


@pytest.fixture()
def drawn(make_world):
    w = make_world()
    w.fill()
    w.draw()
    return w


def test_before_the_draw_everybody_gets_the_same_empty_answer(make_world):
    w = make_world()
    w.fill()
    assert [gift(w, u) for u in EVERYONE] == [NOTHING] * len(EVERYONE)


def test_after_the_draw_and_before_it_is_sent_the_answer_is_still_empty(drawn):
    assert [gift(drawn, u) for u in EVERYONE] == [NOTHING] * len(EVERYONE)


def test_the_receiver_sees_the_tracking_and_when_it_was_sent(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, 1002, tracking=TRACK)
    body = gift(drawn, receiver)
    assert set(body) == KEYS and body["sent"] is True and body["tracking"] == TRACK
    assert body["sent_at"].endswith("Z")
    assert body["sent_at"] == drawn.get("/api/giftee", 1002).json()["sent_at"]


def test_a_gift_sent_without_a_tracking_says_so_with_null(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, 1002)
    body = gift(drawn, receiver)
    assert body["sent"] is True and body["tracking"] is None and body["sent_at"]


def test_everybody_else_learns_nothing_about_someone_elses_gift(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, 1002, tracking=TRACK)
    for user in EVERYONE:
        if user == receiver:
            continue
        assert gift(drawn, user) == NOTHING, user
        assert TRACK not in drawn.get("/api/gift", user).text


def test_the_giver_does_not_get_the_receivers_data_through_it(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, 1002, tracking=TRACK)
    assert gift(drawn, 1002) == NOTHING                                       # nobody has sent anything to 1002
    body = drawn.get("/api/gift", 1002).text
    assert TRACK not in body and NAMES[receiver] not in body and str(receiver) not in body


def test_each_receiver_gets_only_their_own_gift(drawn):
    pairs = drawn.pairs()
    sent(drawn, 1002, tracking="AAA-1")
    sent(drawn, 1003, tracking="BBB-2")
    assert gift(drawn, pairs[1002])["tracking"] == "AAA-1"
    assert gift(drawn, pairs[1003])["tracking"] == "BBB-2"
    assert gift(drawn, pairs[1004]) == NOTHING


def test_the_answer_never_points_at_the_giver(drawn):
    pairs = drawn.pairs()
    for giver in (1002, 1003):
        sent(drawn, giver, tracking=f"T{giver}")
    for giver in (1002, 1003):
        r = drawn.get("/api/gift", pairs[giver])
        assert set(r.json()) == KEYS
        assert str(giver) not in r.text.replace("T" + str(giver), "")      # the id of the giver is nowhere
        assert NAMES[giver] not in r.text
        for word in ("giver", "from", "name", "card", "address", "assigned", "receiver"):
            assert word not in r.text.lower().replace("sent_at", ""), word


def test_there_is_nothing_to_steer_it_with(drawn):
    receiver = drawn.pairs()[1002]
    # Somebody who is neither the giver nor the receiver. The draw is random: a fixed id here would,
    # one time in four, be the receiver, who is rightly shown the tracking number.
    bystander = next(u for u in NAMES if u not in (1002, receiver))
    sent(drawn, 1002, tracking=TRACK)
    for key in ("tg_id", "id", "user", "receiver", "giver", "giftee"):
        r = drawn.get("/api/gift", bystander, params={key: receiver})
        assert r.status_code == 200 and r.json() == gift(drawn, bystander) and TRACK not in r.text
    for path in (f"/api/gift/{bystander}", f"/api/gift/{receiver}"):
        assert drawn.get(path, bystander).status_code in (404, 405)
    for method in ("POST", "PUT", "DELETE"):
        assert drawn.call(method, "/api/gift", 1002).status_code in (404, 405, 415)      # read-only: never a 200


def test_the_same_structure_for_every_receiver_including_the_pinned_one(make_world):
    """A pinned pair (SANTA_PINNED_PAIRS) must look like any other: same keys, same types, before and after."""
    w = make_world(pinned_pairs=[(1002, 1001)])                              # 1002 gives to 1001
    w.fill()
    w.draw()
    assert w.pairs()[1002] == 1001
    before = {u: shape(gift(w, u)) for u in EVERYONE}
    assert len({repr(v) for v in before.values()}) == 1
    for giver in (1002, 1003, 1004):
        sent(w, giver, tracking=f"T-{giver}", pickup=f"P-{giver}")
    receivers = {w.pairs()[g] for g in (1002, 1003, 1004)}
    pinned = shape(gift(w, 1001))
    for user in receivers:
        assert shape(gift(w, user)) == pinned == {"sent": "bool", "sent_at": "str", "tracking": "str", "pickup": "str"}
    for user in set(EVERYONE) - receivers:
        assert shape(gift(w, user)) == shape(NOTHING) == before[user]


def test_a_reset_takes_it_away(drawn):
    receiver = drawn.pairs()[1002]
    sent(drawn, 1002, tracking=TRACK)
    assert drawn.call("POST", "/api/admin/reset", ADMIN, json={"confirm": True}).status_code == 200
    assert gift(drawn, receiver) == NOTHING
    drawn.draw()
    assert [gift(drawn, u) for u in EVERYONE] == [NOTHING] * len(EVERYONE)


def test_an_xss_tracking_comes_back_as_a_json_string_and_nothing_else(drawn):
    evil = "<img src=x onerror=alert(1)>"
    receiver = drawn.pairs()[1002]
    sent(drawn, 1002, tracking=evil)
    r = drawn.get("/api/gift", receiver)
    assert r.json()["tracking"] == evil and r.headers["content-type"].startswith("application/json")

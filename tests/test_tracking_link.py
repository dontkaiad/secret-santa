"""The "проверить посылку" line of the gift-sent message: one template, the number only percent-encoded."""
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from app.config import Settings
from app.notify import TRACK_URL_TEMPLATE, gift_sent_text, tracking_url
from tests.support import NAMES, SITE

HOSTILE = [
    "javascript:alert(1)", "JaVaScRiPt:alert(document.cookie)", "data:text/html,<script>1</script>",
    "AB 12 CD", "Трек№ёЯ-1", "a#b", "a?b=c", "a&b=c&d", "a#b?c&d e", "a%20b", "//evil.test/x",
    "https://evil.test/x", "\\\\evil.test", "../../x", '"><a href=//evil.test>', "a'b", "😀", "x/y",
]
SETTINGS = Settings(site_url=SITE, event_name="Зимний обмен")


def link_of(text):
    lines = text.split("\n")
    assert lines[2].startswith("Проверить посылку: ")
    return lines[2][len("Проверить посылку: "):]


def test_the_template_is_the_one_the_frontend_uses():
    source = Path(__file__).resolve().parent.parent / "frontend" / "src" / "trackingLink.js"
    assert re.search(r"TRACK_URL_TEMPLATE = '([^']+)'", source.read_text()).group(1) == TRACK_URL_TEMPLATE
    assert TRACK_URL_TEMPLATE == "https://t.17track.net/ru#nums="


def test_the_message_with_a_tracking_has_the_number_and_a_link_on_the_next_lines():
    text = gift_sent_text(SETTINGS, "RB123456789CN")
    assert text.split("\n") == [
        "🎁 Твой тайный санта отправил тебе подарок. Жди посылку!",
        "Трек-номер: RB123456789CN",
        "Проверить посылку: https://t.17track.net/ru#nums=RB123456789CN",
        SITE,
    ]


def test_the_message_without_a_tracking_is_what_it_always_was():
    expected = f"🎁 Твой тайный санта отправил тебе подарок. Жди посылку!\n{SITE}"
    for none in (None, ""):
        assert gift_sent_text(SETTINGS, none) == expected
    assert gift_sent_text(SETTINGS) == expected
    assert "17track" not in expected and "Трек" not in expected and "посылку:" not in expected


@pytest.mark.parametrize("value", HOSTILE)
def test_a_hostile_number_cannot_change_where_the_link_goes(value):
    text = gift_sent_text(SETTINGS, value)
    assert f"Трек-номер: {value}" in text                                      # shown as typed
    link = link_of(text)
    assert link == tracking_url(value)
    parts = urlsplit(link)
    assert (parts.scheme, parts.netloc, parts.path, parts.query) == ("https", "t.17track.net", "/ru", "")
    assert parts.username is None and parts.password is None
    assert parts.fragment.startswith("nums=")
    nums = parts.fragment[len("nums="):]
    assert re.fullmatch(r"[A-Za-z0-9_.~%-]*", nums)                              # no raw # ? & space quote slash colon
    assert unquote(nums) == value
    assert link.count("#") == 1 and " " not in link and "\n" not in link
    assert link.startswith("https://t.17track.net/ru#nums=")


def test_the_giver_is_never_named():
    assert not any(name in gift_sent_text(SETTINGS, "X1") for name in NAMES.values())

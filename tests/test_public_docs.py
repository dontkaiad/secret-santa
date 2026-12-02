"""The public documents say only what is meant to be public."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]

PINNED_SENTENCE = "an optional setting for pinned pairs, set only through the server's environment"


def test_the_documents_exist():
    assert (ROOT / "README.md").is_file() and (ROOT / "docs" / "DEPLOY.md").is_file()


def test_the_pinned_pairs_setting_is_named_only_as_an_optional_server_setting():
    mentions = [(p.name, line) for p in DOCS for line in p.read_text(encoding="utf-8").splitlines()
                if "SANTA_PINNED_PAIRS" in line]
    assert mentions, "the setting should still be named once, so that nobody wonders what it is"
    for name, line in mentions:
        assert PINNED_SENTENCE in line, f"{name}: {line!r}"


def test_no_real_domain_or_address_in_the_public_documents():
    text = "\n".join(p.read_text(encoding="utf-8") for p in DOCS)
    domains = {d.lower() for d in re.findall(r"https?://([A-Za-z0-9.-]+)", text)}
    allowed = {"github.com", "api.telegram.org", "t.17track.net", "localhost", "127.0.0.1"}
    placeholders = {d for d in domains if d.endswith(".")}          # "login.<domain>" is cut at the "<"
    assert domains - allowed - placeholders == set()
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", text.replace("127.0.0.1", ""))      # no IP address

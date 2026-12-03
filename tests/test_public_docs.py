"""The public documents say only what is meant to be public."""
import re
from pathlib import Path

from app.auth import heylark

ROOT = Path(__file__).resolve().parent.parent
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]


def test_the_documents_exist():
    assert (ROOT / "README.md").is_file() and (ROOT / "docs" / "DEPLOY.md").is_file()


def test_the_public_documents_and_the_example_settings_do_not_mention_pinned_pairs():
    """The setting still exists in the code; it is simply not advertised in what a visitor reads first."""
    for path in [*DOCS, ROOT / ".env.example"]:
        text = path.read_text(encoding="utf-8")
        assert "SANTA_PINNED" not in text, path.name
        assert not re.search(r"pre-?assigned|pinned\s+(pair|giver|receiver)|fixed pair", text, re.I), path.name


def test_no_real_domain_or_address_in_the_public_documents():
    text = "\n".join(p.read_text(encoding="utf-8") for p in DOCS)
    domains = {d.lower() for d in re.findall(r"https?://([A-Za-z0-9.-]+)", text)}
    allowed = {"github.com", "api.telegram.org", "t.17track.net", "localhost", "127.0.0.1"}
    placeholders = {d for d in domains if d.endswith(".")}          # "login.<domain>" is cut at the "<"
    assert domains - allowed - placeholders == set()
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", text.replace("127.0.0.1", ""))      # no IP address


def test_the_only_production_host_named_is_the_apps_own():
    text = "\n".join(p.read_text(encoding="utf-8") for p in DOCS)
    hosts = {h.lower() for h in re.findall(r"(?:[A-Za-z0-9-]+\.)*heylark\.dev", text, re.I)}
    assert hosts <= {"santa.heylark.dev"}, hosts


def test_the_readme_tells_a_login_service_exactly_what_the_code_expects():
    """Whoever writes their own login service works from the README: it must not drift from the adapter."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    days = heylark.SESSION_MAX_AGE_SECONDS // 86400
    for part in (heylark.SESSION_COOKIE, heylark._SESSION_SALT, "URLSafeTimedSerializer", '"tg_id"',
                 f"older than {days} days", "?next="):
        assert part in readme, part

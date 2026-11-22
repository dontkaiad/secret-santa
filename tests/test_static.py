import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.support import NAMES, SITE, Clock, FakeAdapter


@pytest.fixture()
def client(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>shell</title>")
    (tmp_path / "assets" / "app.js").write_text("console.log('x')")
    (tmp_path.parent / "outside-secret.txt").write_text("TOP-SECRET")
    app = create_app(Settings(site_url=SITE, static_dir=str(tmp_path), notify_bot_token="x",
                              profiles_lock_at=None), FakeAdapter(NAMES), lambda: None, Clock())
    return TestClient(app, base_url=SITE)


def test_root_and_client_side_routes_get_the_shell(client):
    for path in ("/", "/card", "/anything/deep/link"):
        r = client.get(path)
        assert r.status_code == 200 and "shell" in r.text


@pytest.mark.parametrize("name,expected", [
    ("a.woff2", "font/woff2"), ("a.woff", "font/woff"), ("a.js", "text/javascript"),
    ("a.css", "text/css"), ("a.svg", "image/svg+xml"),
])
def test_web_assets_get_the_right_content_type(tmp_path, name, expected):
    (tmp_path / "index.html").write_text("<!doctype html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / name).write_bytes(b"x")
    app = create_app(Settings(site_url=SITE, static_dir=str(tmp_path), notify_bot_token="x",
                              profiles_lock_at=None), FakeAdapter(NAMES), lambda: None, Clock())
    r = TestClient(app).get(f"/assets/{name}")
    assert r.headers["content-type"].split(";")[0] == expected


def test_assets_are_served_as_files(client):
    r = client.get("/assets/app.js")
    assert r.status_code == 200 and "console.log" in r.text


@pytest.mark.parametrize("path", ["/api", "/api/", "/api/nope", "/api/admin/nope"])
def test_unknown_api_paths_are_json_404_not_the_shell(client, path):
    r = client.get(path)
    assert r.status_code == 404 and r.json() == {"error": "not_found"}


def test_health_is_not_swallowed(client):
    assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/../outside-secret.txt", "/%2e%2e/outside-secret.txt",
                                  "/assets/../../outside-secret.txt", "/..%2foutside-secret.txt"])
def test_no_path_traversal(client, path):
    assert "TOP-SECRET" not in client.get(path).text


def test_pages_carry_a_strict_csp_and_no_third_parties(client):
    h = client.get("/").headers
    csp = h["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert "http" not in csp and "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert h["x-content-type-options"] == "nosniff" and h["referrer-policy"] == "same-origin"


def test_api_responses_stay_no_store_and_nosniff(client):
    r = client.get("/api/state")
    assert r.status_code == 401
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"


def test_no_frontend_dir_means_no_catch_all(tmp_path):
    app = create_app(Settings(site_url=SITE, static_dir=str(tmp_path / "missing"),
                              notify_bot_token="x", profiles_lock_at=None),
                     FakeAdapter(NAMES), lambda: None, Clock())
    assert TestClient(app).get("/").status_code == 404


def test_favicon_is_self_contained_and_linked_from_the_shell():
    """The icon ships from our own origin (CSP default-src 'self'): no external
    references, no scripts, and the page actually links the files that exist."""
    from pathlib import Path
    front = Path(__file__).resolve().parent.parent / "frontend"
    svg = (front / "public" / "favicon.svg").read_text()
    for forbidden in ("http://", "https://", "<script", "onload", "xlink:href"):
        assert forbidden not in svg.replace('xmlns="http://www.w3.org/2000/svg"', "")
    html = (front / "index.html").read_text()
    for href in ("/favicon.svg", "/favicon-32.png", "/apple-touch-icon.png"):
        assert f'href="{href}"' in html
        assert (front / "public" / href.lstrip("/")).is_file()


def test_the_csp_is_exactly_this_and_does_not_name_the_tracking_site():
    """Links to a parcel tracker open only on a click and need no CSP change."""
    from app.static import CSP
    assert CSP == ("default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
                   "form-action 'self'; frame-ancestors 'none'")
    assert "17track" not in CSP

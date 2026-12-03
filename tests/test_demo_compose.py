"""docker-compose.demo.yml runs the header-trusting "dev" adapter, so it must stay on this machine."""
from pathlib import Path

import yaml

from scripts.demo_seed import ADMIN_ID, DEMO_IDS

ROOT = Path(__file__).resolve().parent.parent
DEMO = yaml.safe_load((ROOT / "docker-compose.demo.yml").read_text())
SERVICES = DEMO["services"]


def test_the_demo_is_its_own_project_so_it_cannot_touch_a_real_install():
    assert DEMO["name"] == "santa-demo"
    assert "env_file" not in str(DEMO) and "volumes" not in str(DEMO)


def test_only_the_web_page_is_published_and_only_on_localhost():
    published = {name: s["ports"] for name, s in SERVICES.items() if s.get("ports")}
    assert list(published) == ["web"]
    assert all(p.startswith("127.0.0.1:") for p in published["web"])


def test_the_demo_roster_is_the_seeded_one():
    env = SERVICES["santa"]["environment"]
    assert env["DEV_PARTICIPANTS"] == ",".join(map(str, DEMO_IDS)) and env["ADMIN_TG_IDS"] == str(ADMIN_ID)
    assert "NOTIFY_BOT_TOKEN" not in env and not any(k.startswith("TG_LOG") for k in env)


def test_no_other_compose_file_switches_the_dev_adapter_on():
    for path in ROOT.glob("docker-compose*.yml"):
        if path.name != "docker-compose.demo.yml":
            assert "ALLOW_DEV_AUTH" not in path.read_text(), path.name

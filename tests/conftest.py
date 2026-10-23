import os

import pytest

from app import db
from tests.support import DSN, World


@pytest.fixture(autouse=True)
def no_real_alerts(monkeypatch):
    """A developer's own TG_LOG_* must never make a test message the ops chat."""
    for name in ("TG_LOG_BOT_TOKEN", "TG_LOG_CHAT_ID", "TG_LOG_THREAD_SANTA"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture()
def make_world():
    if not DSN:
        pytest.skip("TEST_DATABASE_URL is not set")
    worlds = []

    def factory(notify=False, **overrides):
        c = db.connect(DSN)
        try:
            c.execute("DROP SCHEMA public CASCADE")
            c.execute("CREATE SCHEMA public")
            c.commit()
            db.migrate(c)
        finally:
            c.close()
        w = World(notify=notify, **overrides)
        worlds.append(w)
        return w

    yield factory
    for w in worlds:
        w.close()


@pytest.fixture()
def world(make_world):
    return make_world()



from scripts.list_participants import collect
from tests.support import DSN, NAMES, FakeAdapter
from app import db


def test_lists_names_and_readiness_only(world):
    world.fill(1002)
    rows = collect(FakeAdapter(NAMES), lambda: db.connect(DSN))
    assert rows == [("Анна", False), ("Борис", True), ("Вера", False), ("Глеб", False), ("Дина", False)]

from datetime import datetime, timedelta, timezone

from app import phases

LOCK = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
BEFORE = LOCK - timedelta(seconds=1)
AFTER = LOCK + timedelta(seconds=1)


def test_phase_collecting_before_lock():
    assert phases.current_phase(BEFORE, LOCK, False) == phases.COLLECTING


def test_phase_locked_from_the_lock_moment():
    assert phases.current_phase(LOCK, LOCK, False) == phases.LOCKED
    assert phases.current_phase(AFTER, LOCK, False) == phases.LOCKED


def test_phase_drawn_wins():
    assert phases.current_phase(AFTER, LOCK, True) == phases.DRAWN
    assert phases.current_phase(BEFORE, LOCK, True) == phases.DRAWN


def test_no_lock_means_collecting_until_draw():
    assert phases.current_phase(AFTER, None, False) == phases.COLLECTING
    assert phases.current_phase(AFTER, None, True) == phases.DRAWN


def test_profiles_locked():
    assert phases.profiles_locked(BEFORE, LOCK) is False
    assert phases.profiles_locked(LOCK, LOCK) is True
    assert phases.profiles_locked(AFTER, None) is False


def test_draw_forbidden_before_lock_even_for_admin():
    assert phases.can_run_draw(BEFORE, LOCK, False) is False


def test_draw_allowed_after_lock_once():
    assert phases.can_run_draw(AFTER, LOCK, False) is True
    assert phases.can_run_draw(AFTER, LOCK, True) is False


def test_draw_allowed_any_time_without_lock_but_still_once():
    assert phases.can_run_draw(BEFORE, None, False) is True
    assert phases.can_run_draw(BEFORE, None, True) is False

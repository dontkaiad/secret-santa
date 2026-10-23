import itertools
import random

import pytest

from app.draw import (
    INVALID_PINNED, MIN_PARTICIPANTS, NO_SOLUTION, NOT_ENOUGH_PARTICIPANTS, DrawError, make_pairs,
)
import app.draw as draw_module

ROSTER = [1001, 1002, 1003, 1004, 1005]


def assert_valid(pairs, roster):
    assert all(g != r for g, r in pairs), "someone gives to themselves"
    given = dict(pairs)
    assert all(given[r] != g for g, r in pairs), "two people give to each other"
    assert sorted(g for g, _ in pairs) == sorted(roster), "every giver exactly once"
    assert sorted(r for _, r in pairs) == sorted(roster), "every receiver exactly once"


@pytest.mark.parametrize("n", range(3, 9))
def test_valid_derangement_for_many_runs(n):
    roster = list(range(2001, 2001 + n))
    for _ in range(300):
        assert_valid(make_pairs(roster), roster)


def test_uses_system_random_by_default():
    assert isinstance(draw_module._system_rng, random.SystemRandom)


def test_injected_rng_makes_it_reproducible():
    a = make_pairs(ROSTER, rng=random.Random(7))
    b = make_pairs(ROSTER, rng=random.Random(7))
    assert a == b


def test_pairs_sorted_by_giver():
    pairs = make_pairs(ROSTER)
    assert [g for g, _ in pairs] == sorted(ROSTER)


def test_pinned_pairs_are_kept():
    for _ in range(300):
        pairs = make_pairs(ROSTER, [(1001, 1002), (1003, 1001)])
        assert_valid(pairs, ROSTER)
        assert (1001, 1002) in pairs and (1003, 1001) in pairs


def test_pinned_with_three_people():
    for _ in range(100):
        pairs = make_pairs([1001, 1002, 1003], [(1001, 1002)])
        assert_valid(pairs, [1001, 1002, 1003])
        assert (1001, 1002) in pairs


def test_fully_pinned_roster():
    pinned = [(1001, 1002), (1002, 1003), (1003, 1001)]
    assert make_pairs([1001, 1002, 1003], pinned) == pinned


def test_remaining_two_that_would_have_to_swap_is_no_solution():
    # 1003 -> 1004 -> 1005 -> 1003 is pinned; 1001 and 1002 could only swap with each other.
    with pytest.raises(DrawError) as exc:
        make_pairs([1001, 1002, 1003, 1004, 1005], [(1003, 1004), (1004, 1005), (1005, 1003)])
    assert exc.value.code == NO_SOLUTION


def test_single_leftover_who_would_gift_themselves_is_no_solution():
    # A 3-cycle is pinned; the fourth person can only be matched with themselves.
    pinned = [(1001, 1002), (1002, 1003), (1003, 1001)]
    with pytest.raises(DrawError) as exc:
        make_pairs([1001, 1002, 1003, 1004], pinned)
    assert exc.value.code == NO_SOLUTION


def test_single_leftover_with_someone_else_to_receive_is_fine():
    # 1004 is the only giver left; the only receiver left is 1001, not 1004.
    pairs = make_pairs([1001, 1002, 1003, 1004], [(1001, 1002), (1002, 1003), (1003, 1004)])
    assert (1004, 1001) in pairs


@pytest.mark.parametrize("n", [0, 1, 2])
def test_too_few_participants(n):
    assert MIN_PARTICIPANTS == 3
    with pytest.raises(DrawError) as exc:
        make_pairs(range(1001, 1001 + n))
    assert exc.value.code == NOT_ENOUGH_PARTICIPANTS


def test_duplicate_ids_do_not_inflate_the_roster():
    with pytest.raises(DrawError) as exc:
        make_pairs([1001, 1001, 1002])
    assert exc.value.code == NOT_ENOUGH_PARTICIPANTS


@pytest.mark.parametrize("pinned", [
    [(1001, 9999)],                    # receiver outside the roster
    [(9999, 1001)],                    # giver outside the roster
    [(1001, 1001)],                    # self
    [(1001, 1002), (1001, 1003)],      # same giver twice
    [(1001, 1003), (1002, 1003)],      # same receiver twice
    [(1001, 1002), (1002, 1001)],      # two pins that give to each other
])
def test_invalid_pinned(pinned):
    with pytest.raises(DrawError) as exc:
        make_pairs(ROSTER, pinned)
    assert exc.value.code == INVALID_PINNED


@pytest.mark.parametrize("pinned,roster", [
    ([(1001, 9999)], ROSTER),
    ([(1001, 1002), (1002, 1001)], [1001, 1002]),
    ([(1001, 1002), (1002, 1001)], [1001, 1002, 1003]),         # a swap pinned by hand
])
def test_errors_never_contain_ids(pinned, roster):
    with pytest.raises(DrawError) as exc:
        make_pairs(roster, pinned)
    text = f"{exc.value} {exc.value!r} {exc.value.args}"
    assert not any(str(i) in text for i in (1001, 1002, 9999))


def test_distribution_is_not_degenerate():
    seen = set()
    for _ in range(1000):
        seen.update(make_pairs(ROSTER))
    expected = set(itertools.permutations(ROSTER, 2))
    assert seen == expected, "some giver never got some receiver in 1000 runs"


def test_distribution_roughly_uniform():
    counts = {}
    runs = 4000
    for _ in range(runs):
        for pair in make_pairs(ROSTER):
            counts[pair] = counts.get(pair, 0) + 1
    expected = runs / (len(ROSTER) - 1)  # each giver has 4 equally likely receivers
    for pair, c in counts.items():
        assert 0.8 * expected < c < 1.2 * expected, pair

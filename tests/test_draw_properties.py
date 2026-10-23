"""The draw is a permutation without fixed points and without swaps: everybody gives to exactly
one person and receives from exactly one, nobody gives to themselves, and if A gives to B then B
does not give to A. Checked on many random runs, for every size from 3 to 30, with and without
pinned pairs, and on the impossible configurations."""
import itertools
import random

import pytest

from app.draw import (
    INVALID_PINNED, NO_SOLUTION, NOT_ENOUGH_PARTICIPANTS, DrawError, make_pairs,
)

RUNS = 2000
SIZES = range(3, 31)


def roster_of(n, rng):
    """n distinct ids that look like Telegram ids, in a random order (so nothing can rely on 1..n)."""
    ids = rng.sample(range(10 ** 8, 10 ** 10), n)
    rng.shuffle(ids)
    return ids


def assert_one_to_one(pairs, roster):
    n = len(roster)
    givers = [g for g, _ in pairs]
    receivers = [r for _, r in pairs]
    assert len(pairs) == n
    assert set(givers) == set(roster) and set(receivers) == set(roster)
    assert len(set(givers)) == n, "somebody gives twice or nobody gives"
    assert len(set(receivers)) == n, "somebody receives from two Santas, or from none"
    assert all(g != r for g, r in pairs), "somebody gives to themselves"
    given = dict(pairs)
    assert all(given[r] != g for g, r in pairs), "two people give to each other"


@pytest.mark.parametrize("n", SIZES)
def test_every_run_is_a_one_to_one_draw_without_self_gifts(n):
    rng = random.Random(1000 + n)
    for _ in range(RUNS):
        roster = roster_of(n, rng)
        assert_one_to_one(make_pairs(roster, rng=rng), roster)


@pytest.mark.parametrize("n", SIZES)
def test_with_one_pinned_pair_it_is_present_and_the_rest_follows_the_same_rules(n):
    rng = random.Random(2000 + n)
    for _ in range(RUNS):
        roster = roster_of(n, rng)
        giver, receiver = rng.sample(roster, 2)
        pairs = make_pairs(roster, [(giver, receiver)], rng=rng)
        assert (giver, receiver) in pairs
        assert_one_to_one(pairs, roster)


@pytest.mark.parametrize("n", [n for n in SIZES if n >= 4])
def test_with_several_pinned_pairs_all_are_present(n):
    rng = random.Random(3000 + n)
    for _ in range(RUNS // 4):
        roster = roster_of(n, rng)
        k = rng.randint(2, n // 2)
        givers = rng.sample(roster, k)
        receivers = rng.sample(roster, k)
        pinned = list(zip(givers, receivers))
        if any(g == r for g, r in pinned):
            continue                                    # not a legal pin, covered by the error tests
        try:
            pairs = make_pairs(roster, pinned, rng=rng)
        except DrawError as e:
            # honest failures only: two pins that give to each other, or leftovers that could only
            # gift themselves or swap
            assert e.code in (INVALID_PINNED, NO_SOLUTION)
            continue
        assert set(pinned) <= set(pairs)
        assert_one_to_one(pairs, roster)


def test_the_default_random_source_gives_the_same_guarantees():
    roster = roster_of(12, random.Random(5))
    for _ in range(RUNS):
        assert_one_to_one(make_pairs(roster), roster)


# --- the smallest rosters, completely --------------------------------------------------------

def valid_draws(roster):
    """Every permutation with no fixed point and no swap, found by brute force."""
    out = set()
    for p in itertools.permutations(roster):
        pairs = tuple(zip(roster, p))
        given = dict(pairs)
        if all(g != r and given[r] != g for g, r in pairs):
            out.add(pairs)
    return out


@pytest.mark.parametrize("n,expected", [(3, 2), (4, 6)])
def test_every_valid_draw_can_happen_and_nothing_else(n, expected):
    roster = list(range(100, 100 + n))
    rng = random.Random(n)
    seen = {tuple(make_pairs(roster, rng=rng)) for _ in range(RUNS)}
    assert seen == valid_draws(roster) and len(seen) == expected      # the 3-cycles, and on four people the 4-cycles


@pytest.mark.parametrize("n", [3, 4])
def test_every_single_pinned_pair_works_on_the_minimum_sizes(n):
    roster = list(range(100, 100 + n))
    rng = random.Random(n)
    for giver, receiver in itertools.permutations(roster, 2):
        seen = set()
        for _ in range(300):
            pairs = make_pairs(roster, [(giver, receiver)], rng=rng)
            assert (giver, receiver) in pairs
            assert_one_to_one(pairs, roster)
            seen.add(tuple(pairs))
        assert seen == {d for d in valid_draws(roster) if (giver, receiver) in d}   # all of them, and only those


def test_two_pairs_on_three_people_leave_exactly_one_way_to_finish():
    a, b, c = 11, 22, 33
    for _ in range(50):
        assert make_pairs([a, b, c], [(a, b), (b, c)]) == [(a, b), (b, c), (c, a)]


def test_two_pairs_on_four_people_leave_exactly_one_way_to_finish():
    # 1->2 and 3->4 are pinned. 2->1 would be a swap, so the only completion is 2->3, 4->1.
    for _ in range(100):
        assert make_pairs([1, 2, 3, 4], [(1, 2), (3, 4)]) == [(1, 2), (2, 3), (3, 4), (4, 1)]


def test_two_pins_that_give_to_each_other_are_refused_on_the_spot():
    for roster in ([1, 2, 3], [1, 2, 3, 4], list(range(1, 31))):
        with pytest.raises(DrawError) as e:
            make_pairs(roster, [(1, 2), (2, 1)])
        assert e.value.code == INVALID_PINNED and "1" not in str(e.value)


def test_leftovers_that_could_only_swap_are_no_solution_not_a_wrong_draw():
    with pytest.raises(DrawError) as e:
        make_pairs([1, 2, 3, 4, 5], [(3, 4), (4, 5), (5, 3)])
    assert e.value.code == NO_SOLUTION


def test_a_pinned_pair_forbids_its_own_reverse_even_when_it_is_the_only_way_out():
    # 1->2 pinned, 3 people: the only completion is the cycle 1->2->3->1; the reverse 2->1 is never used.
    for _ in range(100):
        assert make_pairs([1, 2, 3], [(1, 2)]) == [(1, 2), (2, 3), (3, 1)]


class StuckRng(random.Random):
    """A shuffle that never shuffles: every random attempt fails, so only the fallback can answer."""
    def shuffle(self, x):
        pass


def test_when_every_random_attempt_fails_the_search_still_finishes_with_a_valid_draw():
    roster = list(range(1, 9))
    assert_one_to_one(make_pairs(roster, rng=StuckRng()), roster)
    assert_one_to_one(make_pairs(roster, [(1, 2)], rng=StuckRng()), roster)


def test_and_it_still_says_no_solution_when_there_is_none():
    with pytest.raises(DrawError) as e:
        make_pairs([1, 2, 3, 4, 5], [(3, 4), (4, 5), (5, 3)], rng=StuckRng())
    assert e.value.code == NO_SOLUTION


def test_the_search_is_bounded(monkeypatch):
    import app.draw as draw
    monkeypatch.setattr(draw, "_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(draw, "_SEARCH_BUDGET", 5)
    with pytest.raises(DrawError) as e:
        make_pairs(list(range(1, 31)), [(1, 2), (2, 3), (3, 1)], rng=StuckRng())   # a small budget is spent, then it stops
        raise AssertionError("expected the bounded search to give up")
    assert e.value.code == NO_SOLUTION


# --- impossible pins are refused, never answered with a wrong draw ----------------------------

@pytest.mark.parametrize("n", [3, 4, 10, 30])
@pytest.mark.parametrize("kind", ["self", "twice_a_giver", "twice_a_receiver", "unknown_receiver",
                                  "unknown_giver", "both_unknown", "pinned_twice_same_pair", "pinned_swap"])
def test_impossible_pinned_pairs_are_refused_with_a_clear_error(n, kind):
    roster = list(range(100, 100 + n))
    a, b, c = roster[0], roster[1], roster[2]
    ghost = 999_999_999
    pinned = {
        "self": [(a, a)],
        "twice_a_giver": [(a, b), (a, c)],
        "twice_a_receiver": [(a, c), (b, c)],
        "unknown_receiver": [(a, ghost)],
        "unknown_giver": [(ghost, a)],
        "both_unknown": [(ghost, ghost + 1)],
        "pinned_twice_same_pair": [(a, b), (a, b)],
        "pinned_swap": [(a, b), (b, a)],
    }[kind]
    with pytest.raises(DrawError) as e:
        make_pairs(roster, pinned)
    assert e.value.code == INVALID_PINNED
    assert str(e.value) == "the draw settings are invalid"
    for secret in (a, b, c, ghost):
        assert str(secret) not in str(e.value) and str(secret) not in repr(e.value)


@pytest.mark.parametrize("n", [0, 1, 2])
def test_too_few_people_is_refused(n):
    with pytest.raises(DrawError) as e:
        make_pairs(list(range(n)))
    assert e.value.code == NOT_ENOUGH_PARTICIPANTS


def test_a_roster_with_repeated_ids_counts_each_person_once():
    pairs = make_pairs([1, 2, 3, 3, 2, 1, 4])
    assert_one_to_one(pairs, [1, 2, 3, 4])

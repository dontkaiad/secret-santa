"""The draw is a permutation without fixed points: everybody gives to exactly one person and
receives from exactly one, nobody gives to themselves. Checked on many random runs, for every
size from 3 to 30, with and without pinned pairs, and on the impossible configurations."""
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
            assert e.code == NO_SOLUTION                # the only honest failure: one leftover who must gift themselves
            continue
        assert set(pinned) <= set(pairs)
        assert_one_to_one(pairs, roster)


def test_the_default_random_source_gives_the_same_guarantees():
    roster = roster_of(12, random.Random(5))
    for _ in range(RUNS):
        assert_one_to_one(make_pairs(roster), roster)


# --- the smallest rosters, completely --------------------------------------------------------

def derangements(roster):
    return {tuple(zip(roster, p)) for p in itertools.permutations(roster) if all(g != r for g, r in zip(roster, p))}


@pytest.mark.parametrize("n,expected", [(3, 2), (4, 9)])
def test_every_valid_draw_can_happen_and_nothing_else(n, expected):
    roster = list(range(100, 100 + n))
    rng = random.Random(n)
    seen = {tuple(make_pairs(roster, rng=rng)) for _ in range(RUNS)}
    assert seen == derangements(roster) and len(seen) == expected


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
        assert seen == {d for d in derangements(roster) if (giver, receiver) in d}   # all of them, and only those


def test_two_pairs_on_three_people_leave_exactly_one_way_to_finish():
    a, b, c = 11, 22, 33
    for _ in range(50):
        assert make_pairs([a, b, c], [(a, b), (b, c)]) == [(a, b), (b, c), (c, a)]


def test_two_pairs_on_four_people_complete_to_a_valid_draw():
    roster = [1, 2, 3, 4]
    rng = random.Random(7)
    for _ in range(RUNS):
        pairs = make_pairs(roster, [(1, 2), (3, 4)], rng=rng)
        assert {(1, 2), (3, 4)} <= set(pairs)
        assert_one_to_one(pairs, roster)


def test_a_swap_of_two_pinned_people_leaves_one_who_would_have_to_gift_themselves():
    with pytest.raises(DrawError) as e:
        make_pairs([1, 2, 3], [(1, 2), (2, 1)])
    assert e.value.code == NO_SOLUTION


# --- impossible pins are refused, never answered with a wrong draw ----------------------------

@pytest.mark.parametrize("n", [3, 4, 10, 30])
@pytest.mark.parametrize("kind", ["self", "twice_a_giver", "twice_a_receiver", "unknown_receiver",
                                  "unknown_giver", "both_unknown", "pinned_twice_same_pair"])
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
    }[kind]
    with pytest.raises(DrawError) as e:
        make_pairs(roster, pinned)
    assert e.value.code == INVALID_PINNED
    assert str(e.value) == "the pinned pairs configuration is invalid"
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

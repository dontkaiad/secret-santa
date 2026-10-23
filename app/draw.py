"""The draw itself: a pure function from a roster and pinned pairs to pairs.

No I/O, no logging. Pairs are the secret of the game, so nothing in this module
puts them into messages, exceptions or reprs.
"""
from __future__ import annotations

import random
from typing import Iterable, List, Optional, Sequence, Tuple

Pair = Tuple[int, int]

# Two people could only swap gifts, and each would know who gives to them. The same reason
# forbids a swap inside a bigger group: if A gives to B, B never gives to A.
MIN_PARTICIPANTS = 3

NOT_ENOUGH_PARTICIPANTS = "not_enough_participants"
INVALID_PINNED = "invalid_pinned"
NO_SOLUTION = "no_solution"
ALREADY_DONE = "already_done"
TOO_EARLY = "too_early"
INCOMPLETE_CARDS = "incomplete_cards"
WRITE_FAILED = "write_failed"
INVALID_RESULT = "invalid_result"

_MESSAGES = {
    NOT_ENOUGH_PARTICIPANTS: "not enough participants for a draw",
    INVALID_PINNED: "the draw settings are invalid",
    NO_SOLUTION: "the draw settings do not allow a draw",
    ALREADY_DONE: "the draw has already been run",
    TOO_EARLY: "the draw cannot run before the cards are locked",
    INCOMPLETE_CARDS: "some cards are not filled in",
    WRITE_FAILED: "the draw could not be saved; nothing was changed",
    INVALID_RESULT: "the draw produced an invalid result; nothing was changed",
}

# Rejection sampling: a random shuffle has no fixed point and no swap with probability about
# e^-1.5, so ~4-5 attempts on average. After _MAX_ATTEMPTS a randomized search takes over; it
# looks at every possibility (so "no solution" is a fact) and is bounded by _SEARCH_BUDGET steps.
_MAX_ATTEMPTS = 2_000
_SEARCH_BUDGET = 500_000

_system_rng = random.SystemRandom()


class DrawError(Exception):
    """A draw failure. `code` is machine-readable; the message is generic.

    `incomplete` (names of people with unfilled cards) is only set for
    INCOMPLETE_CARDS. Neither ever contains pairs or ids from the config.
    """

    def __init__(self, code: str, *, incomplete: Optional[Iterable[str]] = None):
        super().__init__(code)
        self.code = code
        self.incomplete: List[str] = list(incomplete or [])

    def __str__(self) -> str:
        return _MESSAGES.get(self.code, self.code)


def is_valid(pairs: Iterable[Pair]) -> bool:
    """No self-gift and no swap (A gives to B and B gives to A) among `pairs`."""
    given = dict(pairs)
    return all(g != r and given.get(r) != g for g, r in given.items())


def check_pairs(pairs: Sequence[Pair], roster: Iterable[int]) -> bool:
    """The whole contract: a one-to-one mapping of the roster onto itself, no self-gift, no swap."""
    roster = set(roster)
    givers = [g for g, _ in pairs]
    receivers = [r for _, r in pairs]
    return (
        len(pairs) == len(roster)
        and set(givers) == roster and len(set(givers)) == len(givers)
        and set(receivers) == roster and len(set(receivers)) == len(receivers)
        and is_valid(pairs)
    )


def _search(givers: Sequence[int], receivers: Sequence[int], fixed: dict,
            rng: random.Random) -> Optional[List[Pair]]:
    """Randomized backtracking: some valid completion, or None if there is none (or the budget ran out)."""
    chosen = dict(fixed)
    left = list(receivers)
    budget = [_SEARCH_BUDGET]

    def place(i: int) -> bool:
        if i == len(givers):
            return True
        g = givers[i]
        options = left[:]
        rng.shuffle(options)
        for r in options:
            budget[0] -= 1
            if budget[0] < 0:
                return False
            if r == g or chosen.get(r) == g:                 # a self-gift, or the reverse of a pair already made
                continue
            chosen[g] = r
            left.remove(r)
            if place(i + 1):
                return True
            left.append(r)
            del chosen[g]
        return False

    return sorted(chosen.items()) if place(0) else None


def make_pairs(
    participants: Iterable[int],
    pinned: Sequence[Pair] = (),
    rng: Optional[random.Random] = None,
) -> List[Pair]:
    """Return (giver, receiver) pairs, sorted by giver.

    Everybody gives to exactly one person and receives from exactly one, nobody gives to
    themselves, and nobody gives to someone who gives back to them. Pinned pairs are kept
    as given. The remaining givers (those without a pinned pair) are matched to the
    remaining receivers (those nobody is pinned to) uniformly at random among the valid
    matchings.

    Raises DrawError: NOT_ENOUGH_PARTICIPANTS, INVALID_PINNED or NO_SOLUTION.
    """
    rng = _system_rng if rng is None else rng
    roster = set(participants)
    if len(roster) < MIN_PARTICIPANTS:
        raise DrawError(NOT_ENOUGH_PARTICIPANTS)

    pinned = list(pinned)
    pinned_givers = {g for g, _ in pinned}
    pinned_receivers = {r for _, r in pinned}
    if (
        any(g == r for g, r in pinned)
        or len(pinned_givers) != len(pinned)
        or len(pinned_receivers) != len(pinned)
        or not (pinned_givers | pinned_receivers) <= roster
        or not is_valid(pinned)                                  # two pins that give to each other
    ):
        raise DrawError(INVALID_PINNED)

    givers = sorted(roster - pinned_givers)
    receivers = sorted(roster - pinned_receivers)
    fixed = dict(pinned)
    result: Optional[List[Pair]] = sorted(pinned) if not givers else None
    if givers:
        # With one left, that person is also the only receiver left: they would have to give to themselves.
        if len(givers) == 1 and givers == receivers:
            raise DrawError(NO_SOLUTION)
        for _ in range(_MAX_ATTEMPTS):
            shuffled = receivers[:]
            rng.shuffle(shuffled)
            candidate = list(pinned) + list(zip(givers, shuffled))
            if is_valid(candidate):
                result = sorted(candidate)
                break
        else:
            result = _search(givers, receivers, fixed, rng)
        if result is None:
            raise DrawError(NO_SOLUTION)
    return result

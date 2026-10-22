"""The draw itself: a pure function from a roster and pinned pairs to pairs.

No I/O, no logging. Pairs are the secret of the game, so nothing in this module
puts them into messages, exceptions or reprs.
"""
from __future__ import annotations

import random
from typing import Iterable, List, Optional, Sequence, Tuple

Pair = Tuple[int, int]

# Two people could only swap gifts, and each would know who gives to them.
MIN_PARTICIPANTS = 3

NOT_ENOUGH_PARTICIPANTS = "not_enough_participants"
INVALID_PINNED = "invalid_pinned"
NO_SOLUTION = "no_solution"
ALREADY_DONE = "already_done"
TOO_EARLY = "too_early"
INCOMPLETE_CARDS = "incomplete_cards"
WRITE_FAILED = "write_failed"

_MESSAGES = {
    NOT_ENOUGH_PARTICIPANTS: "not enough participants for a draw",
    INVALID_PINNED: "the pinned pairs configuration is invalid",
    NO_SOLUTION: "no valid draw exists for this roster and pinned pairs",
    ALREADY_DONE: "the draw has already been run",
    TOO_EARLY: "the draw cannot run before the cards are locked",
    INCOMPLETE_CARDS: "some cards are not filled in",
    WRITE_FAILED: "the draw could not be saved; nothing was changed",
}

# Rejection sampling needs ~2-3 attempts on average; this only bounds a bug.
_MAX_ATTEMPTS = 10_000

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


def make_pairs(
    participants: Iterable[int],
    pinned: Sequence[Pair] = (),
    rng: Optional[random.Random] = None,
) -> List[Pair]:
    """Return (giver, receiver) pairs, sorted by giver.

    Pinned pairs are kept as given. The remaining givers (those without a
    pinned pair) are matched to the remaining receivers (those nobody is
    pinned to) uniformly at random, with nobody giving to themselves.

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
    ):
        raise DrawError(INVALID_PINNED)

    givers = sorted(roster - pinned_givers)
    receivers = sorted(roster - pinned_receivers)
    pairs: List[Pair] = list(pinned)
    if givers:
        # With two or more left, a valid matching always exists (K(m,m) minus a
        # partial matching). With one left it exists unless that one person is
        # also the only receiver left: they would have to give to themselves.
        if len(givers) == 1 and givers == receivers:
            raise DrawError(NO_SOLUTION)
        for _ in range(_MAX_ATTEMPTS):
            shuffled = receivers[:]
            rng.shuffle(shuffled)
            if all(g != r for g, r in zip(givers, shuffled)):
                pairs.extend(zip(givers, shuffled))
                break
        else:
            raise DrawError(NO_SOLUTION)
    return sorted(pairs)

"""Which combinations can stop before they have seen every market.

A combination is compared, market by market, with a reference: the current settings at
first, then one of the best found. It is dropped only when even a generous reading of
what it has shown, its average difference plus 2.5 standard errors, is still below zero.
It is also dropped when it plays so rarely that it cannot reach the fewest markets asked.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import sqrt

SURE = 2.5  # standard errors
DIFFERENT = 20  # markets where the two must differ before they are compared
FEWEST = 30  # markets a combination has to play on the search part
LOOKS = (1 / 8, 1 / 4, 1 / 2)  # of the search markets seen at each look
FEWEST_MARKETS = 40  # seen before anything is judged
BLOCKS = 16
SPREAD = (0, 8, 4, 12, 2, 10, 6, 14)  # the order the blocks are seen in


@dataclass(slots=True)
class Diff:
    """What a combination made in each market, less what the reference made."""

    count: int = 0
    total: float = 0.0
    squares: float = 0.0
    different: int = 0

    def add(self, value: float) -> None:
        self.count += 1
        self.total += value
        self.squares += value * value
        self.different += abs(value) > 1e-9

    def merge(self, other: Diff) -> None:
        self.count += other.count
        self.total += other.total
        self.squares += other.squares
        self.different += other.different


def clearly_worse(diff: Diff) -> bool:
    if diff.different < DIFFERENT:
        return False
    mean = diff.total / diff.count
    variance = max(0.0, diff.squares - diff.count * mean * mean) / (diff.count - 1)
    return mean + SURE * sqrt(variance / diff.count) < 0


def cannot_reach(played: int, seen: int, markets: int, fewest: int = FEWEST) -> bool:
    if markets < fewest:
        return False
    most = played + 2 * sqrt(played) + 3  # a generous count for what it showed
    return most * markets / seen < fewest


def looks(markets: list[int]) -> list[list[int]]:
    """The markets added at each look. They are blocks spread over the whole period, so
    that one strange day does not decide."""
    count = len(markets)
    blocks = [markets[i * count // BLOCKS : (i + 1) * count // BLOCKS] for i in range(BLOCKS)]
    steps, taken, waiting = [], 0, []
    for share in LOOKS:
        total = round(share * BLOCKS)
        waiting += [start for block in SPREAD[taken:total] for start in blocks[block]]
        taken = total
        if count * share >= FEWEST_MARKETS:
            steps.append(sorted(waiting))
            waiting = []
    return steps

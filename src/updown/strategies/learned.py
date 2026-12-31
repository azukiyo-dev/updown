"""Small models learned once on recorded markets: the chance that Up wins, from the price
of Up now and some seconds ago.

Each one is a logistic regression: the mean, the spread and the weight of each number."""

from __future__ import annotations

from math import cos, exp, pi, sin
from typing import NamedTuple

from updown.strategies.pieces import History


class Model(NamedTuple):
    ago: tuple[int, ...]  # seconds back where it reads the price
    reads: str  # which list of numbers it takes
    mean: tuple[float, ...]
    spread: tuple[float, ...]
    weight: tuple[float, ...]
    base: float


SIZE = Model(
    (60, 120, 180, 240),
    "usual",
    (0.509074, 0.000422, 0.002619, -0.002403, 0.002308, 9.611741, 0.019349, -0.011422,
     0.004577, 0.010649, 0.010755),
    (0.344743, 0.147704, 0.145461, 0.18552, 0.177733, 13.815483, 0.706178, 0.707678, 0.99979,
     0.00918, 0.027457),
    (2.173718, 0.785498, -0.049691, 0.017621, -0.00572, 0.041483, -0.040241, -0.082764,
     0.472849, -0.030878, -0.079843),
    0.015847,
)  # fmt: skip
SHORT = Model(
    (60, 120, 180, 240),
    "short",
    (0.509401, 0.007446, 0.022948, 0.004398, -0.014173),
    (0.346052, 0.295366, 0.999737, 0.710336, 0.703707),
    (2.119796, -0.117559, 0.472878, -0.060573, -0.047119),
    0.031827,
)
WITH_COIN = Model(
    (60, 120, 180, 240),
    "coin",
    (0.509401, -0.000849, 0.003601, 8.1e-05, 0.003764, 9.479259, 0.004398, -0.014173, 0.195792,
     0.022948, 0.011026, 0.01104),
    (0.346052, 0.144871, 0.146468, 0.186042, 0.177749, 12.564389, 0.710336, 0.703707,
     16.179169, 0.999737, 0.011126, 0.018277),
    (2.233565, 0.898814, -0.085899, 0.011069, 0.010804, 0.074099, -0.100367, -0.084375,
     0.067594, 0.441374, -0.039951, -0.121073),
    0.029722,
)  # fmt: skip
# made for the last half minute
LATE = Model(
    (30, 60, 90, 150),
    "usual",
    (0.509041, 1.9e-05, 0.000317, 0.002868, -0.002503, 9.576756, 0.011799, -0.014847, 0.002368,
     0.009297, 0.010517),
    (0.417965, 0.178762, 0.229745, 0.145308, 0.185562, 13.77727, 0.707973, 0.705985, 0.9998,
     0.009708, 0.026655),
    (3.043382, -0.031703, -0.173389, -0.009324, 0.016732, 0.070509, -0.012341, -0.046567,
     0.40301, -0.009556, -0.18064),
    -0.017944,
)  # fmt: skip
CHOICES = (SIZE, SHORT, WITH_COIN)  # the choices of the setting `learned_model`


def chance_of_up(
    model: Model,
    asks: History,
    now: float,
    bid: float,
    ask: float,
    down: float,
    changes: int,
    quarter: int,
    lead: float = 0.0,
) -> float:
    """`bid`, `ask` and `asks` are those of Up, `down` is the asking price of Down,
    `quarter` the side of the coin in the quarter hour, `lead` its dollars past the price
    to beat."""
    past = [asks.ago(now - seconds) for seconds in model.ago]
    one, two, three, four = (ask if price is None else price for price in past)
    hour = int(now) // 3600 % 24
    clock = [sin(2 * pi * hour / 24), cos(2 * pi * hour / 24)]
    if model.reads == "short":
        numbers = [ask, ask - four, quarter, *clock]
    else:
        coin = [lead] if model.reads == "coin" else []
        moves = [ask, one - ask, ask - two, two - three, three - four]
        numbers = [*moves, changes, *clock, *coin, quarter, ask - bid, ask + down - 1]
    total = model.base
    for number, mean, spread, weight in zip(numbers, model.mean, model.spread, model.weight):
        total += (number - mean) / spread * weight
    return 1 / (1 + exp(-total))

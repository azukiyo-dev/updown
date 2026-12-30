"""The fair price of Up: the chance that the final average beats the price to beat.

The final average is made of 60 prices, one per second. In the last minute some of them
are already known, so only the rest is uncertain. The rest is estimated from the last
price and from how much the price usually moves in one second.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import erfc, sqrt
from statistics import NormalDist

from updown.market import Market
from updown.rules import AVERAGE, AVERAGE_LAG

HISTORY = 1000  # seconds of prices kept
BINANCE_LEAD = 3  # the oracle follows Binance about 3 seconds later
ARRIVAL = 1.5  # a price reaches us at most this long after its second, most of the time

_inverse = NormalDist().inv_cdf


def chance(z: float) -> float:
    return 0.5 * erfc(-z / sqrt(2))


def clip(z: float) -> float:
    return max(-8.0, min(8.0, z))


def soften(p: float, factor: float) -> float:
    """Bring a chance closer to one half. The model is too sure of itself: a factor of
    1.8 turns 97% into 85%."""
    if factor == 1:
        return p
    return chance(_inverse(min(max(p, 1e-6), 1 - 1e-6)) / factor)


@dataclass(slots=True)
class Fair:
    up: float  # chance that Up wins
    average: float  # the final average we expect
    distance: float  # how far it is from the price to beat, in basis points
    z: float  # the same distance, counted in usual moves
    known: int  # how many of the 60 prices are known
    noise: float  # how much the price moves in one second

    def of(self, side: str) -> float:
        return self.up if side == "up" else 1 - self.up


def spread_of(values: list[float]) -> float:
    if not values:
        return 0.0
    mean = sum(values) / len(values)
    return sqrt(sum((v - mean) ** 2 for v in values) / len(values))


class Prices:
    """The last minutes of one asset: the oracle that decides the result, and Binance."""

    def __init__(self):
        self.oracle: dict[int, float] = {}
        self.binance: dict[int, float] = {}
        self.binance_last: tuple[float, float] | None = None  # price, time
        self.official: dict[int, float] = {}  # averages published by Polymarket
        self._noise: dict[tuple, float] = {}
        self._base: tuple | None = None
        self._cut = 0

    def add_oracle(self, second: int, price: float) -> None:
        self.oracle[second] = price
        self._clean(second)

    def add_binance(self, time: float, price: float) -> None:
        self.binance[int(time)] = price
        if self.binance_last is None or time >= self.binance_last[1]:
            self.binance_last = (price, time)

    def add_average(self, second: int, price: float) -> None:
        self.official[second] = price

    def _clean(self, now: int) -> None:
        if now - self._cut < 120:
            return
        self._cut = now
        for prices in (self.oracle, self.binance, self.official):
            for second in [s for s in prices if s < now - HISTORY]:
                del prices[second]
        self._noise = {k: v for k, v in self._noise.items() if k[-1] > now - HISTORY}

    @staticmethod
    def near(prices: dict[int, float], second: int, back: int = 5) -> float | None:
        """The price at this second, or the last one just before."""
        for s in range(second, second - back - 1, -1):
            if s in prices:
                return prices[s]
        return None

    def average_at(self, second: int) -> float | None:
        """The average used for a result: the official one, or the same sum done here."""
        if second in self.official:
            return self.official[second]
        first = second - AVERAGE - AVERAGE_LAG + 1
        values = self._filled(first, second - AVERAGE_LAG)
        have = sum(s in self.oracle for s in range(first, second - AVERAGE_LAG + 1))
        return sum(values) / len(values) if len(values) == AVERAGE and have >= 50 else None

    def _filled(self, first: int, last: int) -> list[float]:
        """One price per second. A missing one is replaced by the one before."""
        price = self.near(self.oracle, first)
        values = []
        for second in range(first, last + 1):
            price = self.oracle.get(second, price)
            if price is not None:
                values.append(price)
        return values

    def move(self, seconds: float, now: float) -> float | None:
        """How much Binance moved, in basis points."""
        new = self.near(self.binance, int(now - 1.25))
        old = self.near(self.binance, int(now - seconds - 1.25))
        return (new / old - 1) * 1e4 if new and old else None

    def step_move(self, seconds: int, now: float) -> float | None:
        """The usual move of Binance in one second, in basis points."""
        last = int(now - 1.25)
        values = [self.near(self.binance, s, 2) for s in range(last - seconds, last + 1)]
        moves = sorted(abs(b / a - 1) for a, b in zip(values, values[1:]) if a and b)
        return moves[len(moves) // 2] * 1e4 if len(moves) >= seconds // 2 else None

    def _step_noise(self, first: int, last: int) -> float | None:
        key = (first, last)
        if key not in self._noise:
            values = [self.oracle[s] for s in range(first, last + 1) if s in self.oracle]
            if len(values) < 100:
                return None
            self._noise[key] = spread_of([b - a for a, b in zip(values, values[1:])])
        return self._noise[key]

    def _slow_noise(self, now: int) -> float | None:
        """The same, measured on moves of 30 seconds over the last 15 minutes."""
        key = ("slow", now)
        if key not in self._noise:
            values = self._filled(now - 900, now)
            if len(values) < 720:
                return None
            self._noise[key] = spread_of([b - a for a, b in zip(values, values[30:])]) / sqrt(30)
        return self._noise[key]

    def _binance_gap(self, last: int, now: float) -> tuple[float, float] | None:
        """The usual gap between Binance and the oracle, and the last Binance price."""
        if self.binance_last is None or now - self.binance_last[1] > 3:
            return None
        if self._base is None or self._base[0] != last:
            gaps = []
            for second in range(last - AVERAGE, last + 1):
                price = self.near(self.binance, second)
                if price is not None and second in self.oracle:
                    gaps.append(price - self.oracle[second])
            self._base = (last, sum(gaps) / len(gaps) if len(gaps) >= 30 else None)
        return None if self._base[1] is None else (self._base[1], self.binance_last[0])

    def fair(self, market: Market, now: float, lead: float = 0.45) -> Fair | None:
        """`lead` is how much of the gap between Binance and the oracle we expect the
        oracle to catch up."""
        if market.strike is None:
            return None
        if int(now - ARRIVAL) < market.end - AVERAGE - AVERAGE_LAG + 1:
            return self._early(market, now, lead)
        return self._last_minute(market, now, lead)

    def _last_minute(self, market: Market, now: float, lead: float) -> Fair | None:
        end, strike = market.end, market.strike
        first, final = end - AVERAGE - AVERAGE_LAG + 1, end - AVERAGE_LAG
        last = min(final, int(now - ARRIVAL))
        while last < final and last + 1 in self.oracle:
            last += 1
        noise = self._step_noise(end - 300, first - 1)
        known = self._filled(first, last)
        if noise is None or not known:
            return None
        total, left, price = sum(known), AVERAGE - len(known), known[-1]
        gap = self._binance_gap(last, now) if lead else None
        if gap is None:
            total += left * price
        else:
            usual, binance = gap
            for step in range(1, left + 1):
                second = last + step - BINANCE_LEAD
                seen = self.near(self.binance, second) if second <= now - 0.5 else None
                total += price + lead * ((binance if seen is None else seen) - price - usual)
        average = total / AVERAGE
        distance = (average / strike - 1) * 1e4
        if left == 0 or noise == 0:
            z = 8.0 if average >= strike else -8.0
            return Fair(1.0 if z > 0 else 0.0, average, distance, z, len(known), noise)
        # Each remaining price adds its own move to all the ones after it.
        spread = noise * sqrt(left * (left + 1) * (2 * left + 1) / 6)
        z = clip((total - AVERAGE * strike) / spread)
        return Fair(chance(z), average, distance, z, len(known), noise)

    def _early(self, market: Market, now: float, lead: float) -> Fair | None:
        """Before the last minute, no price of the final average is known."""
        last = int(now - ARRIVAL)
        price = self.near(self.oracle, last)
        # These two change slowly.
        recent = last - last % 5
        noise, slow = self._step_noise(recent - 240, recent), self._slow_noise(last - last % 15)
        if price is None or not noise or slow is None:
            return None
        gap = self._binance_gap(last, now) if lead else None
        if gap is not None:
            price += lead * (gap[1] - price - gap[0])
        wait = market.end - AVERAGE - AVERAGE_LAG + 1 - last
        inside = (AVERAGE - 1) * AVERAGE * (2 * AVERAGE - 1) / 6 / AVERAGE**2
        spread = sqrt(wait * slow**2 + inside * noise**2)
        distance = (price / market.strike - 1) * 1e4
        z = clip((price - market.strike) / spread)
        return Fair(chance(z), price, distance, z, 0, noise)

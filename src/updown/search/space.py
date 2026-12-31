"""The values a search tries: the ones asked for, or values around the current ones."""

from __future__ import annotations

from itertools import product
from math import floor, prod
from random import Random

from updown.backtest import values_around
from updown.strategies.base import Strategy

AROUND = 5  # values tried for a setting when none are given
SIZES = ("stake", "shares", "money")  # change the size of the results, not their quality
# The first of a pair cannot be above the second, or nothing is ever bought.
ORDERED = (("lowest", "highest"), ("z_low", "z_high"), ("stop", "begin"), ("steady", "too_long"),
           ("last", "first"), ("end", "begin"))  # fmt: skip
LISTED = 300_000  # more combinations than this are drawn without listing them
MOST_VALUES = 100_000  # of one setting

Axes = dict[str, list[float]]


def parse_vary(words: list[str], cls: type[Strategy], current: dict[str, float]) -> Axes:
    """Read `edge=0.02:0.2:0.02`, `orders=1,5,10` or a name alone."""
    settings = {s.key: s for s in cls.settings}
    axes: Axes = {}
    for word in words:
        key, equal, text = word.partition("=")
        setting = settings.get(key)
        if setting is None:
            raise ValueError(f"{cls.name} has no setting named {key}")
        if key in axes:
            raise ValueError(f"{key} is named twice")
        if not equal:
            axes[key] = _around(setting, current[key])
            continue
        axes[key] = values = _values(word, text)
        for value in values:
            if not setting.low <= value <= setting.high:
                raise ValueError(f"{key} must be between {setting.low:g} and {setting.high:g}")
    return axes


def automatic(cls: type[Strategy], current: dict[str, float]) -> Axes:
    """Sensible values around the current ones, for the settings that matter: the ones
    outside of a section, and the ones in a section that are turned on."""
    every = [s for s in cls.settings if s.key not in SIZES]
    main = [s for s in every if not s.section or current[s.key] != s.value]
    return {s.key: _around(s, current[s.key]) for s in main or every}


def possible(cls: type[Strategy], values: dict[str, float]) -> bool:
    units = {s.key: s.unit for s in cls.settings}
    return all(
        values[low] <= values[high]
        for low, high in ORDERED
        if low in units and high in units and units[low] == units[high]
    )


def draw(
    cls: type[Strategy], current: dict[str, float], axes: Axes, tries: int, seed: int = 0
) -> tuple[list[dict[str, float]], int]:
    """What to try, as changes to the current settings, and how many combinations exist.

    The current settings come first. When there are more combinations than `tries`,
    they are drawn at random, the same ones for the same seed."""
    if tries < 1:
        raise ValueError("Try at least one combination")
    keys = list(axes)
    now = tuple(current[key] for key in keys)
    total = prod(len(values) for values in axes.values())
    random = Random(seed)

    def fits(values: tuple) -> bool:
        return possible(cls, current | dict(zip(keys, values)))

    if total <= LISTED:
        found = [values for values in product(*axes.values()) if fits(values)]
        total = len(found)
        others = [values for values in found if values != now]
        random.shuffle(others)
        others = others[: tries - 1]
    else:
        others, seen, misses = [], {now}, 0
        while len(others) < tries - 1 and misses < 50 * tries:
            values = tuple(random.choice(axis) for axis in axes.values())
            if values in seen or not fits(values):
                misses += 1
            else:
                others.append(values)
            seen.add(values)
    if not total:
        raise ValueError("No possible combination: a lowest value is above its highest one")
    return [{}] + [dict(zip(keys, values)) for values in others], total


def _around(setting, value: float) -> list[float]:
    return sorted({*values_around(setting, value, AROUND), value})


def _values(word: str, text: str) -> list[float]:
    ranged = ":" in text
    try:
        numbers = [float(part) for part in text.split(":" if ranged else ",")]
    except ValueError:
        raise ValueError(f"{word}: not a number") from None
    if not ranged:
        return sorted(set(numbers))
    if len(numbers) != 3:
        raise ValueError(f"{word}: write a range as from:to:step")
    first, last, step = numbers
    if not step > 0:
        raise ValueError(f"{word}: the step must be above 0")
    if last < first:
        raise ValueError(f"{word}: the range goes backwards")
    count = floor((last - first) / step + 1e-9) + 1
    if count > MOST_VALUES:
        raise ValueError(f"{word}: that is too many values")
    return [round(first + i * step, 6) for i in range(count)]

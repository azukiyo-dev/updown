"""Is a result real, or did it just fall on the right days?

Six tests on what the same settings made in each market, then a verdict in plain words.
"""

from __future__ import annotations

from datetime import datetime, timezone
from math import ceil, floor, fsum
from random import Random

SLICES = 6  # of time, 2/3 of them have to make money
DRAWS = 10_000  # random redraws of the markets
SURE = 0.95  # share of the redraws that have to make money
BIGGEST = 0.60  # most of the gain that one slice may make
BEST3 = 0.65  # most of the gain that 3 markets may make
DAYS = 2  # days that have to make money, or every day when there are fewer
COINS = 0.5  # of the other coins that have to make money
LEFT_OUT = ("bnb", "hype")  # too thin and too costly to say anything, shown only
FEWEST = 60  # markets played, under that the tests cannot tell
BANDS = ("00-08", "08-16", "16-24")  # hours, UTC

# One market: when it ended, what was made, spent and paid in fees.
Record = tuple[int, float, float, float]


def slices(values: list[float], count: int = SLICES) -> list[float]:
    """The total of each slice of time."""
    if len(values) < count:
        count = max(2, len(values) // 2)
    size, rest = divmod(len(values), count)
    totals, at = [], 0
    for number in range(count):
        step = size + (number < rest)
        totals.append(fsum(values[at : at + step]))
        at += step
    return totals


def percentile(ordered: list[float], share: float) -> float:
    at = share * (len(ordered) - 1)
    low = floor(at)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (at - low)


def redraws(values: list[float], count: int = DRAWS, seed: int = 42) -> tuple[float, float, float]:
    """Draw as many markets as there are, with repeats, many times. The total is inside
    the first two numbers 19 times out of 20, and above 0 with the chance of the third."""
    random, size = Random(seed), len(values)
    totals = sorted(sum(random.choices(values, k=size)) for _ in range(count))
    above = sum(total > 0 for total in totals) / count
    return percentile(totals, 0.025), percentile(totals, 0.975), above


def report(
    records: list[Record],
    coins: dict[str, tuple[float, int]],
    draws: int = DRAWS,
    cut: int | None = None,
) -> dict:
    """Test one set of results. `coins` gives the total and the markets played on the
    other recorded coins, `cut` the first market of the last part."""
    profits = [profit for _, profit, _, _ in records]
    played = [r for r in records if r[2]]
    total = fsum(profits)
    spent = fsum(r[2] for r in records)
    fees = fsum(r[3] for r in records)
    cut = round(len(records) * 0.7) if cut is None else cut
    parts = [fsum(profits[:cut]), fsum(profits[cut:])]
    sliced = slices(profits) if profits else []
    low, high, chance = redraws(profits, draws) if profits else (0.0, 0.0, 0.0)
    best3 = fsum(sorted(profits, reverse=True)[:3])
    days, hours = _by_day(records), _by_hour(records)
    coins_told = [
        {"asset": asset, "profit": profit, "played": count, "counts": asset not in LEFT_OUT}
        for asset, (profit, count) in sorted(coins.items())
    ]
    tests = _tests(total, len(played), sliced, chance, low, high, best3, days, coins_told)
    verdict, title, advice = _verdict(total, len(played), tests)
    if verdict == "holds" and parts[1] < 0:
        title = "It holds up, but lost lately"
        advice = "Every test passes, but the last 30% of the markets lost money."
        advice += " Do not trust it yet."
    strong, weak = _notes(records, total, spent, fees, parts, sliced, chance, best3, hours)
    positive = sum(value > 0 for value in sliced)
    return {
        "verdict": verdict,
        "title": title,
        "advice": advice,
        "tests": tests,
        "strong": strong,
        "weak": weak,
        "markets": len(records),
        "played": len(played),
        "profit": round(total, 2),
        "parts": [round(value, 2) for value in parts],
        "interval": [round(low, 2), round(high, 2)],
        "chance": chance,
        "slices": [round(value, 2) for value in sliced],
        "days": [{"day": day, "profit": round(value, 2)} for day, value in days],
        "hours": [{"hours": band, "profit": round(value, 2)} for band, value in hours],
        "coins": [c | {"profit": round(c["profit"], 2)} for c in coins_told],
        # One number to compare checked results: sure, steady and good on both parts.
        "score": round(chance * positive / max(1, len(sliced)) * max(0.0, min(parts)), 2),
    }


def _by_day(records: list[Record]) -> list[tuple[str, float]]:
    days: dict[str, float] = {}
    for end, profit, _, _ in records:
        day = datetime.fromtimestamp(end, timezone.utc).strftime("%m-%d")
        days[day] = days.get(day, 0.0) + profit
    return list(days.items())


def _by_hour(records: list[Record]) -> list[tuple[str, float]]:
    totals = [0.0] * len(BANDS)
    for end, profit, _, _ in records:
        totals[datetime.fromtimestamp(end, timezone.utc).hour // 8] += profit
    return list(zip(BANDS, totals))


def _money(value: float) -> str:
    return f"{value:+.2f} $"


def _tests(total, played, sliced, chance, low, high, best3, days, coins) -> list[dict]:
    positive, needed = sum(value > 0 for value in sliced), 2 * len(sliced) // 3
    good_days = sum(value > 0 for _, value in days)
    counted = [c for c in coins if c["counts"]]
    gaining = sum(c["profit"] > 0 for c in counted)

    def share_of_gain(part: float, most: float) -> tuple[bool | None, str]:
        if total <= 0:
            return None, "there is no gain to share"
        share = ceil(part / total * 100 - 1e-9)  # never rounded into passing
        return part / total <= most, f"made {share}% of the gain (at most {most:.0%})"

    biggest_ok, biggest = share_of_gain(max(sliced, default=0.0), BIGGEST)
    best3_ok, best = share_of_gain(best3, BEST3)
    if total > 0:
        best += f", {_money(total - best3)} without them"
    lines = [
        ("slices", "Slices of time", positive >= needed if sliced else None,
         f"{positive} of {len(sliced)} made money (needs {needed})"),
        ("draws", "Random draws", chance >= SURE,
         f"gains in {floor(chance * 100)}% of the redraws (needs {SURE:.0%}), between {_money(low)}"
         f" and {_money(high)} 19 times out of 20"),
        ("biggest", "Biggest slice", biggest_ok, f"the best slice {biggest}"),
        ("best3", "3 best markets", best3_ok, f"they {best}"),
        ("days", "Days", good_days >= min(DAYS, len(days)),
         f"{good_days} of {len(days)} made money"),
        ("coins", "Other coins", gaining / len(counted) >= COINS if counted else None,
         f"{gaining} of {len(counted)} made money (needs half)" if counted
         else "no other coin is recorded to compare with"),
        ("markets", "Enough markets", played >= FEWEST,
         f"{played} played (at least {FEWEST})"),
    ]  # fmt: skip
    return [dict(zip(("id", "name", "passed", "text"), line)) for line in lines]


def _verdict(total: float, played: int, tests: list[dict]) -> tuple[str, str, str]:
    failed = [t["name"].lower() for t in tests if t["passed"] is False and t["id"] != "markets"]
    if not played:
        return "none", "It never played", "There is nothing to check. Try other settings."
    if total <= 0:
        return "loses", "It loses money", "These settings do not pay on these markets."
    if played < FEWEST:
        return "few", "Too few markets to tell", "Record more markets, then check again."
    if not failed:
        advice = "This is not proof. Let it play on paper before you trust it."
        return "holds", "It holds up", advice
    if len(failed) == 1:
        advice = f"Weak point: {failed[0]}. Do not trust it with money yet."
        return "fragile", "Fragile: one test fails", advice
    advice = f"Do not trust it. Failed: {', '.join(failed)}."
    return "luck", f"It looks like luck: {len(failed)} tests fail", advice


def _notes(records, total, spent, fees, parts, sliced, chance, best3, hours) -> tuple[list, list]:
    """The strong and the weak points, in words."""
    strong, weak = [], []
    played = [profit for _, profit, money, _ in records if money]
    if not played:
        return strong, weak
    top = running = fall = 0.0
    for _, profit, _, _ in records:
        running += profit
        top = max(top, running)
        fall = max(fall, top - running)
    positive, bands = sum(v > 0 for v in sliced), sum(v > 0 for _, v in hours)
    per_dollar = total / spent if spent else 0.0
    won = sum(profit > 0 for profit in played) / len(played)

    if positive == len(sliced):
        strong.append("every slice made money")
    if chance >= 0.99:
        strong.append("gains in more than 99% of the redraws")
    if per_dollar >= 0.05:
        strong.append(f"gains {per_dollar * 100:.0f} cents per dollar spent")
    elif total > 0 and per_dollar < 0.01:
        weak.append("gains less than 1 cent per dollar spent")
    if len(played) >= 300:
        strong.append("played 300 markets or more")
    elif len(played) < 50:
        weak.append("played fewer than 50 markets")
    if total > 0:
        if fees > 0.5 * total:
            weak.append("fees are more than half of the gain")
        elif fees < 0.15 * total:
            strong.append("fees are small next to the gain")
        if fall < 0.3 * total:
            strong.append("the worst fall stays under 30% of the gain")
        elif fall > total:
            weak.append("the worst fall is bigger than the gain")
        if best3 <= 0.40 * total:
            strong.append("the gain is well spread over the markets")
    if sliced and min(sliced) < -0.25 * max(total, 1):
        weak.append("one slice lost more than a quarter of the gain")
    if bands == len(hours):
        strong.append("made money in all three parts of the day")
    elif bands <= 1:
        weak.append("made money in one part of the day at most")
    if won >= 0.90:
        strong.append(f"won {won:.0%} of its markets")
    if parts[1] < 0:
        weak.append("lost money on the last 30% of the markets")
    return strong, weak

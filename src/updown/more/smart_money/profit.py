"""What a wallet made, market by market, from its public trades."""

from __future__ import annotations

from typing import NamedTuple

from updown.wallets.fees import CATEGORY_FEES, fee_equivalent

FEE_RATE = CATEGORY_FEES["crypto"][0]  # counted on the Up or Down markets of coins only


class Fill(NamedTuple):
    ts: int
    market: int
    outcome: int
    buy: bool
    price: float
    size: float
    charged: bool  # a market with a taker fee


def fee(fill: Fill) -> float:
    return fee_equivalent(fill.size, fill.price, FEE_RATE) if fill.charged else 0.0


def profit(fills: list[Fill], payouts: dict, prices: dict) -> dict:
    """The money paid and received in each market, plus what the shares left are worth.

    A share is worth its payment once the result is known, else its present price.
    More shares sold than bought means that a buy is missing (before the recording, or a
    split): that market is left out.
    """
    markets: dict = {}
    volume = fees = 0.0
    for f in fills:
        if f.size <= 0 or not 0 <= f.price <= 1:
            continue
        sign, cost = 1 if f.buy else -1, fee(f)
        volume, fees = volume + f.price * f.size, fees + cost
        m = markets.setdefault(f.market, {"cash": 0.0, "held": {}, "trades": 0, "bought": 0.0})
        m["cash"] += -sign * f.price * f.size - cost
        m["held"][f.outcome] = m["held"].get(f.outcome, 0.0) + sign * f.size
        m["trades"] += 1
        m["bought"] += f.size if f.buy else 0.0

    pnl = settled_pnl = open_value = short = 0.0
    settled = opened = skipped = 0
    per_market = []
    for number, m in markets.items():
        missing = sum(-shares for shares in m["held"].values() if shares < -1e-6)
        if missing > max(1.0, 0.02 * max(m["bought"], 1.0)):
            skipped, short = skipped + 1, short + missing
            continue
        value = _value(number, m["held"], payouts, prices)
        if value is None:
            skipped += 1
            continue
        worth, resolved, still_open = value
        flat = all(abs(shares) < 1e-9 for shares in m["held"].values())  # all sold
        made = m["cash"] + worth
        pnl += made
        if resolved or flat:
            settled_pnl += made
            settled += resolved
        if still_open:
            open_value += worth
            opened += 1
        per_market.append(
            {
                "market": number,
                "trades": m["trades"],
                "pnl": made,
                "resolved": resolved,
                "flat": flat,
            }
        )

    made = [m["pnl"] for m in per_market]
    wins = sum(x > 1e-9 for x in made)
    done = sum(abs(x) > 1e-9 for x in made)
    return {
        "pnl": pnl, "settled_pnl": settled_pnl, "open_value": open_value, "volume": volume,
        "fees": fees, "markets": len(per_market), "settled": settled, "open": opened,
        "skipped": skipped, "short_shares": round(short, 1),
        "winrate": 100.0 * wins / done if done else None,
        "worst": min(made, default=0.0), "best": max(made, default=0.0),
        "per_market": per_market,
    }  # fmt: skip


def _value(market, held: dict, payouts: dict, prices: dict) -> tuple | None:
    """(worth of the shares left, some have a result, some are still open), None if unknown."""
    worth, resolved, still_open = 0.0, False, False
    for outcome, shares in held.items():
        if abs(shares) < 1e-9:
            continue
        paid, now = payouts.get(market), prices.get(market)
        if paid is not None and 0 <= outcome < len(paid):
            worth, resolved = worth + shares * paid[outcome], True
        elif now is not None and 0 <= outcome < len(now):
            worth, still_open = worth + shares * now[outcome], True
        else:
            return None
    return worth, resolved, still_open

"""Everything known about one wallet, for its page."""

from __future__ import annotations

from updown.more.smart_money.profit import profit
from updown.more.smart_money.ranking import to_fills
from updown.more.smart_money.store import chunks, positions_of, valuation, wallet_rows

ENDS = 12  # the worst and the best markets shown
MOST_POSITIONS = 30
MOST_TRADES = 120


def ends(rows: list, count: int = ENDS) -> list:
    """`rows` goes from worst to best: the worst and the best ones, none twice.

    A short list is shown whole, the best first.
    """
    if len(rows) <= 2 * count:
        return rows[::-1]
    return rows[:count] + rows[-count:][::-1]


def detail(store, address: str, result: dict) -> dict:
    unknown = {"address": address, "error": "This wallet was not seen in the trades."}
    if not store.path.exists():
        return unknown
    with store.open() as con:
        found = con.execute("SELECT id, value FROM wallets WHERE addr = ?", (address,)).fetchone()
        if not found:
            return unknown
        wallet, value = found
        rows = wallet_rows(con, wallet)
        if not rows:
            return unknown
        mine = {row[1] for row in rows}
        titles, charged, names = _about(con, mine)
        fills = to_fills(rows, charged)
        payouts, prices = valuation(con, mine)
        made = profit(fills, payouts, prices)
        held = positions_of(con, [wallet])[:MOST_POSITIONS]
        (latent,) = con.execute(
            "SELECT SUM(cash_pnl) FROM positions WHERE w = ?", (wallet,)
        ).fetchone()
    title = lambda market: titles.get(market) or f"Market {market}"  # noqa: E731
    markets = [
        {**m, "title": title(m["market"]), "pnl": round(m["pnl"], 2)}
        for m in sorted(made["per_market"], key=lambda m: m["pnl"])
    ]
    return {
        "address": address,
        "row": next((w for w in result["wallets"] if w["address"] == address), None),
        "stats": {
            "pnl": round(made["pnl"], 2),
            "volume": round(made["volume"], 2),
            "fees": round(made["fees"], 2),
            "n_trades": len(fills),
            "n_markets": made["markets"],
            "n_settled": made["settled"],
            "winrate": made["winrate"],
            "worst": round(made["worst"], 2),
            "best": round(made["best"], 2),
            "first_ts": fills[0].ts,
            "last_ts": fills[-1].ts,
        },
        "markets": ends(markets),
        "pm_value": value,
        "pm_latent": None if latent is None else round(latent, 2),
        "positions": held,
        "trades": [
            {
                "ts": f.ts,
                "side": "BUY" if f.buy else "SELL",
                "price": f.price,
                "size": f.size,
                "usd": round(f.price * f.size, 2),
                "outcome": names.get((f.market, f.outcome), ""),
                "title": title(f.market),
            }
            for f in fills[::-1][:MOST_TRADES]
        ],
    }


def _about(con, markets: set) -> tuple[dict, set, dict]:
    """Of these markets: the titles, those with a taker fee, the names of the sides."""
    titles, charged, names = {}, set(), {}
    for part, marks in chunks(markets):
        rows = con.execute(
            f"SELECT id, COALESCE(question, slug), slug FROM markets WHERE id IN ({marks})", part
        )
        for market, title, slug in rows:
            titles[market] = title
            if "updown" in (slug or ""):
                charged.add(market)
        rows = con.execute(f"SELECT m, ix, name FROM outcomes WHERE m IN ({marks})", part)
        names.update({(market, ix): name for market, ix, name in rows})
    return titles, charged, names

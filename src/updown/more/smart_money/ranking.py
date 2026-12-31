"""Rank the wallets, try to copy the best ones, and see what they hold."""

from __future__ import annotations

import time

from updown.more.smart_money import archive, copying, positions, scores
from updown.more.smart_money.profit import Fill
from updown.more.smart_money.store import positions_of, valuation, wallet_rows

CANDIDATES = 400  # wallets noted, the ones with the most trades
SHOWN = 60  # lines of the ranking
HELD = 40  # open positions listed
RECENT = 12 * 3600  # how long a wallet that stopped being confirmed stays listed
DROPPED = 20


def empty() -> dict:
    return {"wallets": [], "copy": [], "demoted": [], "agreement": [], "positions": []}


def ranking(store, now: float | None = None) -> dict:
    now = int(time.time() if now is None else now)
    with store.open() as con:
        payouts, prices = valuation(con)
        count = archive.counts(con)
        for wallet, number in con.execute("SELECT w, COUNT(*) FROM trades GROUP BY w"):
            count[wallet] = count.get(wallet, 0) + number
        noted = [w for w, number in count.items() if number >= scores.LEAST_TRADES]
        noted = sorted(noted, key=lambda w: (-count[w], w))[:CANDIDATES]
        if not noted:
            return empty()
        charged = charged_markets(con)
        address = dict(con.execute("SELECT id, addr FROM wallets"))
        hot = con.execute("SELECT MIN(ts), MAX(ts) FROM trades").fetchone()
        times = [t for t in (*hot, *archive.span(con)) if t is not None]
        cut = min(times) + int((max(times) - min(times)) * scores.SPLIT)
        value = dict(con.execute("SELECT id, value FROM wallets WHERE value IS NOT NULL"))
        held = {
            w: (latent, number)
            for w, latent, number in con.execute(
                "SELECT w, SUM(cash_pnl), SUM(size > 0) FROM positions GROUP BY w"
            )
        }
        lines, markets_of = [], {}
        for wallet in noted:
            fills = read_fills(con, wallet, charged)
            line = scores.judge(fills, cut, payouts, prices)
            if line["score"] > 0:
                markets_of[wallet] = {f.market for f in fills}
            latent, number = held.get(wallet, (None, 0))
            line.update(
                address=address[wallet],
                id=wallet,
                pm_value=_round(value.get(wallet)),
                pm_latent=_round(latent),
                n_positions=number,
                copy_pnl=None,
            )
            lines.append(line)
        lines.sort(key=lambda line: -line["score"])
        lines = lines[:SHOWN]
        best = [line for line in lines if line["score"] > 0][: copying.MOST]
        series = archive.series(con, set().union(*(markets_of[line["id"]] for line in best)))
        copy = _replay(con, best, series, charged, payouts, prices)
        ids = [line["id"] for line in best]
        mine = [p for p in positions_of(con, ids) if not p["redeemable"]]
    demoted = _demoted(store, lines, now)  # apart: it writes, the rest only reads
    for line in lines:
        del line["id"]
    return {
        "wallets": lines,
        "copy": copy,
        "demoted": demoted,
        "agreement": positions.agreement(mine),
        "positions": mine[:HELD],
    }


def charged_markets(con) -> set:
    """The markets with a taker fee: Up or Down of a coin."""
    rows = con.execute("SELECT id FROM markets WHERE slug LIKE '%updown%'")
    return {row[0] for row in rows}


def read_fills(con, wallet: int, charged: set) -> list[Fill]:
    return to_fills(wallet_rows(con, wallet), charged)


def to_fills(rows: list[tuple], charged: set) -> list[Fill]:
    return [
        Fill(ts, market, outcome, side == 0, price / 10000, size, market in charged)
        for ts, market, outcome, side, price, size in rows
    ]


def _replay(con, best: list, series: dict, charged: set, payouts: dict, prices: dict) -> list:
    """Copy each confirmed wallet. The prices of all their markets are read once."""
    found = []
    for line in best:
        fills = read_fills(con, line["id"], charged)
        result = copying.copyability(fills, series, payouts, prices)
        if result:
            found.append({"address": line["address"], **result})
            line["copy_pnl"] = result.get("lag15")
    return found


def _demoted(store, lines: list, now: int) -> list[dict]:
    """Note who is confirmed now, and list who was a few hours ago and is not any more."""
    with store.open() as con:
        con.execute("BEGIN IMMEDIATE")
        return _note_and_list(con, lines, now)


def _note_and_list(con, lines: list, now: int) -> list[dict]:
    con.executemany(
        "INSERT OR REPLACE INTO history VALUES (?, ?, ?, ?, ?)",
        [
            (line["id"], now, line["score"], line["pnl"], line["copy_pnl"])
            for line in lines
            if line["score"] > 0
        ],
    )
    con.execute("DELETE FROM history WHERE ts <= ?", (now - RECENT,))
    confirmed = {line["id"] for line in lines if line["score"] > 0}
    rows = con.execute(
        "SELECT h.w, w.addr, MAX(h.ts) AS last, MAX(h.score) FROM history h "
        "JOIN wallets w ON w.id = h.w GROUP BY h.w ORDER BY last DESC"
    )
    return [
        {
            "address": address,
            "best_score": round(best, 3),
            "last_ts": last,
            "hours": round((now - last) / 3600, 1),
        }
        for wallet, address, last, best in rows
        if wallet not in confirmed
    ][:DROPPED]


def _round(value):
    return None if value is None else round(value, 2)

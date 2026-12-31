"""What was seen, in one SQLite file. A text is kept once, a trade is only numbers."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from updown.more.smart_money import archive

WAL_LIMIT = 64 * 2**20  # the journal is cut back to this size
CHUNK = 500  # values in one question

SCHEMA = """
CREATE TABLE IF NOT EXISTS wallets (
  id INTEGER PRIMARY KEY, addr TEXT UNIQUE NOT NULL, last_ts INTEGER DEFAULT 0,
  checked INTEGER, value REAL);
CREATE TABLE IF NOT EXISTS markets (
  id INTEGER PRIMARY KEY, cond_id TEXT UNIQUE NOT NULL, slug TEXT, question TEXT,
  traded INTEGER DEFAULT 0, closed INTEGER DEFAULT 0,
  payouts TEXT,      -- what one share of each side pays, only once the result is known
  prices TEXT,       -- the present prices, to value what is still open
  end_ts INTEGER, fetched INTEGER);
CREATE TABLE IF NOT EXISTS outcomes (
  m INTEGER, ix INTEGER, name TEXT, PRIMARY KEY (m, ix)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS trades (
  uid INTEGER PRIMARY KEY, ts INTEGER NOT NULL, w INTEGER NOT NULL, m INTEGER NOT NULL,
  ix INTEGER, side INTEGER,  -- 0 buy, 1 sell
  px INTEGER,                -- price x 10000
  sz REAL);
CREATE INDEX IF NOT EXISTS trades_by_wallet ON trades (w, ts);
CREATE TABLE IF NOT EXISTS positions (
  w INTEGER, m INTEGER, ix INTEGER, size REAL, avg_px REAL, cur_px REAL, cur_val REAL,
  cash_pnl REAL, real_pnl REAL, redeemable INTEGER, fetched INTEGER,
  PRIMARY KEY (w, m, ix)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS history (
  w INTEGER, ts INTEGER, score REAL, pnl REAL, copy15 REAL, PRIMARY KEY (w, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value INTEGER);
"""


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._ready = False

    @contextmanager
    def open(self):
        """One short transaction."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=60)
        try:
            if not self._ready:
                con.execute("PRAGMA journal_mode=WAL")
                con.executescript(SCHEMA + archive.SCHEMA)
                self._ready = True
            con.execute("PRAGMA synchronous=NORMAL")
            con.execute(f"PRAGMA journal_size_limit={WAL_LIMIT}")
            with con:
                yield con
        finally:
            con.close()

    def prepare(self) -> None:
        """Make the file and its tables, before several loops use them at once."""
        with self.open():
            pass

    def size(self) -> int:
        """Bytes used on the disk."""
        files = [self.path.with_name(self.path.name + end) for end in ("", "-wal", "-shm")]
        return sum(f.stat().st_size for f in files if f.exists())

    # The trades

    def add_trades(self, trades: list) -> int:
        """Keep the trades not seen yet, and say how many they were."""
        if not trades:
            return 0
        with self.open() as con:
            con.execute("BEGIN IMMEDIATE")
            floor = archive.floor(con)  # older ones are compressed already
            trades = [t for t in trades if t.ts >= floor]
            wallets = _ids(con, "wallets", "addr", {t.wallet for t in trades})
            markets = _ids(con, "markets", "cond_id", {t.market for t in trades})
            before = con.total_changes
            con.executemany(
                "INSERT OR IGNORE INTO trades VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (t.uid, t.ts, wallets[t.wallet], markets[t.market], t.outcome, t.side,
                     t.price, t.size)
                    for t in trades
                ],
            )  # fmt: skip
            new = con.total_changes - before
            con.executemany(
                "UPDATE markets SET traded = 1, slug = COALESCE(slug, ?), "
                "question = COALESCE(question, ?) WHERE id = ?",
                [(t.slug, t.title, markets[t.market]) for t in trades],
            )
            con.executemany(
                "INSERT OR IGNORE INTO outcomes VALUES (?, ?, ?)",
                {(markets[t.market], t.outcome, t.name) for t in trades if t.name},
            )
            con.executemany(
                "UPDATE wallets SET last_ts = MAX(last_ts, ?) WHERE id = ?",
                [(t.ts, wallets[t.wallet]) for t in trades],
            )
        return new

    # The markets

    def markets_due(self, now: int) -> list[str]:
        """Whose result to ask: just over first, then never asked, then asked long ago."""
        base = "SELECT cond_id FROM markets WHERE closed = 0 AND "
        with self.open() as con:
            over = con.execute(
                base + "end_ts <= ? AND end_ts > ? ORDER BY end_ts DESC LIMIT 250",
                (now, now - 3600),
            ).fetchall()
            never = con.execute(base + "fetched IS NULL ORDER BY id LIMIT 200").fetchall()
            again = con.execute(base + "fetched IS NOT NULL ORDER BY fetched, id LIMIT 150")
            return list(dict.fromkeys(row[0] for row in [*over, *never, *again]))

    def save_markets(self, found: list[dict], asked: list[str], now: int) -> None:
        """`found` is what the page told. The markets `asked` wait for their next turn."""
        with self.open() as con:
            for market in found:
                payouts, prices = market["payouts"], market["prices"]
                con.execute(
                    "UPDATE markets SET slug = COALESCE(?, slug), "
                    "question = COALESCE(?, question), closed = MAX(closed, ?), "
                    "payouts = COALESCE(?, payouts), prices = COALESCE(?, prices), "
                    "end_ts = COALESCE(?, end_ts) WHERE cond_id = ?",
                    (
                        market["slug"],
                        market["question"],
                        1 if payouts else 0,
                        json.dumps(payouts) if payouts else None,
                        json.dumps(prices) if prices else None,
                        market["end_ts"],
                        market["cond_id"],
                    ),
                )
                number = _one(con, "SELECT id FROM markets WHERE cond_id = ?", market["cond_id"])
                con.executemany(
                    "INSERT OR IGNORE INTO outcomes SELECT ?, ?, ? WHERE ? IS NOT NULL",
                    [(number, ix, name, number) for ix, name in enumerate(market["outcomes"])],
                )
            con.executemany(
                "UPDATE markets SET fetched = ? WHERE cond_id = ?", [(now, c) for c in asked]
            )

    def slugs_of_open(self, cond_ids: list[str], most: int) -> list[str]:
        marks = ",".join("?" * len(cond_ids))
        with self.open() as con:
            rows = con.execute(
                f"SELECT slug FROM markets WHERE closed = 0 AND slug IS NOT NULL "
                f"AND cond_id IN ({marks}) ORDER BY id LIMIT ?",
                (*cond_ids, most),
            )
            return [row[0] for row in rows]

    # The positions

    def wallets_due(self, before: int, first: tuple, limit: int) -> list[tuple[int, str]]:
        """Wallets not read since `before`: the ones of `first`, then the latest to trade."""
        due = "SELECT id, addr FROM wallets WHERE (checked IS NULL OR checked < ?)"
        with self.open() as con:
            marks = ",".join("?" * len(first))
            rows = con.execute(f"{due} AND addr IN ({marks})", (before, *first)).fetchall()
            rows += con.execute(f"{due} ORDER BY last_ts DESC LIMIT ?", (before, limit))
        return list(dict.fromkeys(rows))[:limit]

    def save_positions(self, wallet: int, held: list, value: float | None, now: int) -> None:
        """Replace what a wallet held: what it sold or claimed is not listed any more."""
        with self.open() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM positions WHERE w = ?", (wallet,))
            markets = _ids(con, "markets", "cond_id", {p.market for p in held})
            for p in held:
                market = markets[p.market]
                con.execute(
                    "INSERT OR REPLACE INTO positions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (wallet, market, p.outcome, p.size, p.avg, p.cur, p.value, p.cash_pnl,
                     p.real_pnl, p.redeemable, now),
                )  # fmt: skip
                con.execute(
                    "UPDATE markets SET prices = COALESCE(?, prices), "
                    "question = COALESCE(question, ?), slug = COALESCE(slug, ?) WHERE id = ?",
                    (json.dumps(p.prices) if p.prices else None, p.title, p.slug, market),
                )
                if p.name:
                    con.execute(
                        "INSERT OR IGNORE INTO outcomes VALUES (?, ?, ?)",
                        (market, p.outcome, p.name),
                    )
                if p.payouts:  # a share that can be claimed tells the result for certain
                    con.execute(
                        "UPDATE markets SET closed = 1, payouts = ?, fetched = ? "
                        "WHERE id = ? AND closed = 0",
                        (json.dumps(p.payouts), now, market),
                    )
            con.execute(
                "UPDATE wallets SET checked = ?, value = COALESCE(?, value) WHERE id = ?",
                (now, value, wallet),
            )

    def forget_old_positions(self, now: int) -> None:
        with self.open() as con:
            con.execute("DELETE FROM positions WHERE fetched < ?", (now - 86400,))

    def counts(self) -> dict:
        if not self.path.exists():
            return dict.fromkeys(("trades", "archived", "wallets", "markets", "resolved"), 0)
        with self.open() as con:
            archived = archive.count(con)
            return {
                "trades": _one(con, "SELECT COUNT(*) FROM trades") + archived,
                "archived": archived,
                "wallets": _one(con, "SELECT COUNT(*) FROM wallets"),
                "markets": _one(con, "SELECT COUNT(*) FROM markets WHERE traded = 1"),
                "resolved": _one(
                    con, "SELECT COUNT(*) FROM markets WHERE traded = 1 AND closed = 1"
                ),
            }


# The readings shared by the ranking and by the page of one wallet


def wallet_rows(con: sqlite3.Connection, wallet: int) -> list[tuple]:
    """The recent trades and the compressed ones of a wallet, oldest first."""
    rows = con.execute(
        "SELECT ts, m, ix, side, px, sz FROM trades WHERE w = ?", (wallet,)
    ).fetchall()
    rows += archive.wallet_rows(con, wallet)
    rows.sort(key=lambda row: row[0])
    return rows


def valuation(con: sqlite3.Connection, markets: set | None = None) -> tuple[dict, dict]:
    """The results known, and the present prices, by market. All of them without `markets`."""
    payouts, prices = {}, {}
    question = "SELECT id, payouts, prices FROM markets"
    if markets is None:
        answers = [con.execute(question)]
    else:
        answers = [
            con.execute(f"{question} WHERE id IN ({marks})", part)
            for part, marks in chunks(markets)
        ]
    for rows in answers:
        for market, paid, now in rows:
            if paid:
                payouts[market] = json.loads(paid)
            if now:
                prices[market] = json.loads(now)
    return payouts, prices


def positions_of(con: sqlite3.Connection, wallets: list[int]) -> list[dict]:
    """What these wallets hold, the most valuable first."""
    rows = []
    for part, marks in chunks(wallets):
        rows += con.execute(
            "SELECT w.addr, p.m, p.ix, COALESCE(k.question, k.slug), o.name, p.size, p.avg_px, "
            "p.cur_px, p.cur_val, p.cash_pnl, p.real_pnl, p.redeemable FROM positions p "
            "JOIN wallets w ON w.id = p.w JOIN markets k ON k.id = p.m "
            "LEFT JOIN outcomes o ON o.m = p.m AND o.ix = p.ix "
            f"WHERE p.size > 0 AND p.w IN ({marks})",
            part,
        )
    names = (
        "address market outcome_ix title outcome shares avg cur value latent realised redeemable"
    ).split()
    held = [dict(zip(names, row)) for row in rows]
    held.sort(key=lambda p: -(p["value"] or 0))
    return held


def chunks(values):
    """Cut a long list into parts that fit in one question, each with its marks."""
    values = list(values)
    for start in range(0, len(values), CHUNK):
        part = values[start : start + CHUNK]
        yield part, ",".join("?" * len(part))


def _ids(con: sqlite3.Connection, table: str, column: str, values: set) -> dict:
    """The number of each value, adding the new ones."""
    values = sorted(values)
    con.executemany(f"INSERT OR IGNORE INTO {table} ({column}) VALUES (?)", [(v,) for v in values])
    found = {}
    for part, marks in chunks(values):
        found.update(
            con.execute(f"SELECT {column}, id FROM {table} WHERE {column} IN ({marks})", part)
        )
    return found


def _one(con: sqlite3.Connection, question: str, *values):
    row = con.execute(question, values).fetchone()
    return row[0] if row else None

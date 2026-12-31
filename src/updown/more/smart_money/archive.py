"""The old trades, compressed. They stay in the same file as the recent ones.

A block holds up to BLOCK trades of one wallet. The prices are kept a second time by
market, to replay a trade a few seconds later.
"""

from __future__ import annotations

import sqlite3
import struct
import zlib
from array import array
from collections import defaultdict

HOT = 24 * 3600  # how long a trade stays as it is
LEAST = 50_000  # fewer old trades than this wait for the next turn
EVERY = 600  # seconds between two turns
MOST_BYTES = 2 * 10**9  # past this, the oldest blocks are dropped
BLOCK = 1000
AT_ONCE = 200_000  # trades compressed in one transaction, so the new ones never wait long

TRADE = struct.Struct("<IIBBHd")  # time, market, outcome, side, price x 10000, shares
PRICE = struct.Struct("<IBH")  # time, outcome, price x 10000

SCHEMA = """
CREATE TABLE IF NOT EXISTS wallet_blocks (
  id INTEGER PRIMARY KEY, key INTEGER, n INTEGER, first INTEGER, last INTEGER, data BLOB);
CREATE INDEX IF NOT EXISTS wallet_blocks_key ON wallet_blocks (key, n);
CREATE TABLE IF NOT EXISTS price_blocks (
  id INTEGER PRIMARY KEY, key INTEGER, n INTEGER, first INTEGER, last INTEGER, data BLOB);
CREATE INDEX IF NOT EXISTS price_blocks_key ON price_blocks (key);
"""
TABLES = ("wallet_blocks", "price_blocks")


def move(store, now: float, least: int = LEAST) -> int:
    """Compress the trades older than a day, and say how many."""
    cut = int(now - HOT)
    with store.open() as con:
        old = con.execute(
            "SELECT w, COUNT(*) FROM trades WHERE ts < ? GROUP BY w ORDER BY w", (cut,)
        ).fetchall()
    total = sum(number for _, number in old)
    if total < max(least, 1):
        return 0
    first, waiting = None, 0
    for wallet, number in old:
        first = wallet if first is None else first
        waiting += number
        if waiting >= AT_ONCE or wallet == old[-1][0]:
            _compress(store, first, wallet, cut)
            first, waiting = None, 0
    with store.open() as con:
        con.execute("BEGIN IMMEDIATE")
        trim(con, MOST_BYTES)
    return total


def _compress(store, first: int, last: int, cut: int) -> None:
    """Move the old trades of the wallets numbered `first` to `last`, all or nothing."""
    where = "FROM trades WHERE w BETWEEN ? AND ? AND ts < ?"
    with store.open() as con:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute(
            f"SELECT w, ts, m, ix, side, px, sz {where} ORDER BY w, ts", (first, last, cut)
        )
        prices: dict = defaultdict(lambda: (bytearray(), []))
        wallet, data, times = None, bytearray(), []
        for w, ts, m, ix, side, px, sz in rows:
            if w != wallet:
                if wallet is not None:
                    _append(con, "wallet_blocks", wallet, TRADE, data, times)
                wallet, data, times = w, bytearray(), []
            data += TRADE.pack(ts, m, ix, side, px, sz)
            times.append(ts)
            of_market = prices[m]
            of_market[0].extend(PRICE.pack(ts, ix, px))
            of_market[1].append(ts)
        _append(con, "wallet_blocks", wallet, TRADE, data, times)
        for market, (data, times) in prices.items():
            _append(con, "price_blocks", market, PRICE, data, times)
        con.execute(f"DELETE {where}", (first, last, cut))
        con.execute(
            "INSERT INTO meta VALUES ('archived', ?) "
            "ON CONFLICT (key) DO UPDATE SET value = MAX(value, excluded.value)",
            (cut,),
        )


def _append(con, table: str, key: int, kind: struct.Struct, data: bytes, times: list) -> None:
    """Add records to the last block of a key while it has room, then to new ones."""
    found = con.execute(
        f"SELECT id, n, data FROM {table} WHERE key = ? ORDER BY id DESC LIMIT 1", (key,)
    ).fetchone()
    if found and found[1] < BLOCK:
        block, _, packed = found
        before = zlib.decompress(packed)
        times = [record[0] for record in kind.iter_unpack(before)] + times
        data = before + data
        con.execute(f"DELETE FROM {table} WHERE id = ?", (block,))
    for start in range(0, len(times), BLOCK):
        part = times[start : start + BLOCK]
        packed = zlib.compress(bytes(data[start * kind.size : (start + len(part)) * kind.size]))
        con.execute(
            f"INSERT INTO {table} (key, n, first, last, data) VALUES (?, ?, ?, ?, ?)",
            (key, len(part), min(part), max(part), packed),
        )


def trim(con: sqlite3.Connection, most: int) -> None:
    """Drop the oldest blocks until the archive fits."""
    sizes = " UNION ALL ".join(f"SELECT LENGTH(data) AS size FROM {t}" for t in TABLES)
    (total,) = con.execute(f"SELECT COALESCE(SUM(size), 0) FROM ({sizes})").fetchone()
    if total <= most:
        return
    blocks = " UNION ALL ".join(
        f"SELECT '{t}', id, LENGTH(data), last AS last FROM {t}" for t in TABLES
    )
    dropped = []
    for table, block, size, _ in con.execute(f"{blocks} ORDER BY last"):
        if total <= most:
            break
        dropped.append((table, block))
        total -= size
    for table, block in dropped:
        con.execute(f"DELETE FROM {table} WHERE id = ?", (block,))


def floor(con: sqlite3.Connection) -> int:
    """Every trade before this time was already compressed."""
    found = con.execute("SELECT value FROM meta WHERE key = 'archived'").fetchone()
    return found[0] if found else 0


def count(con: sqlite3.Connection) -> int:
    return con.execute("SELECT COALESCE(SUM(n), 0) FROM wallet_blocks").fetchone()[0]


def counts(con: sqlite3.Connection) -> dict[int, int]:
    """How many compressed trades each wallet has."""
    return dict(con.execute("SELECT key, SUM(n) FROM wallet_blocks GROUP BY key"))


def span(con: sqlite3.Connection) -> tuple[int | None, int | None]:
    return con.execute("SELECT MIN(first), MAX(last) FROM wallet_blocks").fetchone()


def wallet_rows(con: sqlite3.Connection, wallet: int) -> list[tuple]:
    rows = []
    for (data,) in con.execute("SELECT data FROM wallet_blocks WHERE key = ?", (wallet,)):
        rows += TRADE.iter_unpack(zlib.decompress(data))
    return rows


def series(con: sqlite3.Connection, markets) -> dict[tuple[int, int], array]:
    """The prices traded on each side of these markets, by time.

    One number per trade: time * 65536 + price x 10000.
    """
    con.execute("CREATE TEMP TABLE IF NOT EXISTS wanted (m INTEGER PRIMARY KEY)")
    con.execute("DELETE FROM wanted")
    con.executemany("INSERT OR IGNORE INTO wanted VALUES (?)", [(m,) for m in markets])
    found: dict = defaultdict(lambda: array("Q"))
    for m, ix, ts, px in con.execute(
        "SELECT t.m, t.ix, t.ts, t.px FROM trades t JOIN wanted USING (m)"
    ):
        found[m, ix].append(ts << 16 | px)
    blocks = "SELECT p.key, p.data FROM price_blocks p JOIN wanted ON wanted.m = p.key"
    for market, data in con.execute(blocks):
        for ts, ix, px in PRICE.iter_unpack(zlib.decompress(data)):
            found[market, ix].append(ts << 16 | px)
    for side in found:
        found[side] = array("Q", sorted(found[side]))
    return dict(found)

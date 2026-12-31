"""The recorded markets, in one SQLite file."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

from updown.market import Market
from updown.tape import Tape

SCHEMA = """
CREATE TABLE IF NOT EXISTS markets (
    asset TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    start INTEGER NOT NULL,
    strike REAL,
    close REAL,
    winner TEXT,
    condition TEXT NOT NULL DEFAULT '',
    tape BLOB,
    PRIMARY KEY (asset, minutes, start)
) WITHOUT ROWID;
"""
COLUMNS = "asset, minutes, start, strike, close, winner, condition"


def _market(row: tuple) -> Market:
    asset, minutes, start, strike, close, winner, condition = row
    return Market(asset, minutes, start, strike, close, winner, condition=condition)


class Store:
    def __init__(self, path: Path | str, read_only: bool = False):
        self.path = Path(path)
        if read_only:
            uri = self.path.resolve().as_uri() + "?mode=ro"
            self.db = sqlite3.connect(uri, uri=True, check_same_thread=False)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.path, check_same_thread=False)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def save(self, tape: Tape) -> None:
        m = tape.market
        row = (m.asset, m.minutes, m.start, m.strike, m.close, m.winner, m.condition, tape.pack())
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO markets VALUES (?,?,?,?,?,?,?,?)", row)

    def set_result(self, market: Market) -> None:
        m = market
        with self.db:
            self.db.execute(
                "UPDATE markets SET strike=?, close=?, winner=?"
                " WHERE asset=? AND minutes=? AND start=?",
                (m.strike, m.close, m.winner, m.asset, m.minutes, m.start),
            )

    def series(self) -> list[dict]:
        """What is recorded: one line for each asset and length."""
        rows = self.db.execute(
            "SELECT asset, minutes, COUNT(*), MIN(start), MAX(start) FROM markets"
            " WHERE winner IS NOT NULL GROUP BY asset, minutes ORDER BY COUNT(*) DESC"
        )
        names = ("asset", "minutes", "markets", "first", "last")
        return [dict(zip(names, row)) for row in rows]

    def markets(
        self, asset: str, minutes: int, first: int = 0, last: int = 1 << 40, limit: int = -1
    ) -> list[Market]:
        """The newest first."""
        rows = self.db.execute(
            f"SELECT {COLUMNS} FROM markets WHERE asset=? AND minutes=? AND start BETWEEN ? AND ?"
            " ORDER BY start DESC LIMIT ?",
            (asset, minutes, first, last, limit),
        )
        return [_market(row) for row in rows]

    def tapes(
        self,
        asset: str,
        minutes: int,
        first: int = 0,
        last: int = 1 << 40,
        others: bool = False,
    ) -> Iterator[Tape]:
        """The finished markets, the oldest first. `others` adds the coins recorded with it."""
        rows = self.db.execute(
            f"SELECT {COLUMNS}, tape FROM markets WHERE asset=? AND minutes=?"
            " AND start BETWEEN ? AND ? AND winner IS NOT NULL ORDER BY start",
            (asset, minutes, first, last),
        )
        for row in rows:
            yield self._tape(row, others)

    def tape(self, asset: str, minutes: int, start: int, others: bool = False) -> Tape | None:
        row = self.db.execute(
            f"SELECT {COLUMNS}, tape FROM markets WHERE asset=? AND minutes=? AND start=?",
            (asset, minutes, start),
        ).fetchone()
        return self._tape(row, others) if row else None

    def _tape(self, row: tuple, others: bool) -> Tape:
        tape = Tape.unpack(_market(row[:-1]), row[-1])
        if others:
            m = tape.market
            rows = self.db.execute(
                f"SELECT {COLUMNS}, tape FROM markets WHERE asset<>? AND minutes=? AND start=?"
                " ORDER BY asset",
                (m.asset, m.minutes, m.start),
            )
            tape.others = [Tape.unpack(_market(other[:-1]), other[-1]) for other in rows]
        return tape

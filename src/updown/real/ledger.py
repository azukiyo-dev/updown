"""The limits of the bot, and what it spent. Kept in a file, so a restart forgets nothing."""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

HIGHEST_FEE = 1.05  # dollars that leave the wallet for one dollar of order, at most


@dataclass(frozen=True)
class Limits:
    order: float  # dollars in one order
    market: float  # dollars spent in one market
    day: float  # dollars spent in one day
    loss: float  # dollars lost in one day

    def __post_init__(self):
        if not all(math.isfinite(v) and v > 0 for v in asdict(self).values()):
            raise ValueError("Each limit must be more than zero")
        if not self.order <= self.market <= self.day:
            raise ValueError("The limits must grow: one order, then one market, then one day")


class Ledger:
    """Every purchase passes here before it is sent."""

    def __init__(self, path: Path, limits: Limits, clock: Callable[[], float] = time.time):
        self.path, self.limits, self.clock = path, limits, clock
        self.day, self.spent, self.gain = self._today(), 0.0, 0.0
        self.markets: dict[str, dict] = {}  # the open ones: what was spent, what is at risk
        self._load()

    def _today(self) -> str:
        return datetime.fromtimestamp(self.clock(), timezone.utc).strftime("%Y-%m-%d")

    def _turn(self) -> None:
        """A new day starts at midnight UTC."""
        if self.day != self._today():
            self.day, self.spent, self.gain = self._today(), 0.0, 0.0

    @property
    def lost(self) -> float:
        self._turn()
        return max(0.0, -self.gain)

    @property
    def at_risk(self) -> float:
        return sum(m["risk"] for m in self.markets.values())

    def refusal(self, slug: str, dollars: float) -> str | None:
        """Why a purchase must not be sent, or None."""
        self._turn()
        here = self.markets.get(slug, {}).get("spent", 0.0)
        most = self.limits
        if not (math.isfinite(dollars) and dollars > 0):
            return "Not a valid amount"
        if dollars > most.order + 1e-6:
            return f"Above the limit of ${most.order:g} per order"
        if here + dollars > most.market + 1e-6:
            return f"The limit of ${most.market:g} per market is reached"
        if self.spent + dollars > most.day + 1e-6:
            return f"The limit of ${most.day:g} per day is reached"
        if -self.gain + self.at_risk + dollars * HIGHEST_FEE > most.loss + 1e-6:
            return f"Losing this order too could pass the limit of ${most.loss:g} lost today"
        return None

    def reserve(self, slug: str, dollars: float, about: dict) -> None:
        """Count a purchase before it is sent: if the program dies now, it stays counted."""
        reason = self.refusal(slug, dollars)
        if reason:
            raise ValueError(reason)
        market = self.markets.setdefault(slug, {**about, "spent": 0.0, "risk": 0.0})
        market["spent"] += dollars
        market["risk"] += dollars * HIGHEST_FEE
        self.spent += dollars
        self.save()

    def correct(
        self,
        slug: str,
        reserved: float,
        spent: float,
        risk: float,
        forget: str = "",
        did: list | None = None,
    ) -> None:
        """The exchange answered: replace what was reserved by what was really paid.

        `forget` drops what was noted while waiting, `did` adds a split or a merge that
        happened. All of it is written at once."""
        self._turn()
        market = self.markets[slug]
        market["spent"] += spent - reserved
        market["risk"] = risk
        self.spent = max(0.0, self.spent + spent - reserved)
        market.pop(forget, None)
        if did:
            market.setdefault("pairs", []).append(did)
        self.save()

    def mark(self, slug: str, about: dict, **notes) -> None:
        """Keep what a later start needs to know about an open market."""
        self.markets.setdefault(slug, {**about, "spent": 0.0, "risk": 0.0}).update(notes)
        self.save()

    def close(self, slug: str, profit: float) -> None:
        """The market is over, with this profit or loss."""
        self._turn()
        if self.markets.pop(slug, None) is not None or profit:
            self.gain += profit
            self.save()

    def used(self) -> list[dict]:
        """For the Bots page."""
        self._turn()
        here = max((m["spent"] for m in self.markets.values()), default=0.0)
        rows = [
            ("Spent in this market", here, self.limits.market),
            ("Spent today", self.spent, self.limits.day),
            ("Lost today", self.lost, self.limits.loss),
        ]
        return [{"name": n, "used": round(used, 2), "max": most} for n, used, most in rows]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fresh = self.path.with_suffix(".tmp")
        data = {
            "day": self.day, "spent": self.spent, "gain": self.gain, "markets": self.markets
        }  # fmt: skip
        fresh.write_text(json.dumps(data), encoding="utf-8")
        os.replace(fresh, self.path)

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.day, self.spent, self.gain = data["day"], data["spent"], data["gain"]
            self.markets = data["markets"]
        except (ValueError, KeyError, TypeError):
            raise ValueError(
                f"{self.path} is damaged. It holds what the bot spent today: "
                "check your account, then remove it."
            ) from None
        self._turn()


class Lock:
    """Only one real bot at a time. The system frees it when the program ends, even badly."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._file = path.open("a+")
        try:
            if os.name == "nt":
                import msvcrt

                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._file.close()
            raise ValueError("A real bot is already running on this computer") from None

    def release(self) -> None:
        self._file.close()

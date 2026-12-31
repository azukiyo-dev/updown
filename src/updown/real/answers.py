"""What an order became, what was traded, and errors made safe to show."""

from __future__ import annotations

import re
from dataclasses import dataclass

from updown.market import Market


@dataclass(slots=True)
class Answer:
    """What became of an order. `unknown` means that it may have been executed."""

    state: str  # "filled", "placed" (it waits in the book), "refused" or "unknown"
    price: float = 0.0
    shares: float = 0.0
    order: str = ""  # its number at the exchange, or the transaction of a split or a merge
    text: str = ""
    tx_hash: str = ""


@dataclass(slots=True)
class Row:
    """One of our trades, as the exchange remembers it."""

    order: str
    side: str
    action: str
    price: float
    shares: float
    time: float
    fee: float | None = None  # None: the usual fee of an order that does not wait


def clean(problem: object) -> str:
    """An error without any address or key in it."""
    text = re.sub(r"(0x)?[0-9a-fA-F]{16,}", "...", str(problem))
    return re.sub(r"[A-Za-z0-9_\-+/]{32,}=*", "...", text)[:200]


def token_of(market: Market, side: str) -> str:
    return market.up_token if side == "up" else market.down_token

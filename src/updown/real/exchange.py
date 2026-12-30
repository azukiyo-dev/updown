"""Sending an order to Polymarket, or pretending to."""

from __future__ import annotations

import asyncio
import logging
import math
import re
from collections.abc import Callable
from dataclasses import dataclass

from updown.engine import Order, PaperExchange
from updown.market import Book, Market
from updown.rules import ORDER_DELAY

HOST = "https://clob.polymarket.com"
CHAIN = 137
MILLION = 1_000_000  # the exchange counts dollars and shares in millionths


@dataclass(slots=True)
class Answer:
    """What became of an order. `unknown` means that it may have been executed."""

    state: str  # "filled", "refused" or "unknown"
    price: float = 0.0
    shares: float = 0.0
    order: str = ""
    text: str = ""


@dataclass(slots=True)
class Row:
    """One of our trades, as the exchange remembers it."""

    order: str
    side: str
    action: str
    price: float
    shares: float
    time: float


@dataclass(frozen=True)
class Keys:
    private: str
    wallet: str
    kind: int

    def __repr__(self) -> str:
        return "Keys(hidden)"

    __str__ = __repr__

    @classmethod
    def read(cls, values: dict[str, str], ask: Callable[[str], str]) -> Keys:
        """From the environment, or typed without being shown."""
        private = values.get("UPDOWN_PRIVATE_KEY") or ask("Private key (hidden): ")
        wallet = values.get("UPDOWN_WALLET") or ask("Address of the Polymarket wallet (hidden): ")
        kind = values.get("UPDOWN_SIGNATURE", "3")
        private, wallet = private.strip(), wallet.strip()
        if not re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", private):
            raise ValueError("The private key must be 64 hexadecimal characters")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", wallet):
            raise ValueError("The wallet address must be 0x and 40 hexadecimal characters")
        if kind not in ("0", "1", "2", "3"):
            raise ValueError("UPDOWN_SIGNATURE must be 0, 1, 2 or 3")
        return cls(private, wallet, int(kind))


def clean(problem: object) -> str:
    """An error without any address or key in it."""
    text = re.sub(r"(0x)?[0-9a-fA-F]{16,}", "...", str(problem))
    return re.sub(r"[A-Za-z0-9_\-+/]{32,}=*", "...", text)[:200]


class Polymarket:
    """The real exchange. Each order takes what it finds at once and never waits in the book."""

    def __init__(self, keys: Keys):
        try:
            import py_clob_client_v2 as sdk
        except ImportError:
            raise ValueError(
                'The real bot needs one more package: pip install "updown[real]"'
            ) from None
        for name in ("httpx", "httpcore", "py_clob_client_v2"):
            logging.getLogger(name).setLevel(logging.CRITICAL)  # they write addresses
        self._sdk = sdk
        self._client = sdk.ClobClient(
            HOST, chain_id=CHAIN, key=keys.private, funder=keys.wallet,
            signature_type=sdk.SignatureTypeV2(keys.kind),
        )  # fmt: skip
        self._options: dict[str, object] = {}
        self._one = asyncio.Lock()  # the library is not made for several threads

    def __repr__(self) -> str:
        return "Polymarket()"

    async def _call(self, function, *args):
        async with self._one:
            return await asyncio.to_thread(function, *args)

    async def connect(self) -> None:
        self._client.set_api_creds(await self._call(self._client.create_or_derive_api_key))

    async def clock(self) -> float:
        return float(await self._call(self._client.get_server_time))

    async def money(self) -> tuple[float, bool]:
        """Dollars of the wallet, and whether the exchange may use them."""
        kind = self._sdk.AssetType.COLLATERAL
        found = await self._call(
            self._client.get_balance_allowance, self._sdk.BalanceAllowanceParams(asset_type=kind)
        )
        allowed = found.get("allowances") or {"": found.get("allowance") or 0}
        return float(found["balance"]) / MILLION, any(float(v) > 0 for v in allowed.values())

    async def shares(self, market: Market, side: str) -> float:
        params = self._sdk.BalanceAllowanceParams(
            asset_type=self._sdk.AssetType.CONDITIONAL, token_id=_token(market, side)
        )
        found = await self._call(self._client.get_balance_allowance, params)
        return float(found["balance"]) / MILLION

    async def prepare(self, market: Market) -> None:
        """Read the details of a market before it opens, so that an order leaves faster."""
        for token in (market.up_token, market.down_token):
            tick = await self._call(self._client.get_tick_size, token)
            risk = await self._call(self._client.get_neg_risk, token)
            options = self._sdk.PartialCreateOrderOptions(tick_size=tick, neg_risk=risk)
            self._options[token] = options
        for token in list(self._options)[:-8]:
            del self._options[token]

    async def send(self, order: Order, market: Market, book: Callable[[], Book]) -> Answer:
        sdk, token, buying = self._sdk, _token(market, order.side), order.action == "buy"
        amount = order.dollars if buying else order.shares
        wanted = sdk.MarketOrderArgs(
            token_id=token,
            amount=math.floor(amount * 100 + 1e-6) / 100,
            side=sdk.Side.BUY if buying else sdk.Side.SELL,
            price=_round(order.limit, buying),
            order_type=sdk.OrderType.FAK,
        )
        try:
            signed = await self._call(
                self._client.create_market_order, wanted, self._options.get(token)
            )
        except Exception as problem:  # nothing was sent yet
            return Answer("refused", text=clean(problem))
        try:
            found = await self._call(self._client.post_order, signed, sdk.OrderType.FAK)
        except Exception as problem:
            status = getattr(problem, "status_code", None)
            state = "refused" if status and 400 <= status < 500 else "unknown"
            return Answer(state, text=clean(problem))
        return read_answer(found, buying)

    async def trades(self, market: Market) -> list[Row]:
        params = self._sdk.TradeParams(market=market.condition)
        return read_trades(await self._call(self._client.get_trades, params), market)


def read_answer(found: object, buying: bool) -> Answer:
    if not isinstance(found, dict):
        return Answer("unknown", text="The answer could not be read")
    order = str(found.get("orderID") or "")
    try:
        gave, got = float(found.get("makingAmount") or 0), float(found.get("takingAmount") or 0)
    except (TypeError, ValueError):
        return Answer("unknown", order=order, text="The answer could not be read")
    if gave > 0 and got > 0:
        dollars, shares = (gave, got) if buying else (got, gave)
        return Answer("filled", dollars / shares, shares, order)
    if found.get("success") is False or found.get("error") or found.get("errorMsg"):
        text = found.get("errorMsg") or found.get("error") or "Refused by the exchange"
        return Answer("refused", order=order, text=clean(text))
    return Answer("unknown", order=order, text="The exchange has not executed it yet")


def read_trades(found: list, market: Market) -> list[Row]:
    sides = {market.up_token: "up", market.down_token: "down"}
    rows = []
    for trade in found:
        side = sides.get(str(trade.get("asset_id")))
        if side is None or trade.get("status") == "FAILED" or trade.get("trader_side") == "MAKER":
            continue
        rows.append(
            Row(
                str(trade.get("taker_order_id") or ""), side, str(trade["side"]).lower(),
                float(trade["price"]), float(trade["size"]), float(trade.get("match_time") or 0),
            )
        )  # fmt: skip
    return rows


def _token(market: Market, side: str) -> str:
    return market.up_token if side == "up" else market.down_token


def _round(price: float, buying: bool) -> float:
    """To the cent, never to a worse price than asked."""
    cents = math.floor(price * 100 + 1e-6) if buying else math.ceil(price * 100 - 1e-6)
    return min(max(cents, 1), 99) / 100


class Rehearsal:
    """The same bot without the exchange: it fills the orders with the live book."""

    def __init__(self, money: float, delay: float = ORDER_DELAY):
        self._money, self._delay, self._number = money, delay, 0
        self._papers: dict[str, PaperExchange] = {}
        self._rows: dict[str, list[Row]] = {}

    async def money(self) -> tuple[float, bool]:
        return self._money, True

    async def shares(self, market: Market, side: str) -> float:
        rows = [r for r in self._rows.get(market.slug, []) if r.side == side]
        return sum(r.shares if r.action == "buy" else -r.shares for r in rows)

    async def prepare(self, market: Market) -> None:
        pass

    async def send(self, order: Order, market: Market, book: Callable[[], Book]) -> Answer:
        await asyncio.sleep(self._delay)
        now = book()
        fill = self._papers.setdefault(market.slug, PaperExchange()).fill(order, now)
        if fill is None:
            return Answer("refused", text="The price moved before the order arrived")
        self._number += 1
        name = f"paper-{self._number}"
        row = Row(name, order.side, order.action, fill.price, fill.shares, now.time)
        self._rows.setdefault(market.slug, []).append(row)
        return Answer("filled", fill.price, fill.shares, name)

    async def trades(self, market: Market) -> list[Row]:
        return self._rows.get(market.slug, [])

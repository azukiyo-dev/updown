"""Sending an order to Polymarket, or pretending to."""

from __future__ import annotations

import asyncio
import contextlib
import getpass
import logging
import math
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from updown.engine import Order, PaperExchange
from updown.market import Book, Market
from updown.real.answers import Answer, Row, clean, token_of
from updown.real.resting import Resting
from updown.rules import CHAIN_DELAY, ORDER_DELAY

log = logging.getLogger("updown.real")
HOST = "https://clob.polymarket.com"
CHAIN = 137
MILLION = 1_000_000  # the exchange counts dollars and shares in millionths
NO_DOUBT = 0.001  # shares, the rounding accepted when the account is compared
WALLET_KINDS = {"eoa": "0", "proxy": "1", "safe": "2", "deposit": "3"}  # as the maker names them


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
        kind = values.get("UPDOWN_SIGNATURE", "3").strip().lower()
        kind = WALLET_KINDS.get(kind, kind)
        private, wallet = private.strip(), wallet.strip()
        if not re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", private):
            raise ValueError("The private key must be 64 hexadecimal characters")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", wallet):
            raise ValueError("The wallet address must be 0x and 40 hexadecimal characters")
        if kind not in ("0", "1", "2", "3"):
            raise ValueError("UPDOWN_SIGNATURE must be 0, 1, 2 or 3")
        return cls(private, wallet, int(kind))


def cents(amount: float) -> float:
    """Rounded down to the cent."""
    return math.floor(amount * 100 + 1e-6) / 100


def moved(pending: dict, up: float, down: float) -> bool:
    """Whether the account shows that a split or a merge happened."""
    pairs = pending["pairs"]
    if pending["action"] == "split":
        return min(up - pending["up"], down - pending["down"]) >= pairs - NO_DOUBT
    return min(pending["up"] - up, pending["down"] - down) >= pairs - NO_DOUBT


class Polymarket(Resting):
    """The real exchange. The orders of `send` take what they find at once and never wait in
    the book. Only `place`, from `Resting`, leaves one waiting."""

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
        self._keys, self._relayer = keys, None

    def __repr__(self) -> str:
        return "Polymarket()"

    async def _call(self, function, *args):
        async with self._one:
            job = asyncio.ensure_future(asyncio.to_thread(function, *args))
            try:
                return await asyncio.shield(job)
            except asyncio.CancelledError:
                # The thread goes on. Nothing may be cancelled before it has sent its order.
                await asyncio.wait([job])
                job.exception()
                raise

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
            asset_type=self._sdk.AssetType.CONDITIONAL, token_id=token_of(market, side)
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
        sdk, token, buying = self._sdk, token_of(market, order.side), order.action == "buy"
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

    # Split and merge: through the relayer, and checked on the account.

    def need_pairs(
        self, values: dict[str, str] | None = None, ask: Callable[[str], str] = getpass.getpass
    ) -> None:
        """Get what is needed to split and merge, or say why it cannot be done."""
        if self._relayer:
            return
        if self._keys.kind != 3:
            raise ValueError(
                "Splitting and merging only work with an account opened with an email "
                "(UPDOWN_SIGNATURE 3)"
            )
        from updown.real.relayer import Relayer, RelayerKeys

        found = RelayerKeys.read(dict(os.environ) if values is None else values, ask)
        self._relayer = Relayer(self._keys.private, self._keys.wallet, found)

    async def balances(self, market: Market) -> tuple[float, float]:
        """The shares of Up and of Down, after asking the exchange to look again."""
        for side in ("up", "down"):
            kind = self._sdk.AssetType.CONDITIONAL
            params = self._sdk.BalanceAllowanceParams(
                asset_type=kind, token_id=token_of(market, side)
            )
            try:
                await self._call(self._client.update_balance_allowance, params)
            except Exception as problem:
                log.warning("The account was not refreshed: %s", clean(problem))
        return await self.shares(market, "up"), await self.shares(market, "down")

    async def send_pairs(
        self,
        action: str,
        market: Market,
        pairs: float,
        held: tuple[float, float] = (0.0, 0.0),
        sending: Callable[[dict], None] | None = None,
    ) -> Answer:
        """Split or merge once. `sending` gets what `look_pairs` needs, before anything leaves.

        `held` is what the caller bought: it may not be on the chain yet."""
        if self._relayer is None:
            return Answer("refused", text="Nothing was sent: there are no relayer keys")
        try:
            up, down = await self.balances(market)
            risk = await self._call(self._client.get_neg_risk, market.up_token)
        except Exception as problem:
            text = f"Nothing was sent: the account could not be read. {clean(problem)}"
            return Answer("refused", text=text)
        if action == "merge":
            pairs = cents(min(pairs, up, down))
            if pairs < 0.01:
                return Answer("refused", text="There are no pairs to merge")
        else:
            up, down = max(up, held[0]), max(down, held[1])
        pending = {"action": action, "pairs": pairs, "up": up, "down": down}

        def remember(found: dict) -> None:
            pending.update(found)
            if sending:
                sending(dict(pending))

        answer = await self._relayer.transfer(action, market.condition, pairs, risk, remember)
        if answer.state == "filled":
            kind = self._sdk.AssetType.COLLATERAL
            params = self._sdk.BalanceAllowanceParams(asset_type=kind)
            with contextlib.suppress(Exception):  # the next order needs the new balances
                await self.balances(market)
                await self._call(self._client.update_balance_allowance, params)
        return answer

    async def look_pairs(self, pending: dict, market: Market) -> Answer:
        """What became of a split or a merge without an answer. `unknown`: not seen yet."""
        number = pending.get("id") or ""
        if number and self._relayer:
            try:
                state = await self._relayer.state(number)
            except Exception:
                state = "waiting"
            if state == "done":
                tx_hash = self._relayer.hashes.get(number, "")
                return Answer("filled", 1.0, pending["pairs"], number, tx_hash=tx_hash)
            if state == "refused":
                return Answer("refused", order=number, text="The transaction failed")
        if moved(pending, *await self.balances(market)):
            return Answer("filled", 1.0, pending["pairs"], number)
        return Answer("unknown", order=number)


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


def _round(price: float, buying: bool) -> float:
    """To the cent, never to a worse price than asked."""
    cents = math.floor(price * 100 + 1e-6) if buying else math.ceil(price * 100 - 1e-6)
    return min(max(cents, 1), 99) / 100


class Rehearsal:
    """The same bot without the exchange: it fills the orders with the live book."""

    def __init__(self, money: float, delay: float = ORDER_DELAY, chain: float = CHAIN_DELAY):
        self._money, self._delay, self._number = money, delay, 0
        self._chain = chain
        self._papers: dict[str, PaperExchange] = {}
        self._rows: dict[str, list[Row]] = {}
        self._split: dict[str, float] = {}  # pairs made and not merged back

    async def money(self) -> tuple[float, bool]:
        return self._money, True

    async def shares(self, market: Market, side: str) -> float:
        rows = [r for r in self._rows.get(market.slug, []) if r.side == side]
        traded = sum(r.shares if r.action == "buy" else -r.shares for r in rows)
        return traded + self._split.get(market.slug, 0.0)

    async def balances(self, market: Market) -> tuple[float, float]:
        return await self.shares(market, "up"), await self.shares(market, "down")

    def need_pairs(self) -> None:
        pass  # nothing is sent, so no key is needed

    async def send_pairs(
        self,
        action: str,
        market: Market,
        pairs: float,
        held: tuple[float, float] = (0.0, 0.0),
        sending: Callable[[dict], None] | None = None,
    ) -> Answer:
        up, down = await self.balances(market)
        if action == "merge":
            pairs = cents(min(pairs, up, down))
            if pairs < 0.01:
                return Answer("refused", text="There are no pairs to merge")
        if sending:
            until = time.time() + 600
            sending({"action": action, "pairs": pairs, "up": up, "down": down, "until": until})
        await asyncio.sleep(self._chain)
        sign = 1 if action == "split" else -1
        self._split[market.slug] = self._split.get(market.slug, 0.0) + sign * pairs
        self._number += 1
        return Answer("filled", 1.0, pairs, f"paper-{self._number}")

    async def look_pairs(self, pending: dict, market: Market) -> Answer:
        done = moved(pending, *await self.balances(market))
        return Answer("filled" if done else "unknown", 1.0, pending["pairs"])

    async def leftover(self, market: Market, bid: dict) -> list[Row]:
        return []  # nothing was ever sent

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

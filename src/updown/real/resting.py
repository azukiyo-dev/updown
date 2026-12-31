"""An order that waits in the book: placed, cancelled and read."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

from updown.market import Market
from updown.real.answers import Answer, Row, clean, token_of

log = logging.getLogger("updown.real")
CHAIN = 137
TICK = "0.001"  # the price step near the end


class Resting:
    """The part of `Polymarket` that leaves a purchase waiting. It uses its client."""

    async def warm(self, market: Market) -> None:
        """Read ahead what an order of this market needs. Not the price step: it gets finer
        near the end, and the library keeps the first one it reads."""
        for side in ("up", "down"):
            await self._call(self._client.get_neg_risk, token_of(market, side))

    async def place(
        self,
        market: Market,
        side: str,
        price: float,
        shares: float,
        sending: Callable[[str], None] | None = None,
    ) -> Answer:
        """Leave a purchase waiting. `sending` gets its number before the order leaves."""
        sdk, token = self._sdk, token_of(market, side)
        try:
            risk = await self._call(self._client.get_neg_risk, token)
            wanted = sdk.OrderArgsV2(token_id=token, price=price, size=shares, side=sdk.Side.BUY)
            options = sdk.PartialCreateOrderOptions(tick_size=TICK, neg_risk=risk)
            signed = await self._call(self._client.create_order, wanted, options)
        except Exception as problem:
            return Answer("refused", text=f"Nothing was sent. {clean(problem)}")
        order = order_number(signed, risk)
        if sending:
            sending(order)
        try:
            found = await self._call(self._client.post_order, signed, sdk.OrderType.GTC)
        except Exception as problem:
            status = getattr(problem, "status_code", None)
            sure = status and 400 <= status < 500 and status not in (408, 409)
            return Answer("refused" if sure else "unknown", order=order, text=clean(problem))
        if isinstance(found, dict):
            if found.get("success") and found.get("orderID"):
                return Answer("placed", price, shares, str(found["orderID"]))
            if found.get("success") is False:
                text = found.get("errorMsg") or found.get("error") or "Refused by the exchange"
                return Answer("refused", text=clean(text))
        return Answer("unknown", order=order, text="The exchange did not say if the order waits")

    async def waiting(self, market: Market, side: str) -> list[dict]:
        """Our orders that wait in the book of this side."""
        params = self._sdk.OpenOrderParams(asset_id=token_of(market, side))
        return await self._call(self._client.get_open_orders, params)

    async def find(
        self, market: Market, side: str, price: float, shares: float, since: float
    ) -> list[str]:
        """The numbers of the waiting orders that look exactly like one we sent."""
        return [
            str(order["id"])
            for order in await self.waiting(market, side)
            if str(order.get("side", "")).upper() == "BUY"
            and abs(float(order.get("price") or 0) - price) < 1e-9
            and abs(float(order.get("original_size") or 0) - shares) < 1e-6
            and float(order.get("created_at") or 0) >= since - 5  # the clock was checked
        ]

    async def cancel(self, market: Market, side: str, order: str) -> bool:
        """True only when the order surely does not wait any more."""
        try:
            payload = self._sdk.OrderPayload(orderID=order)
            found = await self._call(self._client.cancel_order, payload)
            if order in ((found or {}).get("canceled") or []):
                return True
        except Exception as problem:
            log.warning("An order was not cancelled: %s", clean(problem))
        try:
            return all(str(o.get("id")) != order for o in await self.waiting(market, side))
        except Exception as problem:
            log.warning("The account does not answer: %s", clean(problem))
            return False

    async def matched(self, order: str) -> float | None:
        """The shares of an order that were filled, as the order says. None: no answer."""
        try:
            found = await self._call(self._client.get_order, order)
            return float(found["size_matched"])
        except Exception:
            return None

    async def bought(
        self,
        market: Market,
        side: str,
        orders: list[str],
        price: float,
        tries: int = 4,
        pause: float = 1.0,
    ) -> list[Row]:
        """What these orders of ours bought, at the prices really paid.

        No answer is never read as nothing bought: it raises."""
        rows, said = None, []
        for attempt in range(tries):
            said = [await self.matched(order) for order in orders]
            try:
                params = self._sdk.TradeParams(market=market.condition)
                found = await self._call(self._client.get_trades, params)
                rows = read_fills(found, orders, side)
            except Exception as problem:
                log.warning("The account does not answer: %s", clean(problem))
                rows = None
            if rows is not None:
                missing = sum(s or 0 for s in said) - sum(row.shares for row in rows)
                if missing < 0.01 and all(s is not None for s in said):
                    return rows
            if attempt + 1 < tries:  # the list of trades can be a moment late
                await asyncio.sleep(pause)
        if rows is None and any(s is None for s in said):
            raise ValueError("The account does not say what was bought")
        rows = rows or []
        missing = sum(s or 0 for s in said) - sum(row.shares for row in rows)
        if missing >= 0.01:  # filled, but the trade is not listed: count the dearest price
            log.warning("%s: %.2f shares counted at the price of the order", market.slug, missing)
            rows.append(Row(orders[0], side, "buy", price, missing, time.time(), 0.0))
        return rows

    async def leftover(self, market: Market, bid: dict) -> list[Row]:
        """Take an order of ours out of the book and read what it bought.

        Raises when it may still wait, or when the account does not say what it bought."""
        side, price = bid["side"], bid["price"]
        try:
            orders = [bid["id"]] if bid.get("id") else []
            if not bid.get("sure"):  # its number may not be the one the exchange gave
                alike = await self.find(market, side, price, bid["shares"], bid["sent"])
                orders += [order for order in alike if order not in orders]
            for order in orders:
                if not await self.cancel(market, side, order):
                    raise ValueError("It could not be cancelled")
        except Exception as problem:
            raise ValueError(
                f"An order may still wait in the book of {market.slug}: cancel it on the "
                f"site. {clean(problem)}"
            ) from None
        try:
            return await self.bought(market, side, orders, price) if orders else []
        except Exception as problem:
            raise ValueError(
                f"Nothing waits in the book of {market.slug}, but what was bought could not "
                f"be read. {clean(problem)}"
            ) from None


def order_number(signed: object, neg_risk: bool) -> str:
    """The number the exchange gives to a signed order: the hash of what was signed."""
    try:
        from py_clob_client_v2.config import get_contract_config
        from py_clob_client_v2.order_utils.exchange_order_builder_v2 import ExchangeOrderBuilderV2

        contracts = get_contract_config(CHAIN)
        where = contracts.neg_risk_exchange_v2 if neg_risk else contracts.exchange_v2
        builder = ExchangeOrderBuilderV2(where, CHAIN, None)
        return builder.build_order_hash(builder.build_order_typed_data(signed))
    except Exception:
        return ""  # the order is then found by its price and size


def read_fills(found: list, orders: list[str], side: str) -> list[Row]:
    """The trades of these orders, when they waited in the book and when they did not."""
    wanted, rows = set(orders), []
    for trade in found:
        if trade.get("status") == "FAILED":
            continue
        when = float(trade.get("match_time") or 0)
        taker = str(trade.get("taker_order_id") or "")
        if taker in wanted:
            price, size = float(trade["price"]), float(trade["size"])
            rows.append(Row(taker, side, "buy", price, size, when))
            continue
        for part in trade.get("maker_orders") or []:
            if str(part.get("order_id")) in wanted:
                price, size = float(part["price"]), float(part["matched_amount"])
                rows.append(Row(str(part["order_id"]), side, "buy", price, size, when, 0.0))
    return rows

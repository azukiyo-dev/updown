"""Download and analyze wallets, in the background for the web page."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import nullcontext
from pathlib import Path

from updown.wallets import analysis, fees, markets
from updown.wallets.api import ApiError, Client, activity_key, new_session, timestamp, trade_key
from updown.wallets.store import Store, check_address

log = logging.getLogger("updown")

MAX_TRADES = 20_000
OVERLAP = 3600  # read again the last hour already stored, so nothing falls in between


async def analyze_wallet(
    address: str,
    progress=None,
    *,
    folder: Path | str | None = None,
    full: bool = False,
    max_trades: int | None = MAX_TRADES,
    tier: str | None = None,
    session=None,
) -> dict:
    """Download a wallet, analyze it and return the result (described in `analysis`).

    `progress(message, percent)` is called along the way. With a `folder`, the rows stored
    there are kept, only newer ones are read (everything again with `full`) and the result
    is saved. `max_trades` keeps the newest trades. `tier` is the taker level shown on the
    profile, "auto" to estimate it, None to keep the last choice.
    """
    address = check_address(address)
    _check_tier(tier)
    report = progress or (lambda message, percent: None)
    store = Store(folder) if folder is not None else None
    stored = (store.read_raw(address) if store else None) or {}
    if tier is None:
        tier = stored.get("tier")
    elif tier.lower() == "auto":
        tier = None
    old = {} if full else stored

    async with new_session() if session is None else nullcontext(session) as http:
        client = Client(http)
        raw = await _download(client, address, old, max_trades, report)
        raw["tier"] = tier
        infos = await _read_markets(client, raw["trades"], store, report)

    report("calculating", 90)
    result = await asyncio.to_thread(
        analysis.build,
        address,
        raw["trades"],
        raw["activity"],
        infos,
        raw["positions"],
        tier=tier,
        max_trades=max_trades,
        truncated=raw["truncated"],
    )
    if store:
        report("saving", 97)
        store.add(address, result, raw)
    report("done", 100)
    return result


async def _download(client, address, old, max_trades, report) -> dict:
    """The stored rows completed with the new ones."""
    since = None
    if old.get("trades"):
        since = max(map(timestamp, old["trades"])) - OVERLAP

    report("reading trades", 5)
    trades = await client.trades(
        address, max_trades, since, lambda count: report(f"reading trades: {count}", 10)
    )
    if not trades and since is None:
        raise ValueError(
            "Polymarket shows no trade for this address. Use the address of the profile page."
        )
    full_page = max_trades is not None and len(trades) >= max_trades
    if since is not None and full_page and timestamp(trades[-1]) > since + OVERLAP:
        # so many new trades that the stored ones would leave a hole: start again from these
        since, old = None, {"positions": old.get("positions")}

    report("reading splits, merges, redeems and rebates", 30)
    # no further back than the trades, or old redeems would come without their buys
    horizon = min(map(timestamp, trades)) - OVERLAP if since is None else since
    activity = await client.activity(
        address, horizon, lambda count: report(f"reading activity: {count}", 35)
    )

    report("reading open positions", 42)
    try:
        positions = await client.positions(address)
    except ApiError as error:
        log.warning("positions not read: %s", error)
        positions = old.get("positions") or []

    # an update never goes further back, so it cannot change whether history was cut
    if since is None:
        truncated = full_page
    else:
        truncated = old.get("truncated", False)
    return {
        "trades": _merge(old.get("trades"), trades, trade_key),
        "activity": _merge(old.get("activity"), activity, activity_key),
        "positions": positions,
        "truncated": truncated,
    }


def _merge(old: list | None, new: list, key) -> list:
    """All rows of both, newest first. A row read again replaces the stored one."""
    rows = {key(row): row for row in (old or []) + new}
    return sorted(rows.values(), key=timestamp, reverse=True)


async def _read_markets(client, trades, store, report) -> dict:
    hints = {}
    for trade in trades:
        cid = (trade.get("conditionId") or "").lower()
        if cid:
            hints.setdefault(cid, trade)
    report(f"reading {len(hints)} markets", 48)
    infos = await markets.resolve(
        client,
        hints,
        store.read_markets() if store else {},
        lambda done, total: report(f"reading markets: {done}/{total}", 48 + 40 * done // total),
    )
    if infos and all(info["source"] == "none" for info in infos.values()):
        raise ApiError("Polymarket gave no information about any market, try again later.")
    if store:
        store.add_markets(infos)
    return infos


def _check_tier(tier: str | None) -> None:
    if tier is not None and tier.lower() != "auto" and fees.find_tier(tier) is None:
        names = ", ".join(name for _, name, _ in fees.TAKER_TIERS)
        raise ValueError(f"unknown taker level: {tier!r} (auto, {names})")


class Wallets:
    """The analyzed wallets of one folder, and the analyses running now."""

    def __init__(self, folder: Path | str, session=None):
        self.folder = Path(folder)
        self.store = Store(folder)
        self.session = session
        self._jobs = {}
        self._tasks = {}

    def add(
        self,
        address: str,
        *,
        full: bool = False,
        max_trades: int | None = MAX_TRADES,
        tier: str | None = None,
    ) -> dict:
        """Start analyzing a new or known wallet in the background, return its status.

        While a wallet is being analyzed, adding it again changes nothing. Must be called
        from a running asyncio loop.
        """
        address = check_address(address)
        _check_tier(tier)
        task = self._tasks.get(address)
        if task is None or task.done():
            job = {
                "address": address,
                "state": "running",
                "message": "starting",
                "percent": 0,
                "started": int(time.time()),
                "finished": None,
                "error": None,
            }
            options = {"full": full, "max_trades": max_trades, "tier": tier}
            self._tasks[address] = asyncio.create_task(self._run(job, options))
            self._jobs[address] = job
        return dict(self._jobs[address])

    async def _run(self, job: dict, options: dict) -> None:
        def progress(message, percent):
            job.update(message=message, percent=percent)

        try:
            await analyze_wallet(
                job["address"], progress, folder=self.folder, session=self.session, **options
            )
            job["state"] = "done"
        except (ApiError, ValueError, OSError) as error:
            job.update(state="error", error=str(error))
        except Exception as error:
            log.exception("a wallet analysis failed")
            job.update(state="error", error=f"unexpected {type(error).__name__}: {error}")
        finally:
            job["finished"] = int(time.time())

    def status(self, address: str) -> dict | None:
        """{address, state, message, percent, started, finished, error}, None if never added.

        `state` is "running", "done" or "error".
        """
        job = self._jobs.get(check_address(address))
        return dict(job) if job else None

    def jobs(self) -> list[dict]:
        return [dict(job) for job in self._jobs.values()]

    def list(self) -> list[dict]:
        """The saved wallets, the latest analysis first (see `Store`)."""
        return self.store.list()

    def read(self, address: str) -> dict | None:
        """The last result of a wallet."""
        return self.store.read(address)

    def delete(self, address: str) -> bool:
        """Stop its analysis if one is running and forget the wallet."""
        address = check_address(address)
        task = self._tasks.pop(address, None)
        if task:
            task.cancel()
        known = self._jobs.pop(address, None) is not None
        return self.store.delete(address) or known

    async def close(self) -> None:
        """Stop the running analyses."""
        for task in self._tasks.values():
            task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)

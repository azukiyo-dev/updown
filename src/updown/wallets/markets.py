"""What we need to know about a market: outcomes, fee rate, end time and winner."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timezone

from updown.wallets import fees
from updown.wallets.api import ApiError

log = logging.getLogger("updown")

AT_ONCE = 12  # markets read at the same time
RETRY_OPEN = 120  # seconds before asking again about a market without winner
CONFIRM_AFTER = 600  # a fresh result with one source only is read a second time
SETTLED = 1800  # this long after the end, one source is enough

UPDOWN_SLUG = re.compile(r"([a-z0-9]+)-updown-(\d+)([mh])-(\d+)")


def parse_updown(slug: str | None) -> dict | None:
    """`btc-updown-5m-1786056900` gives the asset, the interval, the start and the end."""
    found = UPDOWN_SLUG.fullmatch(slug or "")
    if not found:
        return None
    asset, count, unit, start = found.groups()
    seconds = int(count) * (60 if unit == "m" else 3600)
    return {
        "asset": asset,
        "interval": f"{count}{unit}",
        "start_ts": int(start),
        "end_ts": int(start) + seconds,
    }


def _time(text: str | None) -> int | None:
    """An ISO date as seconds since 1970."""
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def _list(value) -> list:
    """Some fields hold a list written as JSON text."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) else []


def _blank(cid: str, hint: dict) -> dict:
    slug = hint.get("slug") or ""
    return {
        "cid": cid,
        "slug": slug,
        "question": hint.get("title") or slug,
        "outcomes": [],
        "category": "other",
        "family": "other",
        "asset": None,
        "interval": None,
        "start_ts": None,
        "end_ts": None,
        "fee_type": None,
        "fees_enabled": None,
        "fee_rate": 0.0,
        "fee_exponent": 1.0,
        "rebate_rate": 0.0,
        "winner": None,
        "source": "none",
    }


def _read_gamma(info: dict, market: dict) -> None:
    info["question"] = market.get("question") or info["question"]
    info["slug"] = market.get("slug") or info["slug"]
    info["outcomes"] = _list(market.get("outcomes"))
    info["start_ts"] = _time(market.get("startDate")) or info.get("start_ts")
    if info.get("end_ts") is None:
        info["end_ts"] = _time(market.get("endDate")) or _time(market.get("endDateIso"))

    info["fee_type"] = market.get("feeType")
    info["fees_enabled"] = market.get("feesEnabled")
    schedule = market.get("feeSchedule")
    if market.get("feesEnabled") and schedule:
        info["fee_rate"] = float(schedule.get("rate") or 0.0)
        info["fee_exponent"] = float(schedule.get("exponent") or 1.0)
        info["rebate_rate"] = float(schedule.get("rebateRate") or 0.0)
    elif market.get("feesEnabled") is False:
        info["fee_rate"] = info["rebate_rate"] = 0.0

    # the prices say who won only once the result is final, not as soon as trading closes
    info.pop("winner_gamma", None)
    if market.get("umaResolutionStatus") == "resolved":
        prices = [float(price) for price in _list(market.get("outcomePrices"))]
        if len(prices) == 2 and {round(p) for p in prices} == {0, 1} and max(prices) >= 0.999:
            info["winner_gamma"] = 0 if prices[0] > prices[1] else 1


def _read_clob(info: dict, market: dict) -> None:
    tokens = market.get("tokens") or []
    if tokens and not info["outcomes"]:
        info["outcomes"] = [token.get("outcome") for token in tokens]
    if info.get("end_ts") is None:
        info["end_ts"] = _time(market.get("end_date_iso"))
    info.pop("winner_clob", None)
    winners = [i for i, token in enumerate(tokens) if token.get("winner")]
    if market.get("closed") and len(winners) == 1:
        name = tokens[winners[0]].get("outcome")
        known = name in info["outcomes"]
        info["winner_clob"] = info["outcomes"].index(name) if known else winners[0]


def _confirmed(info: dict) -> bool:
    """Is the winner final? Just after the end, one source alone can still be wrong."""
    if info.get("confirmed"):
        return True
    if info.get("winner_clob") is not None and info["winner_clob"] == info.get("winner_gamma"):
        return True
    end, fetched = info.get("end_ts"), info.get("fetched_at", 0)
    return end is not None and fetched - end >= SETTLED


def build(cid: str, hint: dict, now: int, gamma=None, clob=None, event=None, previous=None) -> dict:
    """Put together what the pages answered. `hint` is one trade of this market."""
    if previous and not (gamma or clob):
        return {**previous, "fetched_at": now}
    info = dict(previous) if previous else _blank(cid, hint)
    info["fetched_at"] = now
    if gamma:
        _read_gamma(info, gamma)
    if clob:
        _read_clob(info, clob)

    tags = [tag.get("label") for tag in (event or {}).get("tags") or [] if isinstance(tag, dict)]
    tags += [tag for tag in (clob or {}).get("tags") or [] if isinstance(tag, str)]
    updown = parse_updown(info.get("slug") or hint.get("slug"))
    category = fees.category_from_fee_type(info.get("fee_type")) or fees.category_from_tags(tags)
    if updown and category == "other":
        category = "crypto"  # this kind of slug is only used for coins
    info["category"] = category
    if not gamma and info.get("fees_enabled") is None:
        info["fee_rate"], info["rebate_rate"], _ = fees.CATEGORY_FEES[category]

    clob_winner = info.get("winner_clob")  # the official one, when both speak
    info["winner"] = info.get("winner_gamma") if clob_winner is None else clob_winner
    info["confirmed"] = info["winner"] is not None and _confirmed(info)

    if updown:
        info.update(updown)
        info["family"] = f"{updown['asset']}_{updown['interval']}"
    else:
        info["family"] = category
    sources = [name for name, answer in (("gamma", gamma), ("clob", clob)) if answer]
    info["source"] = "+".join(sources) or "none"
    return info


def needs_refresh(info: dict | None, now: int) -> bool:
    if info is None or info.get("source", "none") == "none":
        return True
    age = now - info.get("fetched_at", 0)
    if info.get("winner") is not None:
        return not _confirmed(info) and age >= CONFIRM_AFTER
    end = info.get("end_ts")
    if end is not None and now < end:
        return False  # still running, nothing new to learn
    return age >= RETRY_OPEN


async def _ask(request):
    """One page that cannot be read must not stop the whole analysis."""
    try:
        return await request
    except ApiError as error:
        log.warning("%s", error)
        return None


async def read(client, cid: str, hint: dict, now: int, previous: dict | None = None) -> dict:
    event = gamma = None
    if hint.get("eventSlug"):
        event = await _ask(client.event(hint["eventSlug"]))
    if event:
        siblings = event.get("markets") or []
        same = [m for m in siblings if (m.get("conditionId") or "").lower() == cid]
        gamma = same[0] if same else siblings[0] if len(siblings) == 1 else None
    if gamma is None and hint.get("slug"):
        gamma = await _ask(client.gamma_market(slug=hint["slug"]))
    if gamma is None:
        gamma = await _ask(client.gamma_market(condition_ids=cid))
    clob = await _ask(client.clob_market(cid))
    try:
        return build(cid, hint, now, gamma, clob, event, previous)
    except (AttributeError, KeyError, TypeError, ValueError):
        log.exception("unexpected answer about a market")
        return previous or _blank(cid, hint)


async def resolve(client, hints: dict, known: dict, progress=None, now=None) -> dict:
    """Information about every market of `hints` ({condition id: one trade of it}).

    What is in `known` is read again only when it may have changed.
    """
    now = int(time.time()) if now is None else now
    infos = {cid: known[cid] for cid in hints if cid in known}
    stale = [cid for cid in hints if needs_refresh(known.get(cid), now)]
    limit = asyncio.Semaphore(AT_ONCE)
    done = 0

    async def one(cid):
        nonlocal done
        async with limit:
            infos[cid] = await read(client, cid, hints[cid], now, infos.get(cid))
        done += 1
        if progress:
            progress(done, len(stale))

    await asyncio.gather(*(one(cid) for cid in stale))
    return infos

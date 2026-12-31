"""A permit lets another program split and merge after a person said yes once.

The person types the phrase in a terminal, for a largest amount and a few hours. The program
gets a token and passes it on. Only the hash of the token is kept, so the file alone allows
nothing. A permit does not protect the keys: whoever holds them needs no permit."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import secrets
from pathlib import Path

HOURS = 12.0
LONGEST = 24.0
WRONG = "This permit is not valid any more: make a new one with `updown permit`"


def make(folder: Path, most: float, hours: float, now: float) -> str:
    if not (math.isfinite(most) and most > 0):
        raise ValueError("The largest amount of a permit must be more than zero")
    if not 0 < hours <= LONGEST:
        raise ValueError(f"A permit lasts {LONGEST:g} hours at most")
    token = secrets.token_hex(32)
    _save(folder, {"sha256": _hash(token), "max": most, "used": 0.0, "until": now + hours * 3600})
    return token


def check(folder: Path, token: str, now: float) -> dict:
    try:
        found = json.loads((folder / "permit.json").read_text(encoding="utf-8"))
        right = hmac.compare_digest(found["sha256"], _hash(token))
        if right and now < found["until"]:
            return found
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise ValueError(WRONG)


def spend(folder: Path, token: str, dollars: float, now: float | None = None) -> None:
    """Count dollars against the permit before they are split. A negative amount gives
    back what was not used."""
    found = check(folder, token, -math.inf if now is None else now)
    used = max(0.0, found["used"] + dollars)
    if dollars > 0 and used > found["max"] + 1e-6:
        left = found["max"] - found["used"]
        raise ValueError(f"Above what the permit still allows: ${left:.2f}")
    _save(folder, {**found, "used": used})


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _save(folder: Path, data: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    fresh = folder / "permit.tmp"
    fresh.write_text(json.dumps(data), encoding="utf-8")
    os.replace(fresh, folder / "permit.json")

"""The strategies that come with updown, and the ones found in a folder."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from updown.strategies.base import Setting, Strategy, stake
from updown.strategies.fair_price import FairPrice
from updown.strategies.favorite import Favorite, SteadyFavorite
from updown.strategies.late_shots import LateShots
from updown.strategies.opening import Opening
from updown.strategies.sudden_drop import SuddenDrop

__all__ = ["BUILT_IN", "Setting", "Strategy", "load", "make", "stake"]

BUILT_IN = (FairPrice, SuddenDrop, LateShots, SteadyFavorite, Favorite, Opening)


def load(folder: Path | str | None = None) -> dict[str, type[Strategy]]:
    """Every strategy by id. Yours replace the ones with the same id."""
    found = {cls.id: cls for cls in BUILT_IN}
    for path in sorted(Path(folder).glob("*.py")) if folder else []:
        spec = importlib.util.spec_from_file_location(f"updown_user_{path.stem}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for cls in vars(module).values():
            if isinstance(cls, type) and issubclass(cls, Strategy) and cls.id:
                if cls.__module__ == module.__name__:
                    found[cls.id] = cls
    return found


def make(text: str, known: dict[str, type[Strategy]] | None = None) -> Strategy:
    """Build a strategy from a short text: `fair-price`, `fair-price:15 minutes` or
    `fair-price,edge=0.08,orders=3`."""
    known = known or load()
    head, *changes = text.split(",")
    name, _, preset = head.strip().partition(":")
    if name not in known:
        raise ValueError(f"No strategy named {name}. Known: {', '.join(known)}")
    values = {}
    for change in changes:
        key, equal, value = change.partition("=")
        if not equal:
            raise ValueError(f"Write a setting as name=value, not {change!r}")
        values[key.strip()] = float(value)
    return known[name](preset.strip() or None, **values)

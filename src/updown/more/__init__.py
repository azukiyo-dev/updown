"""The extra pages: each one works in the background, only when it is asked to."""

from __future__ import annotations

from pathlib import Path

from updown.more.quakes import Quakes
from updown.more.queue import Queue
from updown.more.rewards import Rewards
from updown.more.service import Service
from updown.more.smart import Smart
from updown.more.weather import Weather

__all__ = ["ALL", "Service", "services"]

ALL = (Weather, Quakes, Rewards, Smart, Queue)


def services(folder: Path, recording: Path, demo: bool = False) -> dict[str, Service]:
    """One of each, by name. `recording` is the file of the recorded markets."""
    found = {kind.name: kind(folder / kind.name, recording, demo) for kind in ALL}
    found["rewards"].weather = getattr(found["weather"], "today", None)
    return found

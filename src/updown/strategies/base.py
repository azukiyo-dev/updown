"""The base of a strategy. docs/write-a-strategy.md shows how to write one."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import ClassVar

from updown.engine import Order, View
from updown.market import Market


@dataclass(frozen=True, slots=True)
class Setting:
    key: str
    label: str
    value: float
    low: float
    high: float
    step: float
    unit: str = ""
    help: str = ""
    section: str = ""  # folded on the page under this name


# The groups of the Strategies page, in their order.
GROUPS = ("Last minute", "Follow the book", "Follow the coin", "Both sides")


class Strategy:
    id: ClassVar[str] = ""
    name: ClassVar[str] = ""
    about: ClassVar[str] = ""
    group: ClassVar[str] = "Yours"
    settings: ClassVar[tuple[Setting, ...]] = ()
    # Named groups of settings. Each one only says what it changes.
    presets: ClassVar[dict[str, dict[str, float]]] = {}
    minutes: ClassVar[tuple[int, ...]] = (5, 15)
    before_opening: ClassVar[bool] = False  # wants to see the market before it starts

    def __init__(self, preset: str | None = None, **changes: float):
        values = {s.key: s.value for s in self.settings}
        if preset is not None:
            if preset not in self.presets:
                raise ValueError(f"{self.id} has no preset named {preset}")
            values |= self.presets[preset]
        self.preset = preset
        for key, value in changes.items():
            setting = next((s for s in self.settings if s.key == key), None)
            if setting is None:
                raise ValueError(f"{self.id} has no setting named {key}")
            value = float(value)
            if not setting.low <= value <= setting.high:
                raise ValueError(f"{key} must be between {setting.low:g} and {setting.high:g}")
            values[key] = value
        self.values = values
        for key, value in values.items():
            setattr(self, key, value)
        self.key = self.id if preset is None else f"{self.id}:{preset}"

    def decide(self, view: View) -> Order | list[Order] | None:
        """Called several times per second. Return an order, several, or nothing."""
        raise NotImplementedError

    def all_coins(self) -> bool:
        """True to find the prices of every recorded coin in `view.coins`."""
        return False

    def finished(self, market: Market) -> None:
        """Called at the end of each market, played or not, with its winner. Use it to
        remember something from one market to the next."""

    @classmethod
    def describe(cls) -> dict:
        fields = ("key", "label", "value", "low", "high", "step", "unit", "help", "section")
        return {
            "id": cls.id,
            "name": cls.name,
            "about": cls.about,
            "group": cls.group,
            "minutes": list(cls.minutes),
            "before_opening": cls.before_opening,
            "settings": [{f: getattr(s, f) for f in fields} for s in cls.settings],
            "presets": [
                {"name": name, "values": {s.key: s.value for s in cls.settings} | values}
                for name, values in cls.presets.items()
            ],
        }


def section(name: str, *settings: Setting) -> tuple[Setting, ...]:
    """Settings that are folded together on the page, for those that few people change."""
    return tuple(replace(setting, section=name) for setting in settings)


def stake(value: float) -> Setting:
    return Setting("stake", "Money per order", value, 0.1, 50, 0.1, "% of capital")

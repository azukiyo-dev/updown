"""The stop for a side left alone: sell the shares that the other side does not cover."""

from updown.engine import Order, View
from updown.strategies.base import Setting, Strategy

STEPS = 4


def stop_settings(first: float, parts: tuple[float, float, float, float]) -> tuple[Setting, ...]:
    """A part set to 0 sells nothing at that step."""
    return (
        Setting("first_stop", "Stop for a side left alone", first, 0, 890, 5, "s left"),
        Setting("step", "Time between two steps of the stop", 30, 1, 300, 1, "s"),
        *(
            Setting(f"part{i}", f"Sold at step {i}", part, 0, 100, 5, "% of the extra")
            for i, part in enumerate(parts, 1)
        ),
        Setting("balance", "A side is left alone above", 1.5, 1, 100, 0.1, "times the other"),
    )


def sell_left_alone(strategy: Strategy, view: View) -> Order | None:
    """Each step happens once per market, and sells a part of the extra shares."""
    done = view.memory.__dict__.get("stops", 0)
    if done >= STEPS or view.left > strategy.first_stop - done * strategy.step:
        return None
    shares = view.hand.shares
    side, other = ("up", "down") if shares["up"] >= shares["down"] else ("down", "up")
    sold = 0.0
    while done < STEPS and view.left <= strategy.first_stop - done * strategy.step:
        have = shares[side] - sold
        if have > shares[other] * strategy.balance:
            sold += (have - shares[other]) * getattr(strategy, f"part{done + 1}") / 100
        done += 1
    view.memory.stops = done
    if sold < 0.01 or view.bid(side) is None:
        return None
    return view.sell(side, 0.01, sold, "Left alone")

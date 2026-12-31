"""Buy a favorite on its way up, add to it, and protect it."""

from __future__ import annotations

from updown.rules import other
from updown.strategies.base import Setting, section
from updown.strategies.follower import Follower, shared, start_stop
from updown.strategies.learned import CHOICES, LATE, chance_of_up
from updown.strategies.pieces import price_paid, quarter_hour

SMALLEST_ADD = 1.0  # dollars


class RisingFavorite(Follower):
    id = "rising-favorite"
    name = "Rising favorite"
    about = (
        "Buys a favorite that is rising fast or far ahead, adds as it keeps rising, and gets "
        "out if it turns. It only plays after calm markets."
    )
    settings = (
        Setting("lowest", "Lowest price to pay", 0.60, 0.5, 0.99, 0.01, "$"),
        Setting("highest", "Highest price to pay", 0.73, 0.5, 0.999, 0.01, "$"),
        *start_stop(150, 10),
        Setting("rise", "Rising by at least", 0.02, 0, 0.5, 0.005, "$"),
        Setting("rise_time", "Over the last", 30, 1, 300, 1, "s"),
        Setting("lead", "Or ahead of the other side by", 0.35, 0, 0.9, 0.01, "$", "0 never."),
        *section(
            "Filters",
            Setting("confirm", "Seen in the range this many times in a row", 1, 1, 20, 1),
            Setting("rise_least", "Skip a rise under, over one minute", 0, 0, 0.5, 0.005, "$",
                    "0 never."),
            Setting("speeding", "The rise must speed up by", -1, -1, 1, 0.01, "$",
                    "Last 30 seconds against the 30 before. -1 does not look."),
            Setting("spread", "Largest gap between buying and selling", 0, 0, 0.2, 0.001, "$",
                    "0 any gap."),
            Setting("coin_lead", "Coin ahead by", 0, 0, 500, 1, "$", "0 does not look."),
            Setting("quarter_agrees", "Coin going the same way this quarter hour", 0, 0, 1, 1, "",
                    "1 for yes."),
        ),
        *section(
            "Size of the stake",
            Setting("base_boost", "Rising: times the stake", 1.5, 0.1, 10, 0.1),
            Setting("per_rise", "Rising: more per dollar risen in a minute", 16, 0, 100, 1),
            Setting("boost_most", "Rising: at most times the stake", 3.5, 0.1, 10, 0.1),
            Setting("boost_peak", "Less again above this rise", 0, 0, 0.5, 0.01, "$", "0 never."),
            Setting("strong_from", "Strong hours from", 15, 0, 24, 1, "h UTC"),
            Setting("strong_to", "Strong hours to", 22, 0, 24, 1, "h UTC"),
            Setting("strong_boost", "Stake in the strong hours, in times", 2, 0.1, 5, 0.1),
            Setting("down_times", "Stake on Down, in times", 1, 0.1, 5, 0.1),
            Setting("slow_after", "Lower the stake after a fall of", 0, 0, 90, 1, "%",
                    "Money under its best by this share. 0 never."),
            Setting("slow_times", "Lowered stake, in times", 0.5, 0.1, 1, 0.05),
            Setting("size_most", "Most in one market", 80, 1, 100, 1, "% of capital"),
        ),
        *section(
            "Buying more",
            Setting("add_step", "Buy again after a further rise of", 0.02, 0, 0.2, 0.005, "$",
                    "0 never."),
            Setting("adds", "Purchases added at most", 2, 0, 10, 1),
            Setting("add_times", "Each one, in times the first", 1, 0.1, 3, 0.1),
            Setting("add_leader", "Also add when bought for its lead", 1, 0, 1, 1, "",
                    "1 for yes."),
            Setting("add_highest", "Add up to this price", 0.83, 0.5, 0.999, 0.01, "$"),
        ),
        *section(
            "When it sells",
            Setting("take", "Sell when the price gains", 0, 0, 0.9, 0.01, "$", "0 never."),
            Setting("stop_rising", "Rising: sell when the price loses", 0.35, 0, 0.9, 0.01, "$"),
            Setting("stop_leading", "Leading: sell when the price loses", 0.30, 0, 0.9, 0.01, "$"),
            Setting("on_ask", "Judge the loss on the asking price", 1, 0, 1, 1, "", "1 for yes."),
            Setting("tight_stop", "Tighter loss once it has added", 0, 0, 0.9, 0.01, "$", "0 no."),
            Setting("tight_adds", "After this many additions", 2, 0, 10, 1),
            Setting("floor", "Sell under this price", 0, 0, 0.99, 0.01, "$", "0 never."),
            Setting("turn", "Sell when the other side costs more by", 0, 0, 0.9, 0.01, "$",
                    "0 never."),
            Setting("be_at", "Protect the gain after a rise of", 0, 0, 0.5, 0.01, "$",
                    "Then it sells if the price comes back near what it paid. 0 never."),
            Setting("be_at_leading", "Leading: protect after a rise of", 0, 0, 0.5, 0.01, "$",
                    "0 the same as above."),
            Setting("be_keep", "Keep at least this much of the gain", 0.04, 0, 0.5, 0.01, "$"),
            Setting("be_trail", "And follow the price this far behind", 0, 0, 0.5, 0.01, "$",
                    "0 does not follow."),
            Setting("force_left", "Leave a losing position when left", 0, 0, 900, 1, "s",
                    "0 never."),
            Setting("force_adds", "If it added at least this many times", 2, 0, 10, 1),
        ),
        *section(
            "Learned model",
            Setting("learned", "Stake follows a learned model", 0, 0, 1, 1, "", "1 for yes."),
            Setting("learned_model", "Learned model", 1, 1, 3, 1, "",
                    "1 full, 2 short, 3 also reads the coin."),
            Setting("learned_edge", "Buy only if the model beats the price by", -1, -1, 1, 0.01, "",
                    "-1 does not look."),
            Setting("learned_strength", "How much the model moves the stake", 12, 0, 40, 1),
            Setting("learned_curve", "Curve of that move", 0.5, 0.2, 2, 0.1),
            Setting("learned_low", "Smallest stake of the model, in times", 0.3, 0.1, 1, 0.1),
            Setting("learned_high", "Largest stake of the model, in times", 2.5, 1, 5, 0.1),
            Setting("learned_step", "All or nothing above this edge", -1, -1, 1, 0.01, "",
                    "Largest stake above it, smallest under. -1 no."),
            Setting("learned_protect", "A sure model protects later by", 0, 0, 2, 0.05),
            Setting("learned_room", "A sure model allows more loss by", 0, 0, 2, 0.05),
            Setting("learned_late", "A sure model leaves later by", 0, 0, 200, 5, "s"),
            Setting("learned_exit", "Sell near the end under this chance", 0, 0, 0.99, 0.01, "",
                    "A second model looks 30 seconds before the end. 0 never."),
        ),
        *shared(stake_value=4, calm_markets=5, calm_changes=9, long_markets=20,
                quarter_changes=10, wild_step=1, hours=(14, 22)),
    )  # fmt: skip
    presets = {
        "Original": {},
        "Refined": {
            "lowest": 0.62, "hour_from": 15, "stop_leading": 0.20, "be_at": 0.22,
            "be_at_leading": 0.10, "add_step": 0.015, "adds": 3, "per_rise": 12,
            "boost_most": 4.5, "wild_average": 8, "wild_step": 2, "force_left": 15,
        },
        "Learned stake": {"learned": 1},
    }  # fmt: skip

    def __init__(self, preset=None, **changes):
        super().__init__(preset, **changes)
        self._best = 0.0  # the most money it had

    def look(self, view, notes):
        if not hasattr(notes, "inside"):
            notes.inside = {"up": 0, "down": 0}
            notes.rising, notes.first, notes.next = False, 0.0, 0.0
            notes.bought, notes.shares, notes.edge, notes.armed = 0, 0.0, 0.0, False
        self._best = max(self._best, view.capital)
        for side in ("up", "down"):
            ask = view.moment.book.ask(side)
            inside = ask is not None and self.lowest <= ask <= self.highest
            notes.inside[side] = notes.inside[side] + 1 if inside else 0
        shares = sum(view.hand.shares.values())
        if shares > notes.shares + 1e-6:
            notes.bought += 1
            notes.next = notes.asked + self.add_step
        notes.shares = shares

    def signal(self, view, notes, side, ask):
        if not self.lowest <= ask <= self.highest or notes.inside[side] < self.confirm:
            return None
        theirs = view.ask(other(side))
        if theirs is not None and ask <= theirs:
            return None
        asks = notes.asks[side]
        before = asks.ago(view.now - self.rise_time)
        rising = before is not None and ask - before >= self.rise - 1e-9
        leading = self.lead and theirs is not None and ask - theirs >= self.lead - 1e-9
        if not (rising or leading) or not self._checks(view, side, ask):
            return None
        minute = asks.ago(view.now - 60)
        risen = ask - minute if rising and minute is not None else 0.0
        if rising and not self._fast_enough(view, notes, side, ask, risen):
            return None
        edge = 0.0
        if self.learned or self.learned_edge > -1 or self.learned_protect or self.learned_room:
            edge = self._chance(view, notes, side, CHOICES[int(self.learned_model) - 1]) - ask
        if self.learned_edge > -1 and edge < self.learned_edge:
            return None
        notes.rising, notes.risen, notes.edge = rising, risen, edge
        return "Rising favorite" if rising else "Favorite far ahead"

    def _checks(self, view, side, ask):
        if self.spread:
            bid = view.bid(side)
            if bid is None or ask - bid > self.spread + 1e-9:
                return False
        if self.coin_lead:
            price, strike = view.price, view.market.strike
            if price is None or strike is None:
                return False
            if (price - strike if side == "up" else strike - price) < self.coin_lead:
                return False
        if self.quarter_agrees:
            _, quarter = quarter_hour(view.prices.oracle, view.now)
            return quarter != (-1 if side == "up" else 1)
        return True

    def _fast_enough(self, view, notes, side, ask, risen):
        if self.rise_least and risen < self.rise_least:
            return False
        if self.speeding <= -1:
            return True
        half = notes.asks[side].ago(view.now - 30)
        minute = notes.asks[side].ago(view.now - 60)
        if half is None or minute is None:
            return False
        return (ask - half) - (half - minute) >= self.speeding - 1e-9

    def _chance(self, view, notes, side, model):
        """The chance the model gives to this side."""
        up, down = view.ask("up"), view.ask("down")
        bid = view.bid("up")
        if up is None or down is None or bid is None:
            return view.ask(side) or 0.5
        price, strike = view.price, view.market.strike
        lead = price - strike if price is not None and strike is not None else 0.0
        _, quarter = quarter_hour(view.prices.oracle, view.now)
        chance = chance_of_up(
            model, notes.asks["up"], view.now, bid, up, down, notes.changes.count, quarter, lead
        )
        return chance if side == "up" else 1 - chance

    def times(self, view, notes, side, ask):
        times = self._times
        if notes.rising:
            risen = notes.risen
            if self.boost_peak and risen > self.boost_peak:
                risen = max(0.0, 2 * self.boost_peak - risen)
            times *= min(self.base_boost + self.per_rise * max(risen, 0.0), self.boost_most)
        hour = int(view.now) // 3600 % 24
        if self.strong_from <= hour < self.strong_to:
            times *= self.strong_boost
        if side == "down":
            times *= self.down_times
        if self.slow_after and view.capital < self._best * (1 - self.slow_after / 100):
            times *= self.slow_times
        times = min(times, self.size_most / self.stake)
        if self.learned:
            times *= self._learned_times(notes.edge)
        times = min(times, self.size_most / self.stake)
        notes.first = view.capital * self.stake * times / 100
        return times

    def _learned_times(self, edge):
        if self.learned_step > -1:
            return self.learned_high if edge >= self.learned_step else self.learned_low
        curved = abs(edge) ** self.learned_curve * (1 if edge >= 0 else -1)
        return min(self.learned_high, max(self.learned_low, 1 + self.learned_strength * curved))

    def more(self, view, notes):
        side = view.hand.side
        if not side or not self.add_step or not 0 < notes.bought <= self.adds:
            return None
        if not (notes.rising or self.add_leader) or view.left < self.stop:
            return None
        ask = view.ask(side)
        if ask is None or ask < notes.next - 1e-9 or ask > self.add_highest:
            return None
        room = view.capital * self.size_most / 100 - view.hand.spent
        dollars = min(notes.first * self.add_times, view.cash * 0.5, room)
        if dollars < SMALLEST_ADD:
            return None
        notes.asked = ask
        limit = round(ask + 0.01, 3)
        return view.buy(side, limit, dollars / view.capital * 100, f"Added at {ask:.2f}")

    def leave(self, view, notes, side):
        bid, ask = view.bid(side), view.ask(side)
        if bid is None:
            return None
        paid = price_paid(view.hand, side)
        edge = max(notes.edge, 0.0)
        adds = notes.bought - 1
        if self.take and bid >= paid + self.take - 1e-9:
            return "Took the gain"
        if self.floor and bid < self.floor:
            return "The price fell"
        if self.turn and not notes.armed and ask is not None:
            theirs = view.ask(other(side))
            if theirs is not None and theirs > ask + self.turn:
                return "The other side took the lead"
        rise = self.be_at if notes.rising or not self.be_at_leading else self.be_at_leading
        if rise and ask is not None and ask >= paid + rise + self.learned_protect * edge - 1e-9:
            notes.armed = True
        if self.learned_exit and not notes.armed and 25 <= view.left <= 35:
            if self._chance(view, notes, side, LATE) < self.learned_exit:
                return "The model gives up"
        if self.force_left and not notes.armed and adds >= self.force_adds and bid <= paid:
            if view.left <= self.force_left - self.learned_late * edge:
                return "Too late to stay"
        seen = ask if self.on_ask else bid
        if seen is None:
            return None
        if notes.armed:
            level = paid + self.be_keep
            if self.be_trail and ask is not None:
                level = max(level, ask - self.be_trail)
            return "Kept the gain" if seen < level - 1e-9 else None
        stop = self.stop_rising if notes.rising else self.stop_leading
        stop += self.learned_room * edge
        if self.tight_stop and adds >= self.tight_adds:
            stop = min(stop, self.tight_stop)
        return "The price fell" if stop and seen < paid - stop - 1e-9 else None

# Write a strategy

Create a folder named `strategies` next to where you start updown, and put a file in it.
Each class with an `id` appears on the page and in the terminal, next to the others.

Here is a complete one, `strategies/two_minutes_left.py`. It buys the side that leads
two minutes before the end, if it is still cheap:

```python
from updown.strategies.base import Setting, Strategy, stake


class TwoMinutesLeft(Strategy):
    id = "two-minutes-left"
    name = "Two minutes left"
    about = "Buys the side that leads two minutes before the end, if it is still cheap."
    settings = (
        Setting("lead", "Smallest lead", 0.5, 0, 50, 0.5, "bp"),
        Setting("highest", "Highest price", 0.90, 0.05, 0.99, 0.01, "$"),
        stake(2),
    )

    def decide(self, view):
        if view.hand.entries or not 110 <= view.left <= 120:
            return None
        if view.price is None or view.market.strike is None:
            return None
        lead = (view.price / view.market.strike - 1) * 10_000
        side = "up" if lead > 0 else "down"
        ask = view.ask(side)
        if abs(lead) < self.lead or ask is None or ask > self.highest:
            return None
        return view.buy(side, ask + 0.01, self.stake, f"Leads by {lead:.1f} bp")
```

Try it on the recording of the demo:

```
updown backtest --demo two-minutes-left
updown backtest --demo two-minutes-left,lead=1,highest=0.8
```

or start `updown demo` and pick it on the Strategies page, with its sliders. The page reads
the files when it starts, so start it again after a change.

## decide

`decide(self, view)` is called several times per second while a market is open, on past
markets as well as on live ones. Return an order, a list of orders, or nothing. Orders are
sent about 0.2 second later, like real ones, and you are not asked anything until they are
done.

A strategy only sees what it could have known at that moment. The price to beat arrives a few
seconds after the start, and the result is never visible.

| In `view` | What it is |
| --- | --- |
| `left` | seconds before the end |
| `now` | the time, in seconds since 1970 |
| `price` | the last price of the coin, or `None` if the oracle is late |
| `market` | `asset`, `minutes`, `start`, `end`, and `strike`, the price to beat |
| `bid(side)`, `ask(side)` | the best prices for `"up"` or `"down"`, `None` when nobody is there |
| `book` | every level: `book.bids(side)` and `book.asks(side)`, lists of price and shares |
| `fair()` | the fair price, or `None`. See below |
| `prices` | the past prices: `prices.near(prices.oracle, second)`, `prices.binance` |
| `hand` | what you hold: `shares[side]`, `paid[side]`, `side`, `entries`, `sales`, `last_buy` |
| `cash`, `capital` | the money left, and the same plus what your open positions cost |
| `memory` | an empty object to keep your own notes, a new one for each market |

`fair()` gives `up` (the chance that Up wins, from 0 to 1), `of(side)`, `distance` (between
the expected average and the price to beat, in basis points), `z` (the same, counted in
usual moves of the coin) and `known` (how many of the 60 prices of the average are known).
It is explained in [how it works](how-it-works.md).

## Orders

- `view.buy(side, limit, percent, why)` spends a percentage of the capital, between $1.10
  and $50, at `limit` or cheaper.
- `view.buy_shares(side, limit, shares, why)` buys a number of shares instead.
- `view.sell_all(side, why)` sells what you hold on that side, at any price.
- `view.sell(side, limit, shares, why)` sells some of it, at `limit` or higher.
- `view.split(dollars, why)` turns dollars into pairs: $10 give 10 Up and 10 Down.
- `view.merge(pairs, why)` does the opposite. Without a number, it merges all the pairs.

An order takes the shares that are for sale at once, and what is not filled is dropped. To
hold a share until the end, do nothing: it is worth $1 if your side wins, $0 if not.

A split and a merge have no fee and no price, but they go through the blockchain, which
takes about 5 seconds. `hand.pairs` is the number of pairs you hold, and `hand.average(side)`
the average price you paid for a side.

The books of Up and Down are two views of the same one: someone who sells Up at 60 cents buys
Down at 40 cents. So the two sides together never cost less than $1 at the same moment.

For more control, return an `Order` yourself, from `updown.engine`.

## Settings, presets and the rest

`Setting(key, label, value, low, high, step, unit, help)` makes a slider. Read its value
with `self.key`. The last two are optional.

```python
presets = {"Careful": {"lead": 2, "highest": 0.8}, "Bold": {"lead": 0}}
minutes = (5,)  # only the 5 minute markets
before_opening = True  # also asked during the 15 seconds before the start
group = "Last minute"  # where it is listed on the page, "Yours" if you say nothing
```

In the terminal, a preset is written `two-minutes-left:Careful`.

## Remember the past markets

`finished(self, market)` is called at the end of every market, played or not, with
`market.winner`. Keep what you need on `self`. Here is a strategy that counts how many times
in a row the same side won:

```python
def __init__(self, preset=None, **changes):
    super().__init__(preset, **changes)
    self.last, self.streak = None, 0


def finished(self, market):
    self.streak = self.streak + 1 if market.winner == self.last else 1
    self.last = market.winner
```

A bot that you start on the live market first hears about the last recorded markets.

## Real files to read

The strategies of updown are written the same way, in
[src/updown/strategies](../src/updown/strategies). The simplest is
[favorite.py](../src/updown/strategies/favorite.py), the most complete is
[fair_price.py](../src/updown/strategies/fair_price.py).

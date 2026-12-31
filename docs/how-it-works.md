# How it works

## The markets

Polymarket opens a new market every 5 minutes and every 15 minutes for Bitcoin and
Ethereum, and every 5 minutes for Solana, XRP, Dogecoin, BNB and Hyperliquid. You can buy
shares of Up or of Down. At the end, a share of the winner is worth $1 and the other $0. So
a price of 60 cents means that people see 60% of chances for that side.

The winner is not chosen with the last price of the coin. Two averages are compared, each
made of 60 prices, one per second:

- the average at the start, called the price to beat
- the average at the end

Up wins if the second one is equal or higher. The prices come from the Chainlink feed that
Polymarket publishes.

Up and Down share one order book. Buying Up at 60 cents is the same as selling Down at 40,
so updown only listens to the book of Up.

Taking a share from the book costs a fee: `0.07 x price x (1 - price)` dollars per share.
That is 1.75 cents at 50 cents, and almost nothing near 0 or 1. An order that waits in the
book pays nothing.

## The fair price

During the last minute, part of the final average is already known. With 30 seconds left,
half of it cannot change any more. updown computes the chance of Up from:

1. the prices of the average that are known
2. the last price of the coin, moved a little toward Binance, which is ahead by about three
   seconds
3. how much the coin moved each second during the last minutes, which says how far the rest
   of the average can still go

The result is the dotted line on the Markets page. In a strategy, it is `view.fair()`.

The model believes in itself a bit too much, because prices sometimes jump. So the
strategies that use it have a setting named Caution: above 1, it brings each chance closer
to one half. With 1.8, 97% becomes 85%.

## A test on past markets

updown records, for each market, the first levels of the order book, each price of the
oracle and one price of Binance per second. The time kept is the time when each one arrived
on your computer.

A test plays all of it again in the same order, and asks the strategy at each step. To stay
close to reality:

- an order arrives 0.2 second after the decision, on the book of that moment
- it only gets the shares that were for sale at its price or better, level by level, and the
  shares it took are not there for the next order
- it pays the fee
- a pair of one Up and one Down can be made from a dollar, or turned back into one, without a
  fee
- the strategy never sees the price to beat before it is published, nor the result

What a test cannot know is how the others would have reacted to your orders. The bigger
they are, the less you can trust it.

The Strategies page also shows the profit on the last 30% of the markets alone. If you
choose your settings on many tries, look at that number: a setting that only works on the
first part was probably luck. [Find good settings](find-settings.md) explains the search and
the tests that look for luck. `--delay 2` shows what is left when orders are slower.

The paper bots and the real bot use the same code as the tests. Only the way an order is
executed changes.

## Your recordings

`updown run` writes in the `data` folder. One Bitcoin market of 5 minutes takes around 40
KB. A market is kept only when updown saw it from its start to its result, so the first one
appears on the Strategies page after 5 to 10 minutes.

| In `data` | What it is |
| --- | --- |
| `updown.db` | the recorded markets, in SQLite |
| `paper.json` | the paper bots and their money |
| `wallets/` | the wallets you analyzed |
| `runs/` | what the other programs write, see [the files of the bots](bot-files.md) |
| `searches/` | every result of your searches |
| `more/` | what the [More pages](more-pages.md) learned |
| `real/` | what the real bot spent today, and what it still waits for |

Everything can be deleted when updown is stopped, except `real/` on a day when you traded.

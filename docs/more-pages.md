# The More pages

Five other tools, in the menu More. Each one is off until you press Start. It then works in
the background, keeps what it learned in `data/more`, and starts again with updown until you
press Stop.

None of them sends an order. Their bots play with pretend money.

In `updown demo`, Queue replays the recording of the demo. The four others show an invented
example.

## Weather

Polymarket has markets on the highest and lowest temperature of the day in a city, by
ranges. updown follows the weather station of 27 cities, shows which ranges are already dead
or almost certain, and compares them with the prices of the book. 16 paper bots buy from
that. Choose one to see what it holds. A position is closed only by the result that
Polymarket publishes.

The measures come from the [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu).

## Earthquakes

Markets on the number of earthquakes of the week. updown counts them from
[USGS](https://earthquake.usgs.gov), marks the ranges that are dead or certain, and gives a
simple estimate for the others. If Polymarket has not published a result 18 hours after the
end of the week, the count of USGS closes the positions of the paper bots, and the journal
says so.

## Rewards

Polymarket pays people who leave orders near the price in some markets. This page lists
them, with the pool, the prices to offer, what the smallest order and 200 shares could earn
in a day, the time left, and what to watch out for. The estimate does not count what you can
lose when an order is filled.

## Smart money

It follows the public trades of all wallets, reads how the markets ended, computes the
profit of each wallet after fees, and ranks those with 25 trades or more. A wallet is
confirmed only if it also made money in the last 40% of the time followed.

Confirmed wallets are played again 1, 5, 15 and 30 seconds late, to see if they could be
copied. Their open positions are shown, with the markets where several agree. Nothing is
read from before the start, so leave it running for a day or two.

Trades older than 24 hours are compressed, and the oldest are dropped past 2 GB.

## Queue

What would orders left waiting on both sides have earned? This page replays your recorded
markets, counts the shares in front of you in the queue, and gives the result of what was
filled with an estimate of the rewards. You can change the numbers and add an order of your
own. The pools change over time: enter the current ones.

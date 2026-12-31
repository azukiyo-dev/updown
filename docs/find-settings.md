# Find good settings

```
updown search fair-price --demo
updown search favorite --vary price=0.8:0.95:0.01 begin=40,60,90 --tries 2000
```

updown tries many settings of one strategy and shows the best ones. On the Strategies page,
it is the button **Search good settings**.

The oldest 70% of the recorded markets are used to search, and the last 30% to check. The
order of the results only uses the first part, so the second one stays a fair exam.

## What it tries

Without `--vary`, it tries values around the current ones, for every main setting but the
size of the orders. A setting inside a folded section is only tried when it is turned on.

| Example | Meaning |
| --- | --- |
| `price=0.8:0.95:0.01` | from 0.80 to 0.95, by steps of 0.01 |
| `begin=40,60,90` | these three values |
| `begin` | values around the current one |

When there are more combinations than `--tries`, they are drawn at random, the same ones for
the same `--seed`. Bad combinations are dropped early to save time. `--no-drop` plays them
all: use it for a strategy that learns from one market to the next.

Ctrl+C stops the search and keeps what is finished. Every result is in `data/searches/`.

## How to read the results

The column **holds** says if the last part agrees with the first one:

- at least 30 markets played to search and 10 to check
- a gain on both parts
- at least a quarter of the gain per market kept on the last part
- no more than 60% of the last part made by 3 markets

`--by` changes the order: `profit`, `growth`, `steady`, `calmar`, `fall` or `mix`. `--days`
and `--hours` only keep some days or hours.

The best 10 that gain on both parts then go through the tests below.

## Is it luck?

```
updown check fair-price --demo
updown check favorite,price=0.85
```

It plays all the recorded markets, each one with the same money, and wants:

- a gain in two thirds of 6 slices of time
- a gain in 95% of 10,000 random draws of the markets
- no slice with more than 60% of the gain, and no 3 markets with more than 65%
- 2 days with a gain
- a gain on half of the other recorded coins
- 60 markets played

On the page, it is the button **Is it luck?** under a result. Passing is not a proof: let
the strategy play on paper before anything else.

# The strategies

updown comes with 27 strategies. Pick one on the Strategies page, or name it in the terminal:

```
updown backtest --demo countdown
updown backtest --demo "countdown:Clear lead only"
updown backtest --demo countdown,first=12,last=6
```

Each one has **presets**, ready groups of settings. Start with those: some strategies have
dozens of settings, and the page folds the ones that few people change. A setting that says
"0 never" or "0 for any" is a filter that is off.

`updown strategies` lists everything, with the settings and their values.

## Last minute

They use the average that decides the result, and what is already known of it.

| Name | What it does |
| --- | --- |
| `fair-price` | buys a side when the book sells it for less than its real chance |
| `sudden-drop` | buys a side that sellers pushed down while the coin did not move |
| `late-shots` | several orders in the last seconds, on the side that is ahead |
| `countdown` | small orders at fixed seconds before the end |
| `slow-book` | follows the final average while the book still follows the price of the moment |
| `almost-certain` | buys the near sure winner while it still costs less than a dollar |
| `careful-buyer` | buys the near sure side, only while nobody pushes up the other one |
| `step-by-step` | a little every second while a side is cheap, sells if it turns unlikely |
| `reversal` | buys the cheap side when a large lead starts to shrink |

## Follow the book

They buy from the moves of the order book, or from the results of the markets before.

| Name | What it does |
| --- | --- |
| `favorite` | buys the side whose price passed a threshold. The simplest one to read |
| `steady-favorite` | the same around 95 cents, after a price that stood still |
| `calm-favorite` | the favorite, only after markets where the lead did not keep changing |
| `coin-favorite` | the favorite, only when the price of the coin agrees |
| `fresh-favorite` | a side that has just taken the lead |
| `rising-favorite` | a favorite that keeps rising. Adds on the way, protects its gain |
| `sell-at-the-peak` | a favorite, sold before the end when its price falls back from its best |
| `add-on-the-way` | the favorite, bought again at each step of the price |
| `buy-the-dip` | a side that fell from the highest price it reached |
| `cheap-outsider` | the side that is far behind, while it is cheap |
| `against-the-streak` | the other side, after several wins in a row of the same one |

Most of them share the same extra settings: play only after calm markets, only at some hours
or on some days, change the stake after a loss, or stop after too many losses.

## Follow the coin

| Name | What it does |
| --- | --- |
| `opening` | five seconds before a market opens, follows the last minute of the coin |

Some of its presets look at the six main coins together, for example to play only when most
of them are calm. They need at least four coins recorded at the same time, which is what
`updown run` does by default. The recording of the demo only has Bitcoin.

## Both sides

They hold Up and Down at the same time. One Up and one Down are always worth $1 together.

| Name | What it does |
| --- | --- |
| `dips` | buys each side when it is cheap, at different moments |
| `cheap-pairs` | builds pairs that cost less than a dollar |
| `sell-pairs` | turns dollars into pairs at the opening, and sells each side when it is high |
| `crash-hedge` | buys a side that fell by half, then the other one to be covered |
| `jump-hedge` | buys the side of a jump of the coin, then the other one to be covered |
| `both-following` | a dollar every 20 seconds on the side the coin moves to |

## Would it survive slower orders?

A strategy that is quick on a recording can be too late in reality. Try it again with orders
that take two seconds to arrive instead of 0.2:

```
updown backtest --demo --delay 2 countdown
```

To look for better settings, see [find good settings](find-settings.md).

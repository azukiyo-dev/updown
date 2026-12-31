# updown in Rust

A workspace for the "Up or Down" markets of Polymarket.

| Crate | What it is |
|---|---|
| `crates/core` | Shared code: finding the current market, the order book, the oracle and Binance prices, a fair price model, fees, fills, tapes, and the files a program writes. It signs nothing and holds no key. |
| `crates/maker-sim` | `updown-maker-sim`, which tries market making strategies on live or recorded markets. It never sends an order. |
| `crates/exec` | What the two bots share: limits, orders, the day's spending, keys, and the real and the simulated exchange. |
| `crates/maker` | `updown-maker`, a market maker. |
| `crates/taker` | `updown-taker`, a fast bot that buys after a sharp move of the Binance price. |

`updown-maker` and `updown-taker` can send orders with real money. They do so only with
`--real`, limits and a phrase typed by hand. See [The two bots](#the-two-bots).

## Build and run

You need Rust 1.89 or newer. Run these commands from the main folder of updown, so that
the runs go where the web page reads them:

```sh
cargo build --release --manifest-path rust/Cargo.toml
./rust/target/release/updown-maker-sim --asset btc --minutes 5
```

| Flag | Meaning | Default |
|---|---|---|
| `--asset` | asset of the markets: `btc`, `eth`, `sol`, `xrp`... | `btc` |
| `--minutes` | length of the markets, 5 or 15 | `5` |
| `--strategies` | ids, family names or `all`, separated by commas | the 13 standard ones |
| `--runs-dir` | where the runs are written | `data/runs` |
| `--cash` | money each strategy starts with, in dollars | `300` |
| `--log-orders` | also write an event for each order and cancellation | off |
| `--list` | show the strategies by family | |
| `--tape <file>` | also write what the feeds send, to replay it later | off |

Each run writes `state.json` and `events.jsonl` in `data/runs/maker-sim/<start time>/`, as
described in [`docs/bot-files.md`](../docs/bot-files.md). Stop it with Ctrl+C, or create a
file named `stop` in that folder. `events.jsonl` holds the fills, refusals and results. With
`--log-orders` it also holds every order and cancellation, and grows very fast.

The web page of updown can also start the simulator once it is built.

The simulator does not keep anything from one run to the next. A market that has no result
yet when you stop stays unsettled.

## Ranking and replay

| Command | What it does |
|---|---|
| `updown-maker-sim stats [folder]` | ranks the strategies of a run, family by family. Without a folder, the newest run of `--runs-dir`. |
| `updown-maker-sim replay <tape>` | plays a tape again through the simulator, as fast as it can, and ranks the strategies |

A tape is a file of JSON lines with the public data a program received: markets, books,
trades, oracle and Binance prices. It holds no key and no address. `updown-maker-sim` and
`updown-maker` write one with `--tape`.

| Replay flag | Meaning | Default |
|---|---|---|
| `--journal` | `events.jsonl` of an `updown-maker` run: places its orders on the books of the tape and compares the fills | off |
| `--strategies` | as for a live run, not with `--journal` | standard |
| `--cash`, `--log-orders` | as for a live run | `300`, off |
| `--runs-dir` | where the replay writes its files | `data/replays` |
| `--taker-side` | who took in each trade: `recorded`, or `book` to work it out from the best ask | `recorded` |
| `--trade-time` | `exchange` or `arrival` | `exchange` |
| `--queue-factor` | multiplies the shares shown in front of an order | `1` |
| `--new-queue` | shares assumed at a price where nobody waited | `20` |
| `--send-ms`, `--live-ms`, `--cancel-ms` | delays | `50`, `80`, `200` |
| `--no-queue-fills` | fill only when a trade goes through the price | off |
| `--no-refusal` | keep orders that would take on arrival | off |
| `--shift-ms`, `--cancel-shift-ms` | read the journal's orders and cancels later, with `--journal` | `0` |

## Strategies of the simulator

The 13 standard strategies run by default.

Each strategy has its own money and sees the whole book, as if it were alone. Orders are
5 shares. Unless said otherwise, a strategy quotes again when the book changes and every
second, and cancels everything in the last 12 seconds of a market.

| Id | What it does |
|---|---|
| `two-sided` | Bids at the best bid on Up and Down. Needs a spread of 2 cents, stops buying a side that is 15 shares ahead, and pays 97 cents at most for a pair. |
| `avellaneda` | Avellaneda and Stoikov: bids lean away from the inventory (gamma 0.1, kappa 1.5, 10 shares ahead at most, pair at 97). |
| `micro-price` | Bids one cent under the price that the sizes at the top of the book point to. |
| `pair-with-asks` | `two-sided`, plus asks on what it holds, 2 cents over the average price paid. |
| `split-and-quote` | `pair-with-asks`, after splitting 10 dollars into pairs when the market opens. |
| `fair-quotes` | In the last minute, bids one cent under the fair price when the book is 5 cents or more away from it. |
| `follow-binance` | `two-sided`, but a Binance move of 5 basis points in 2 seconds removes the bid on the side it hurts for 1.5 seconds. |
| `late-favorite` | In the last 3 minutes, bids for a side at 75 cents or more, judged by the book, then by the fair price in the last minute. Each oracle move cancels the losing side for half a second. Quotes every 250 ms only. |
| `sell-inventory` | Splits 20 dollars and offers both sides 2 cents over their fair price. Never bids. |
| `ladder` | `two-sided` on three prices: the best bid, 1 and 2 cents under it. |
| `split-pairs` | Splits 100 dollars and offers both sides at the best ask. Quotes every 500 ms only. |
| `taker-exit` | `two-sided`. In the last minute, when more than 10 shares have no pair and the loss is 3 cents or less, sells 5 of them at once. Once per side and market. |
| `learned-zones` | `two-sided`, but it stops bidding in a zone of time left and price where, after 5 results, buying has lost money. It learns during the run only. |

Splits are only made in the first minute of a market, with what money is left, and not
under 10 dollars.

The other strategies are in families. `--list` shows them.

| Family | Count | What it tries |
|---|---|---|
| `core` | 25 | five ways to price, each with different times to quote again |
| `reference` | 4 | the inventory style with one thing changed |
| `timing` | 17 | when to quote, and what changes late in a market |
| `depth` | 11 | how far from the best bid, and how often |
| `limits` | 22 | what bounds the bids |
| `exits` | 4 | selling a large excess at once near the end |
| `fair-price` | 21 | prices worked out from the oracle |
| `favorites` | 36 | bids on one side only |
| `sales` | 7 | splitting dollars into pairs and only selling |
| `zones` | 10 | bids allowed only at some prices |
| `learned` | 8 | stopping where buying has lost money |
| `ladders` | 28 | several bids, a pace, a size or a direction |
| `binance` | 55 | reacting to Binance moves, or reading its price ahead of the oracle |
| `pair-seller` | 111 | selling both sides of split pairs, with guards and price floors |

## How orders are filled

The simulator only sees the public book and the public trades, so it has to guess when our
order would have been filled.

- **Delays.** An order waits in the book 130 ms after the decision: 50 ms to get there and
  80 ms to be live. A cancellation takes 250 ms, and the order can still be filled until
  then.
- **Never taking.** If the price has moved so that an arriving order would trade at once,
  it is refused.
- **Queue.** A new order goes behind all the shares shown at its price, counting the
  mirrored level of the other token (a bid at 40 cents on Up is an ask at 60 on Down).
  Trades at our price serve the queue first. When the level gets smaller than what was in
  front of us, we move up.
- **Empty price.** At a price where nobody waited, 20 shares are assumed to arrive before
  ours.
- **Trading through.** A trade past our price (under our bid, or over our ask) fills our
  order without any queue, up to the size of the trade.
- **Both tokens.** Each trade is also read from the side of the other token.
- **Money.** A purchase that costs more than the money left is ignored. It is written once
  per market.
- **Taking.** A sale at once walks down the bids, only as far as they go.
- **Fees.** Taking costs `0.07 * price * (1 - price)` per share. A filled waiting order
  gets back 20 % of that amount.
- **Lost connection.** Every order is cancelled and nothing is quoted until a new book
  arrives.

## How a market ends

Three seconds before the end, each pair of one Up and one Down share becomes a dollar
again. What is left waits for the result. A few seconds after the end, the official 60
second average gives a first result: Up wins when the average at the end is at or above
the one at the start. The official result of the market then confirms or corrects it.
Without any result after an hour, what was left is counted as lost.

The average at the start is only known when the program was running at that moment, so the
first market of a run may have no fair price and no first result.

## The fair price

The chance that Up wins. Before the last minute, it compares the last oracle price with
the price to beat, given how much the price moves. In the last minute, the part of the
final average that is already known counts for what it is.

## The two bots

Both trade the 5 minute markets. `updown-maker` leaves orders waiting in the book.
`updown-taker` takes what is offered, on Bitcoin only.

### Try them on paper

Without `--real` everything is simulated. The data is live, no key is needed and no order
is sent.

```sh
./rust/target/release/updown-maker --strategy skew
./rust/target/release/updown-taker
```

A waiting order is filled by the rules of [How orders are filled](#how-orders-are-filled),
with no rebate. An order that takes trades 200 ms after the decision, against the book as it
is then. A winning share pays a dollar once the market has its official result. Without any
result after an hour, it is counted as lost. A simulation keeps nothing from one run to the
next.

### Options of both

| Flag | Meaning | Default |
|---|---|---|
| `--real` | send real orders with real money | off |
| `--max-order` | largest purchase, in dollars | none, required with `--real` |
| `--max-market` | most spent in one market | none, required with `--real` |
| `--max-day` | most spent in one day | none, required with `--real` |
| `--max-loss` | loss in one day that stops the program | none, required with `--real` |
| `--runs-dir` | where the runs are written | `data/runs` |

On paper the limits apply too when you give them, counted from the start of the run.

Each run writes `state.json` and `events.jsonl` in `data/runs/maker/<start time>/` or
`data/runs/taker/<start time>/`, as described in [`docs/bot-files.md`](../docs/bot-files.md).

### Stop

Press Ctrl+C, close the terminal, or create a file named `stop` in the folder of the run.
The program then cancels every order and waits for the exchange to confirm. If it cannot,
it says so: look at your open orders on the exchange.

It also stops by itself when the loss limit of the day is reached, or after an internal
error.

No order is sent on old data. The maker cancels its orders when the book has been silent
for 20 seconds, and the taker sends nothing on a book older than 3 seconds. With real money,
the same happens when the exchange has not answered about the account for 15 seconds.

### Trade with real money

Set the keys as environment variables. The programs read them from nowhere else and never
print them.

| Variable | What it is |
|---|---|
| `UPDOWN_PRIVATE_KEY` | the private key that signs the orders, required |
| `UPDOWN_WALLET` | address of the wallet that holds the money, if it is not the key's own |
| `UPDOWN_SIGNATURE` | `eoa`, `proxy`, `safe` or `deposit`, or their numbers, 0 to 3. Default: `deposit` when `UPDOWN_WALLET` is set, else `eoa` |
| `UPDOWN_API_KEY`, `UPDOWN_API_SECRET`, `UPDOWN_API_PASSPHRASE` | API credentials, all three or none. Without them they are made from the private key |

```sh
./rust/target/release/updown-taker --real --max-order <dollars> --max-market <dollars> --max-day <dollars> --max-loss <dollars>
```

Before the first order, the program:

1. checks that no other real program of the same kind runs for the wallet;
2. reads what was already spent and lost today;
3. asks the exchange whether trading is allowed from here, and stops if it is not or if
   there is no answer;
4. shows the strategy and the limits, and waits until you type `trade real money`. It needs
   a terminal for that, and no option skips it;
5. reads what the wallet holds in the open market. The maker first cancels the orders left
   there.

Limits:

- A day is a day in universal time (UTC).
- An order over a limit is refused. It is never made smaller.
- A purchase counts with its fee. A purchase of 1.10 dollars by the taker counts as 1.18.
- Money that comes back from a sale or a won market does not lower what was spent.
- The loss counts what was paid, what came back, and what is held at the best bid.
- The day's spending is kept in the `.updown` folder of your home folder, so a restart
  remembers it.

An order that gets no answer counts as sent. It is forgotten only if the exchange still shows
nothing of it 10 seconds later. It is never sent a second time.

Know this before you start:

- Give each bot its own wallet, and do not trade on it by hand. Each program counts only its
  own spending, and the maker cancels orders it does not know on its markets.
- While the maker runs, it sends the exchange a regular heartbeat. When the heartbeat stops,
  for any reason, the exchange cancels the open orders of the account.
- The program does not redeem the winning shares. If Polymarket has not paid them, do it on
  the site.
- `mix` splits and merges with real money. `harvest`, `harvest-avellaneda` and `duo` merge
  too when the relayer keys are set, and keep their pairs otherwise. See below.

### Split and merge with real money

The maker signs neither. It runs the `updown` command of the Python package
(`pip install ".[real]"`), which needs an account opened with an email
(`UPDOWN_SIGNATURE` `deposit`) and the relayer keys of Polymarket in `UPDOWN_RELAYER_KEY`
and `UPDOWN_RELAYER_ADDRESS`.

| Flag of the maker | Meaning | Default |
|---|---|---|
| `--updown` | path of the `updown` command | `updown` |
| `--data` | folder where that command keeps its files | `data` |

- The maker refuses to start, before it asks anything, if the command is missing or too old,
  or if `mix` is chosen and the keys above are not set.
- After you typed the phrase of the maker, `updown permit` asks for it once more. It allows
  splits up to your `--max-day` for 12 hours. Its token stays in memory.
- With `mix`, 20 dollars are split when a market opens, once per market, also after a
  restart. As on paper, 5 pairs or more are merged back at the next quote, the split ones
  too.
- A split counts in the four limits before it leaves, like an order: `--max-order` must be
  20 or more. A merge gives the dollars back, but does not lower what was spent. So `mix`
  uses 20 dollars of `--max-day` in each market.
- One split or merge is made at a time, in 2 minutes at most, without holding up the quotes.
  The shares are counted after a look at the account.
- A refusal counts nothing. A refused merge is asked again after 30 seconds.
- Without a clear answer, a split counts as spent, and nothing more is split or merged in
  that market. Nothing is sent a second time.
- When the permit ends, splits and merges are refused until you start the maker again.
- Give each maker its own `--data` folder: a new permit replaces the one before. While
  `updown trade --real` or `updown closing --real` uses the folder, they are refused.

### Strategies of the maker

```sh
./rust/target/release/updown-maker --list
```

| Flag | Meaning | Default |
|---|---|---|
| `--strategy` | id of the table below | `spread-3` |
| `--asset` | `btc`, `eth`, `sol`, `xrp`... The oracle and Binance prices follow it | `btc` |
| `--size` | shares of one order, 5 at least | `5` |
| `--tape <file>` | also write what the public feeds send, for `updown-maker-sim replay` | off |

Unless the table says otherwise, a strategy bids at the best bid on Up and on Down when the
spread is 2 cents or more, stops buying a side that is 15 shares ahead, pays 97 cents at
most for a pair, and quotes again at each book change and every second. It cancels
everything in the last 12 seconds of a market. "Oracle cancel" means that an oracle move
removes the bid it hurts for half a second.

| Id | What it does |
|---|---|
| `spread-3` | Spread of 3 cents or more, no share limit. Oracle cancel. |
| `penny-in` | One cent over the best bid, spread of 3 cents, no share limit, every 250 ms only. Oracle cancel. |
| `skew` | The rules above, with oracle cancel. |
| `two-sided` | No share limit. Oracle cancel. |
| `avellaneda` | Avellaneda and Stoikov: bids lean away from the inventory and widen with the volatility. Any spread, no share limit, no pair limit. |
| `harvest` | Like `skew`, and merges pairs back into dollars. |
| `harvest-avellaneda` | Avellaneda and Stoikov, 10 shares ahead at most, and merges pairs. |
| `duo` | Like `harvest`, plus asks on what it holds, 2 cents over the average price paid. In the last 90 seconds, a side under 40 cents is offered just over the best bid. |
| `mix` | Like `duo`, after splitting 20 dollars into pairs when a market opens. |
| `anchor` | In the last minute, bids one cent under the fair price of the oracle. Before, one cent under the middle of the book. |
| `anchor-slow` | Like `anchor`, quoting every second and when the price weighted by sizes moves a cent. |
| `skew-patient` | The rules above, quoting every second and when the price weighted by sizes moves a cent. |
| `skew-no-oracle` | The rules above, without oracle cancel. |
| `step-in` | One cent over the best bid. |
| `step-in-lead` | Like `step-in`, but a Binance move of 5 basis points in 2 seconds leaves only the favored side. |
| `refill` | Bids one cent lower for each order already bought on that side. |

### The taker

It watches the Binance futures price of Bitcoin. When it moves by 1 to 50 basis points
within a quarter of a second and the book has not followed, a learned model
([`model.json`](crates/taker/model.json)) says how much a share of the favored side should
gain. It buys for 1.10 dollars when:

- the expected gain is 4 cents a share or more;
- 30 seconds or more are left;
- the ask is between 10 and 65 cents.

The limit price is the ask plus a quarter of the expected gain, 10 cents more at most. It
sends at most 40 orders per market, holds at most 40 dollars in shares not yet paid out, and
waits for the answer to a purchase before buying the same side again.

`--exit` says when shares are sold before the end:

| Value | Rule |
|---|---|
| `overvalued` | default: the bid, fee paid, is 12.5 cents or more over the fair chance, 2 seconds or more after the purchase |
| `low-chance` | the fair chance of the side is 15 % or less, 3 seconds or more after the purchase |
| `hold` | never |

A sale has a lowest price: after the fee, a share must bring at least its fair chance, plus
12.5 cents with `overvalued`. Nothing new is sold in the last 3 seconds.

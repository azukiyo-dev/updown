# The files a bot writes

Every bot that runs in its own program, in Python or in Rust, writes the same two files.
The Bots page only reads them, so it can show any bot, even one you write yourself. The
paper bots started from the page are the only exception: they live in `data/paper.json`.

They go in `data/runs/<bot>/<run>/`, where `<run>` is the start time, for example
`data/runs/maker/20260821-140500/`.

Times are in milliseconds since 1970, prices go from 0 to 1, and money is in dollars.

## state.json

The bot replaces it about once per second. Write a temporary file first, then rename it,
so that nobody reads half a file.

| Field | Meaning |
|---|---|
| `schema` | `1` |
| `bot` | the program: `live`, `maker-sim`, `maker` or `taker` |
| `mode` | `paper` (no order is sent) or `real` |
| `status` | `running`, `stopped`, or `halted` when a limit was reached |
| `reason` | why it stopped, or `null` |
| `pid`, `started`, `time` | process id, start time, time of this file |
| `market` | the market it follows now: `slug`, `asset`, `minutes`, `start`, `end`, or `null` |
| `feeds` | age of the last message of each feed in milliseconds, for example `{"book": 40}` |
| `limits` | list of `{"name", "used", "max"}`, for example `{"name": "Lost today", "used": 4.1, "max": 20}` |
| `strategies` | list, see below |

These are optional. The page shows them when they are there: in `market`, `strike`, `price`,
`binance`, `fair` (chance of Up), `chance` (the same, with the caution of the strategy),
`bids` and `asks` (the three best levels of Up, as `[price, shares]`).

Each strategy has:

| Field | Meaning |
|---|---|
| `id`, `name`, `about` | a short id, its name, and one sentence that explains it |
| `kind` | `price` (follows the price) or `making` (market making) |
| `settings` | its settings, name and value |
| `cash`, `profit`, `fees` | money left, profit since the start, fees paid |
| `trades`, `won`, `lost` | orders filled, markets won, markets lost |
| `open` | what it holds: list of `{"side", "shares", "price"}` |
| `orders` | orders waiting in the book: list of `{"side", "action", "price", "shares"}` |
| `curve` | profit over time: list of `[time, profit]`, 300 points at most |

`side` is `up` or `down`, `action` is `buy` or `sell`. For a pair, `side` is `both` and
`action` is `split` or `merge`.

Optional too: `sending` (orders not answered yet, like `orders`), `entries`, `at_bid` (what
the shares would bring now), `waits` (what the strategy waits for: list of `{"name", "want",
"now", "met"}`) and `windows` (when it buys, as `[from, to]` in seconds left).

## events.jsonl

One line per event, only added, never changed.

| Field | Meaning |
|---|---|
| `time`, `strategy`, `market` | when, id of the strategy, slug of the market |
| `kind` | `order`, `fill`, `cancel`, `refused`, `settled`, `stopped` or `note` |
| `side`, `action`, `price`, `shares`, `fee` | for an order or a fill |
| `profit` | for `settled` and for a sale |
| `delay` | time between the decision and the answer, in milliseconds |
| `quote` | for an order, the best price in the book when it was decided |
| `fair` | for an order, the chance from 0 to 1 that this side wins, as the strategy saw it |
| `text` | anything a human should read |

A bot never writes a key, a password or a wallet address in these files.

## points.jsonl

Optional. One line per second while a market is open, to draw it again later: `time`,
`market`, `price`, `strike`, `bid` and `ask` (of Up), `fair`, `binance`. It grows by about
13 MB per day.

`updown trade` also writes its warnings in `log.txt`, while the live screen is on.

## stop

To stop a bot, create an empty file named `stop` in its folder. It looks for it every
second, cancels its orders and ends.

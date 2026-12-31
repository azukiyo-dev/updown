<h1>
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/images/banner-light.svg">
    <img src="docs/images/banner-dark.svg" width="100%" alt="updown: watch, record, test and trade the 5 and 15 minute Up or Down markets of Polymarket">
  </picture>
</h1>

Will Bitcoin be higher or lower in five minutes? Polymarket opens a market on that
question every five minutes, all day long, and does the same for six other coins.

updown follows these markets live, records them, and gives you a place to try your ideas:
on past markets first, then live with pretend money, and with real money if you want to.
The same strategy file works in all three.

## Try it now

You need Python 3.10 or newer.

```
git clone https://github.com/azukiyo-dev/updown
cd updown
pip install .
updown demo
```

Open http://localhost:8780. The demo replays two days of real Bitcoin markets on your
computer: no account, no key, no connection needed. Then follow the live markets:

```
updown run
```

## See what decides the market

![The Markets page: the price of Bitcoin against the price to beat, the price of Up, and the order book](docs/images/markets.png)

The result does not depend on the last price, but on the **average of the last minute**.
So the page shows what counts: how far the coin is from the price to beat, what Up and Down
cost, and the fair price, the dotted line. It is computed from the seconds of the average
that are already known and from how much the coin moves.

## Test a strategy in a few seconds

![The Strategies page: the settings on the left, the profit of three tests on the right](docs/images/strategies.png)

Pick one of the [27 strategies](docs/strategies.md), move the sliders, and compare your tests
side by side. The test uses the real order books, second by second: your order arrives a bit late, pays the
fee, and only gets the shares that were really for sale.

Click a market to see what happened in it. Here, sellers suddenly pushed Up from 95 to 50
cents while most of the average was already known. The strategy bought twice, and Up won:

![One market replayed: the price of the coin, the price of Up, and the two orders](docs/images/replay.png)

You can also [write your own strategy](docs/write-a-strategy.md) in about twenty lines of
Python.

## Let it search for you

![Search good settings: the best combinations, with their result on the markets kept apart](docs/images/search.png)

updown tries hundreds of settings and ranks them on the oldest markets. The last ones are
kept apart, to see if a good result holds on markets it never saw. Then **Is it luck?** puts
it through seven tests. See [find good settings](docs/find-settings.md).

## Let the bots play

![The Bots page: one lane per bot, with its profit on the same time scale](docs/images/bots.png)

Start as many paper bots as you like. They play the live markets with pretend money, and
you see what each one holds, what it just did, and what it earned. **Follow in detail** opens
one bot in full: its profit by day and by hour, its delays, and the chance it announced
against what happened.

![A bot followed in detail: the open market, what it waits for, and its results](docs/images/follow.png)

The page shows the other programs of updown too, and can stop them:

- a **simulator of market making** in Rust, with 372 strategies that wait in the order book
  instead of taking what is there. They are sorted by family, and you choose which to try
- the **real bots**, with limits you choose for each order, each market, each day, and for
  what they may lose in a day. They only start by hand, from a terminal. See
  [real money](docs/real-money.md).

## Learn from any wallet

![The Wallets page: the profit of a wallet, and where its money comes from](docs/images/wallets.png)

Paste the address of a Polymarket wallet. updown reads its public trades and tells you what
it made after fees, at which prices it buys, how long before the end, and if it waits in the
book or takes what is there.

## Other markets

![The Weather page: the ranges that are already dead or almost certain in a city](docs/images/weather.png)

The menu More has five other tools: the temperature markets of 27 cities, the earthquakes of
the week, the markets that pay you to leave orders, the wallets that really win, and what
orders waiting in the queue would have earned. See [the More pages](docs/more-pages.md).

## Commands

| Command | What it does |
| --- | --- |
| `updown demo` | the page, with two days of recorded markets. `--speed 10` to go faster |
| `updown run` | the page, live, and records every market. `--markets btc-5 eth-15` to choose |
| `updown backtest fair-price` | tests a strategy in the terminal, add `--demo` to use the recording |
| `updown search fair-price` | tries many settings and checks the best ones |
| `updown check fair-price` | tests if a good result could be luck |
| `updown strategies` | the strategies, their settings and their presets |
| `updown trade fair-price` | one strategy alone, on paper, or for real with `--real` |
| `updown closing` | one waiting order on the winner, just before the end |
| `updown split` and `updown merge` | dollars into pairs of Up and Down, and back |
| `updown permit` | lets another program split for a few hours |

`updown <command> --help` shows all the options.

## To know more

- [How it works](docs/how-it-works.md): the rules of the markets, the fair price, and how an
  order is simulated
- [The strategies](docs/strategies.md): what each one does
- [Write a strategy](docs/write-a-strategy.md)
- [Find good settings](docs/find-settings.md): the search, and the tests against luck
- [The More pages](docs/more-pages.md): weather, earthquakes, rewards, smart money, queue
- [Real money](docs/real-money.md): the limits, the keys, and what happens when something breaks
- [The Rust programs](rust/README.md): the simulator of market making and two faster bots
- [The files of the bots](docs/bot-files.md), to show your own bot on the page

## Good to know

- **Everything stays on your computer.** The page is only open to you, the keys are never
  written anywhere, and nothing is sent to anyone but the sites the data comes from:
  Polymarket, Binance, and two public services for the weather and the earthquakes.
- **A test is not a promise.** The past markets are real, but the next ones will be
  different, and other people play too. Try on paper before anything else, and never play
  with money you need.
- **Polymarket is not open everywhere.** The real bots check it when they start, and stop if
  you cannot trade from where you are.

## Contributing

```
pip install -e ".[dev,real]"
ruff check . && ruff format --check . && pytest
```

The tests never use the network. For the Rust part, run `cargo test` in the `rust` folder.

## License

[MIT](LICENSE). The font of the page is [Archivo](https://github.com/Omnibus-Type/Archivo),
under the [SIL Open Font License](src/updown/web/static/OFL.txt). updown is not affiliated
with Polymarket.

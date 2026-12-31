# Real money

`updown trade` lets one strategy play alone. By default it is a rehearsal: everything is the
same as in reality, but no order leaves your computer.

```
updown trade "fair-price:Five orders" --market btc-5 --max-order 5 --max-market 15 --max-day 50 --max-loss 20
```

Start there, and leave it running for a few days. Its lane is on the Bots page of
`updown run`, in another terminal, with its limits and a button to stop it.

The terminal shows a live screen: the money, the limits, the delays, the open market with its
two books, what the strategy waits for, and the last events. Add `--plain` to get one line
per event instead. On the Bots page, **Follow in detail** shows how well the orders were
executed, the chance the bot announced against what happened, and the profit by day and by
hour.

## The limits

All four are required, on paper too.

| Option | What it limits |
| --- | --- |
| `--max-order` | one order. A strategy that wants more gets this much |
| `--max-market` | what is spent in one market |
| `--max-day` | what is spent in one day, UTC |
| `--max-loss` | what can be lost in one day, UTC |

A purchase that would pass one of them is not sent. For the last one, updown counts what is
already lost, plus everything still open as if it were lost too. When it is reached, the
bot stops buying, waits for its open markets to end, and quits.

What was spent and lost today is in `data/real/ledger.json`, written before each order
leaves. Starting the bot again does not reset it.

`--money 100` makes the strategy play as if you only had $100. Without it, it counts on the
whole wallet, and the percentages of the strategy are taken from that.

## The keys

```
pip install ".[real]"
```

The bot needs the private key of your account and the address of your Polymarket wallet. It
asks for both when it starts, and what you type is not shown. You can also give them in
`UPDOWN_PRIVATE_KEY` and `UPDOWN_WALLET`, two environment variables.

updown never writes them, in a file or in a message. Still, whoever has this key has your
money: use a wallet made for this, with only what you accept to lose in it, on a computer you
trust.

`UPDOWN_SIGNATURE` says how your account signs. The default, 3, is for an account opened with
an email. For the others, see the
[documentation of Polymarket](https://docs.polymarket.com).

## Start

Add `--real` to the same command. Before anything else, the bot checks that:

- Polymarket accepts orders from where you are
- your account answers, has money, and is ready to trade
- the clock of your computer is right
- no other real bot is running here

Then it shows the strategy and the limits, and waits for you to type `trade real money`. No
option skips this question, and it cannot be started without a terminal.

## When something breaks

- **An order gets no answer.** It may have been executed, so it is never sent again. The bot
  looks at the trades of your account until it finds it, or until the market is over, and
  buys nothing else in that market.
- **The book or the oracle goes silent.** The bot decides nothing until they are back.
- **The bot stops, or the computer turns off.** The shares stay in your account.
  If your side wins and the money does not arrive by itself, redeem them on the site. `updown
  trade` never leaves an order waiting in the book. At the next start, it reads your account
  to find what it held.
- **You want to stop.** Ctrl+C, or the button on the Bots page. It does not sell what it
  holds: sell it on the site if you do not want to wait for the end of the market.

Do not trade the same markets by hand with the same wallet: the bot would take your trades
for its own.

## Split and merge

A split turns $1 into one Up and one Down. A merge turns them back. It goes through the
relayer of Polymarket, without gas, and needs an account opened with an email
(`UPDOWN_SIGNATURE` 3). Set `UPDOWN_RELAYER_KEY` and `UPDOWN_RELAYER_ADDRESS`, or type them
when asked. A split counts in your limits like a purchase. If no answer comes, the bot looks
at your account and never sends it twice.

By hand:

```
updown split btc-5 10
updown merge btc-5 10
```

They only say what they would do. Add `--real` to send. The first time, try with $1.

For another program: `updown permit --max 100` lets it split up to $100 for 12 hours without
asking again. It gives a token to put in `UPDOWN_PERMIT`.

## The closing bid

Just before the end, when the average is known, `updown closing` leaves one purchase waiting
on the side that has won, at 0.991 to 0.994. Each share it gets is worth $1. Nobody knows how
many it will get.

```
updown closing --market btc-5 --max-order 100 --max-market 100 --max-day 500 --max-loss 100
```

This is on paper. Add `--real` for real orders. The bid is cancelled 95 seconds after the
end, and when you stop the bot. If it cannot be cancelled, the bot says so: cancel it on the
site. `closing --real` and `trade --real` cannot run together.

## The two bots in Rust

[updown-maker and updown-taker](../rust/README.md#the-two-bots) have the same four limits, the
same variables for the keys and the same phrase to type, with other strategies: one waits in
the book on both sides, the other reacts to Binance as fast as it can.

A few things are different:

- An order over a limit is refused instead of being made smaller.
- The maker leaves orders waiting in the book. It cancels them when it stops, and Polymarket
  does it too if the program disappears.
- Four strategies of the maker split or merge with your money, through `updown split` and
  `updown merge`. It asks you for a permit when it starts. See
  [Split and merge with real money](../rust/README.md#split-and-merge-with-real-money).
- Each program counts only what it spends itself. Give each bot its own wallet.

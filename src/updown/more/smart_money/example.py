"""An invented Smart money for the demo: four days of trades. No wallet here is real.

The trades go through the same reading, storage and ranking as the real ones.
"""

from __future__ import annotations

from datetime import datetime, timezone
from random import Random

from updown.more.smart_money import archive, feed, positions, results

HOUR, DAY = 3600, 86400
DONE, OPEN = 36, 5  # markets with a result, and still running
FOLLOWED = 1, 5, 15, 30  # seconds after a trade where someone else trades too

QUESTIONS = (
    "Will Northgate beat Harbor City in the cup?",
    "Will the Lisbon high reach 25 degrees on Monday?",
    "Will the river bridge open before spring?",
    "Will the Lynx win the cup final?",
    "Will the city budget pass this week?",
    "Will the comet probe launch before Friday?",
    "Will it snow in Oslo on Sunday?",
    "Will the Orchard film top the box office?",
    "Will the Falcons win by 7 or more?",
    "Will the harbor strike end before Thursday?",
    "Will the new tram line open in March?",
    "Will the Rovers draw on Sunday?",
    "Will the Madrid high reach 30 degrees on Friday?",
    "Will the council vote for the park plan?",
    "Will the Otters reach the semi-final?",
    "Will the chip maker report before the 10th?",
    "Will it rain in Dublin on Saturday?",
    "Will the marathon record fall this year?",
)
STILL_ASKED = (
    "Will Harbor City win the league?",
    "Will the Lisbon high reach 22 degrees on Tuesday?",
    "Will the port reform pass in January?",
    "Will the Comets sweep the series?",
    "Will the probe reach orbit before February?",
)


def address(head: int, tail: int) -> str:
    return f"0x{head:04x}{'0' * 32}{tail:04x}"


# Each invented wallet: its address, and how it ends in its markets (w won, l lost).
EARLY = address(0x3F1A, 0x9C2E), "wwwlwwwwlwwwwlww"  # buys well before the price moves
STEADY = address(0x8B40, 0x11D7), "wwlwwwwlwwwlw"  # the same on other markets, larger
QUICK = address(0xD2C7, 0x5A09), "wwwwwwwwlww"  # buys just before the price jumps
ONE_HIT = address(0x5E90, 0xB3F4), "wwlwlwwlwlwwl"  # one very large win
FADING = address(0xA714, 0x2D68), ""  # won early, then lost
NEWCOMER = address(0x1C55, 0xE0AB), "www"
SPLITTER = address(0xF06D, 0x7741), "llllll"


def fill(store, now: float) -> list:
    """Write the invented days into the store. Returns the latest trades, the newest first."""
    world = _World(int(now))
    world.markets()
    world.wallets()
    world.crowd()
    trades, _ = feed.sort_rows(world.rows)
    trades.sort(key=lambda t: -t.ts)
    store.add_trades(trades)
    for market in world.all:
        found = results.read_market(world.answer(market), now)
        store.save_markets([found], [market["cid"]], int(now))
    world.holdings(store)
    with store.open() as con:  # it was still confirmed a few hours ago
        con.execute(
            "INSERT OR REPLACE INTO history SELECT id, ?, 2.84, 612.0, 340.0 "
            "FROM wallets WHERE addr = ?",
            (int(now) - 3 * HOUR, FADING[0]),
        )
    archive.move(store, now, least=1)
    return trades[:120]


class _World:
    def __init__(self, now: int):
        self.now, self.random, self.rows = now, Random(7), []
        self.done, self.open = [], []

    @property
    def all(self) -> list:
        return self.done + self.open

    def markets(self) -> None:
        first = self.now - 4 * DAY
        for n in range(DONE):
            coin = n % 2 == 0
            life = 900 if coin else 6 * HOUR
            start = first + n * (4 * DAY - 8 * HOUR) // DONE
            start -= start % 900
            self.done.append(self._market(n, coin, start, life, self.random.randrange(2)))
        for n in range(OPEN):
            start = self.now - (20 - 3 * n) * HOUR
            self.open.append(self._market(DONE + n, False, start, 2 * DAY + n * HOUR, None))

    def _market(self, n: int, coin: bool, start: int, life: int, winner: int | None) -> dict:
        if coin:
            begin = datetime.fromtimestamp(start, timezone.utc)
            end = datetime.fromtimestamp(start + life, timezone.utc)
            day = f"{begin:%b} {begin.day}"
            title = f"Bitcoin Up or Down, {day}, {begin:%H:%M} to {end:%H:%M} UTC"
            slug, names = f"btc-updown-15m-{start}", ("Up", "Down")
        else:
            title = STILL_ASKED[n - DONE] if winner is None else QUESTIONS[n // 2]
            slug, names = f"invented-{n}", ("Yes", "No")
        return {
            "cid": f"0xexample{n:04d}", "slug": slug, "title": title, "names": names,
            "start": start, "life": life, "winner": winner, "coin": coin,
            "first": round(self.random.uniform(0.38, 0.62), 2),
        }  # fmt: skip

    def price(self, market: dict, outcome: int, time: float) -> float:
        """The price of a side: it moves slowly first, then fast towards the result."""
        share = max(0.0, min(1.0, (time - market["start"]) / market["life"]))
        winner = market["winner"]
        aim = 0.5 if winner is None else (0.97 if winner == 0 else 0.03)
        price = market["first"] + (aim - market["first"]) * share**2
        return round(price if outcome == 0 else 1 - price, 3)

    def trade(self, wallet, market, outcome, side, size, price, time) -> None:
        time = int(min(time, self.now - 1))
        self.rows.append(
            {
                "proxyWallet": wallet,
                "conditionId": market["cid"],
                "side": side,
                "outcomeIndex": outcome,
                "outcome": market["names"][outcome],
                "size": size,
                "price": max(0.01, min(0.99, price)),
                "timestamp": time,
                "slug": market["slug"],
                "title": market["title"],
                "transactionHash": f"0x{len(self.rows):064x}",
                "asset": f"{market['cid']}-{outcome}",
            }
        )

    def stranger(self) -> str:
        return address(0xC0DE, self.random.randrange(900))

    def buy(self, wallet, market, outcome, share, size, later=None, pieces=2) -> None:
        """A wallet buys, then others trade the same side. `later` is the price they pay."""
        time = market["start"] + int(share * market["life"])
        price = self.price(market, outcome, time)
        for piece in range(pieces):
            part = round(size / pieces, 1) + piece
            self.trade(wallet, market, outcome, "BUY", part, price, time)
        for lag in FOLLOWED:
            paid = later or self.price(market, outcome, time + lag)
            self.trade(self.stranger(), market, outcome, "BUY", 25, paid, time + lag)

    def follow(self, wallet, market, number, share, size, pieces=2, later=None) -> None:
        """Buy the side that `wins` says, for the market number `number`."""
        address_, wins = wallet
        right = wins[number % len(wins)] == "w"
        outcome = market["winner"] if right else 1 - market["winner"]
        self.buy(address_, market, outcome, share, size, later, pieces)

    def wallets(self) -> None:
        random = self.random
        coins = [m for m in self.done if m["coin"]]
        others = [m for m in self.done if not m["coin"]]
        for n, market in enumerate(self.done):
            self.follow(EARLY, market, n, random.uniform(0.08, 0.3), random.randrange(90, 260))
        for n, market in enumerate(others):
            size = random.randrange(250, 900)
            self.follow(STEADY, market, n, random.uniform(0.1, 0.35), size)
        for n, market in enumerate(coins):
            right = QUICK[1][n % len(QUICK[1])] == "w"
            jumped = 0.94 if right else 0.6
            size = random.randrange(150, 400)
            self.follow(QUICK, market, n, random.uniform(0.3, 0.5), size, later=jumped)
        for n, market in enumerate(self.done):
            size = 2600 if n == DONE - 5 else random.randrange(12, 30)
            share = 0.15
            if n == DONE - 5:
                self.buy(ONE_HIT[0], market, market["winner"], share, size, pieces=1)
            else:
                self.follow(ONE_HIT, market, n, share, size, pieces=1)
        for n, market in enumerate(self.done):
            early = n < DONE * 0.6
            right = n % 9 != 4 if early else n % 6 == 0
            outcome = market["winner"] if right else 1 - market["winner"]
            size = random.randrange(150, 300) if early else random.randrange(40, 90)
            self.buy(FADING[0], market, outcome, 0.2, size, pieces=1)
        for n, market in enumerate(others[-3:]):
            self.follow(NEWCOMER, market, n, 0.2, 800, pieces=9)
        for n, market in enumerate(others[:6]):
            self.follow(SPLITTER, market, n, 0.3, 60, pieces=4)
        for market in coins[-4:]:  # shares made by a split: sold, never bought
            for piece in range(3):
                time = market["start"] + 300 + piece
                self.trade(SPLITTER[0], market, 0, "SELL", 80, self.price(market, 0, time), time)
        for wallet, market, outcome, size, _ in self.held():
            share = random.uniform(0.2, 0.6)
            time = market["start"] + share * (self.now - market["start"])
            price = self.price(market, outcome, time)
            self.trade(wallet, market, outcome, "BUY", size, price, time)

    def held(self) -> list[tuple]:
        """What some of them hold now: wallet, market, side, shares, price paid."""
        a, b, c, d, e = self.open
        return [
            (EARLY[0], a, 0, 420, 0.41), (STEADY[0], a, 0, 1500, 0.44),
            (QUICK[0], a, 0, 610, 0.47), (ONE_HIT[0], a, 1, 90, 0.55),
            (EARLY[0], b, 1, 300, 0.36), (STEADY[0], b, 1, 900, 0.39),
            (QUICK[0], b, 0, 200, 0.66), (STEADY[0], c, 0, 700, 0.52),
            (EARLY[0], c, 0, 250, 0.49), (EARLY[0], d, 0, 180, 0.33),
            (NEWCOMER[0], e, 0, 2000, 0.58),
        ]  # fmt: skip

    def crowd(self) -> None:
        random = self.random
        for market in self.all:
            span = min(market["life"], self.now - market["start"])
            for _ in range(50):
                time = market["start"] + random.random() * span
                self._stranger_trades(market, time)
        for n in range(120):  # the last minutes, for the live list
            self._stranger_trades(random.choice(self.open), self.now - 3 - n * 7)

    def _stranger_trades(self, market: dict, time: float) -> None:
        random = self.random
        outcome = random.randrange(2)
        price = round(self.price(market, outcome, time) + random.uniform(-0.01, 0.01), 3)
        side = random.choice(("BUY", "BUY", "SELL"))
        self.trade(self.stranger(), market, outcome, side, random.randrange(5, 220), price, time)

    def answer(self, market: dict) -> dict:
        """What the markets page would say about it."""
        end = datetime.fromtimestamp(market["start"] + market["life"], timezone.utc)
        winner = market["winner"]
        if winner is None:
            now = self.price(market, 0, self.now)
            prices = [now, round(1 - now, 3)]
        else:
            prices = [1, 0] if winner == 0 else [0, 1]
        return {
            "conditionId": market["cid"],
            "question": market["title"],
            "slug": market["slug"],
            "outcomes": list(market["names"]),
            "outcomePrices": prices,
            "endDate": end.isoformat(),
            "closed": winner is not None,
        }

    def holdings(self, store) -> None:
        with store.open() as con:
            numbers = {a: i for a, i in con.execute("SELECT addr, id FROM wallets")}
        of_wallet: dict = {}
        for wallet, market, outcome, size, paid in self.held():
            price = self.price(market, outcome, self.now)
            row = {
                "conditionId": market["cid"], "outcomeIndex": outcome,
                "outcome": market["names"][outcome], "size": size, "avgPrice": paid,
                "curPrice": price, "currentValue": round(size * price, 2),
                "cashPnl": round(size * (price - paid), 2), "title": market["title"],
                "slug": market["slug"],
            }  # fmt: skip
            of_wallet.setdefault(wallet, []).append(positions.parse(row))
        for wallet, held in of_wallet.items():
            cash = self.random.randrange(400, 4000)
            value = round(sum(p.value for p in held) + cash, 2)
            store.save_positions(numbers[wallet], held, value, self.now)

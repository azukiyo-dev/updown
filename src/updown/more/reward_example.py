"""Invented markets for the demo, judged by the same rules as the real ones."""

from __future__ import annotations

from updown.more import reward_rules as rules

MARKETS = 1480  # that pay, in the whole invented platform
POOL = 38_200  # dollars a day, all of them together
TODAY = {"paris": {"max": 20.4, "min": 12.1, "unit": "C"}}

# title, pool, cents that count, smallest order, middle, shares at the best price,
# hours before the end, hours before the game
INVENTED = (
    ("Harbor Hawks vs. River Kings: will the Hawks win?", 900, 3.5, 50, 0.54, 2400, 9, 5),
    ("Northgate vs. Westfield: will Northgate win?", 750, 3.5, 50, 0.38, 900, 2, -0.5),
    ("Lakeside Owls vs. Iron Bears: will the Owls win?", 500, 4.5, 100, 0.61, 3100, 30, 26),
    ("Will the mayor keep office after the June vote?", 320, 3.0, 20, 0.92, 2600, 20, None),
    ("Will the highest temperature in Paris be 21°C on May 2?", 160, 4.5, 20, 0.33, 450, 9, None),
    ("Bitcoin Up or Down, 3:00 PM to 3:15 PM", 1100, 1.5, 50, 0.50, 9000, 0.2, 0.1),
    ("Will the city council pass the new transit law in May?", 260, 3.0, 20, 0.63, 800, 190, None),
    ("Will Northwind announce a new phone before July?", 90, 3.0, 20, 0.27, 350, 900, None),
    ("Will the museum report more than two million visitors?", 45, 4.5, 20, 0.44, 120, 700, None),
    ("Will it snow in Lisbon before March?", 130, 4.5, 20, 0.07, 600, 1300, None),
    ("Will the Green Valley bridge open by summer?", 75, 3.0, 20, 0.74, 260, 2100, None),
    ("Will a new record be set at the Alpine Marathon?", 40, 3.0, 20, None, 0, 420, None),
)


def example_rows(now: float) -> list[dict]:
    rows = []
    for number, invented in enumerate(INVENTED):
        title, pool, cents, smallest, mid, size, end, game = invented
        reward = rules.Reward(str(number), pool, cents / 100, smallest)
        starts = None if game is None else now + game * 3600
        market = rules.Market(title, str(number), now + end * 3600, starts)
        bids, asks = [], []
        if mid is not None:
            bids = [(round(mid - 0.01, 2), size), (round(mid - 0.02, 2), size * 2)]
            asks = [(round(mid + 0.01, 2), size), (round(mid + 0.02, 2), size * 2)]
        alert = rules.weather_alert(title, TODAY)
        rows.append(rules.line(reward, market, bids, asks, now, alert))
    return sorted(rows, key=lambda row: -row["exp_200"])

import asyncio

import aiohttp
import pytest

from updown.more import reward_rules as rules
from updown.more import services
from updown.more.reward_example import example_rows
from updown.more.rewards import Rewards

NOW = 1_800_000_000.0
HOUR = 3600


def test_an_order_scores_less_the_further_it_is():
    assert rules.score(0.03, 0.0, 100) == 100
    assert rules.score(0.03, 0.015, 100) == pytest.approx(25)
    assert rules.score(0.03, 0.04, 100) == 0
    assert rules.score(0.03, -0.001, 100) == 0


def test_the_share_of_the_pool():
    ours = rules.score(0.03, 0.005, 200)
    assert rules.share(0.03, 200, 0) == 1
    assert rules.share(0.03, 200, ours) == pytest.approx(0.5)
    assert rules.share(0.004, 200, 0) == 0  # our order would be too far to count


def test_small_orders_do_not_set_the_middle():
    bids = [(0.49, 5), (0.40, 100)]
    asks = [(0.50, 5), (0.44, 100)]
    mid, spread, competition = rules.measure(bids, asks, 0.03, 50)
    assert (mid, spread) == (pytest.approx(0.42), 4.0)
    wanted = rules.score(0.03, mid - 0.40, 100) + rules.score(0.03, 0.44 - mid, 100)
    assert competition == pytest.approx(wanted)


def test_a_book_with_only_small_orders_and_an_empty_side():
    mid, _, competition = rules.measure([(0.40, 5)], [(0.44, 5)], 0.03, 50)
    assert mid == pytest.approx(0.42) and competition == 0
    assert rules.measure([(0.40, 100)], [], 0.03, 50) == (None, None, 0.0)


def test_one_market_becomes_one_line():
    reward = rules.Reward("0x1", pool=300, max_spread=0.03, min_size=20)
    market = rules.Market("Will it happen? " + "x" * 100, "77", NOW + 90 * HOUR, None)
    line = rules.line(reward, market, [(0.41, 1000)], [(0.43, 1000)], NOW)
    assert line["title"] == ("Will it happen? " + "x" * 100)[:90]
    assert (line["mid"], line["spread_c"], line["max_spread_c"]) == (0.42, 2.0, 3.0)
    # Sell Yes one cent above the middle, and No one cent above its own middle.
    assert (line["ask_yes"], line["ask_no"]) == (0.43, 0.59)
    competition = 2 * rules.score(0.03, 0.01, 1000)
    share = rules.share(0.03, 200, competition)
    assert line["part_200_pct"] == round(100 * share)
    assert line["exp_200"] == round(share * 300, 1)
    assert line["exp_min"] == round(rules.share(0.03, 20, competition) * 300, 1)
    assert not line["book_empty"]


def test_an_empty_book_is_said():
    reward = rules.Reward("0x1", pool=300, max_spread=0.03, min_size=20)
    market = rules.Market("Will it happen?", "77", None, None)
    line = rules.line(reward, market, [], [], NOW)
    assert line["book_empty"] and line["mid"] is None and line["ask_yes"] is None
    assert line["part_200_pct"] == 100 and line["kind"] == "calm"


@pytest.mark.parametrize(
    "title, mid, end, game, kind",
    [
        ("Highest temperature in Paris be 21°C on May 2?", 0.5, 10, 5, "weather"),
        ("Bitcoin Up or Down, 12:00 to 12:05", 0.5, 1, 1, "crypto"),
        ("Hawks vs Kings", 0.5, 30, 3, "sport-pre"),
        ("Hawks vs Kings", 0.5, 3, -1, "sport-live"),
        ("Will the bill pass?", 0.9, 30, None, "favorite"),
        ("Will the bill pass?", 0.1, 30, None, "favorite"),
        ("Will the company announce it?", 0.5, 30, None, "news"),
        ("Will the company announce it?", 0.9, 72, None, "news"),
        ("Will it snow in June?", 0.9, 72, None, "calm"),
        ("Hawks vs Kings", 0.5, -1, -3, "calm"),  # the game is over
    ],
)
def test_the_kind_of_a_market(title, mid, end, game, kind):
    at = [None if hours is None else NOW + hours * HOUR for hours in (end, game)]
    assert rules.classify(title, mid, *at, NOW)[0] == kind


def test_what_is_advised():
    soon = NOW + HOUR
    assert "No" in rules.classify("Will it pass?", 0.1, soon, None, NOW)[1]
    assert "Yes" in rules.classify("Will it pass?", 0.9, soon, None, NOW)[1]
    assert "game starts" in rules.classify("Hawks vs Kings", 0.5, soon, soon, NOW)[1]
    alert = "Close: highest so far 20.4"
    title = "Highest temperature in Paris be 21°C on May 2?"
    assert rules.classify(title, 0.5, soon, None, NOW, alert) == ("weather", alert)


def ask_weather(title, **today):
    return rules.weather_alert(title, today)


def test_a_range_already_passed_is_lost():
    paris = {"max": 23.0, "min": 9.0, "unit": "C"}
    title = "Highest temperature in Paris be 21°C on May 2?"
    assert ask_weather(title, paris=paris).startswith("Already lost")
    # One degree of margin in Fahrenheit, half a degree in Celsius.
    assert ask_weather(title, paris=paris | {"max": 22.0}).startswith("Already lost")
    assert not ask_weather(title, paris=paris | {"max": 21.9})
    atlanta = {"max": 73.0, "min": 60.0, "unit": "F"}
    between = "Highest temperature in Atlanta be between 70-71°F on May 2?"
    assert ask_weather(between, atlanta=atlanta).startswith("Already lost")
    # A range with no upper end can not be lost.
    assert not ask_weather("Highest temperature in Paris be 20°C or higher on May 2?", paris=paris)


def test_a_range_that_is_close():
    paris = {"max": 20.4, "min": 9.6, "unit": "C"}
    hot = ask_weather("Highest temperature in Paris be 21°C on May 2?", paris=paris)
    assert "20.4" in hot and "0.6" in hot
    assert not ask_weather("Highest temperature in Paris be 23°C on May 2?", paris=paris)
    low = ask_weather("Lowest temperature in Paris be 9°C on May 2?", paris=paris)
    assert "9.6" in low and "0.6" in low
    gone = ask_weather("Lowest temperature in Paris be 11°C on May 2?", paris=paris)
    assert gone.startswith("Already lost")
    assert not ask_weather("Lowest temperature in Paris be 12°C or below on May 2?", paris=paris)


def test_how_a_city_is_found():
    day = {"max": 90.0, "min": 50.0, "unit": "F"}
    for name, title in [("nyc", "New York City"), ("telaviv", "Tel Aviv"), ("kl", "Kuala Lumpur")]:
        question = f"Highest temperature in {title} be 70°F on May 2?"
        assert ask_weather(question, **{name: day}), name
    question = "Highest temperature in Oklahoma City be 70°F on May 2?"
    assert not ask_weather(question, kl=day)
    assert not ask_weather("Highest temperature in Lyon be 70°F on May 2?", paris=day)
    assert not ask_weather("Highest temperature in Paris be 70°F on May 2?", paris={"unit": "F"})
    assert not ask_weather("Will it rain?", paris=day)


def test_dates_of_the_websites():
    assert rules.parse_time("2027-01-15T08:00:00Z") == NOW
    assert rules.parse_time("2027-01-15 08:00:00+00") == NOW
    assert rules.parse_time("2027-01-15T08:00:00") == NOW
    for text in (None, "", "soon", 5):
        assert rules.parse_time(text) is None


def test_reading_the_reward_list():
    reward = rules.read_reward({"condition_id": "0x1", "total_daily_rate": 50})
    assert (reward.pool, reward.max_spread, reward.min_size) == (50, 0.03, 20)
    full = {"condition_id": "0x2", "total_daily_rate": "75.5"}
    full |= {"rewards_max_spread": 4.5, "rewards_min_size": 100}
    reward = rules.read_reward(full)
    assert (reward.pool, reward.max_spread, reward.min_size) == (75.5, 0.045, 100)
    for wrong in ({}, {"condition_id": "0x1", "total_daily_rate": "?"}, "text", None):
        assert rules.read_reward(wrong) is None


def test_reading_a_market():
    found = {"question": "Will it?", "clobTokenIds": '["1", "2"]', "closed": False}
    found |= {"endDate": "2027-01-15T08:00:00Z"}
    market = rules.read_market([found])
    assert (market.title, market.token, market.end, market.game) == ("Will it?", "1", NOW, None)
    for wrong in (
        [],
        None,
        {"error": "no"},
        [found | {"closed": True}],
        [found | {"clobTokenIds": "[]"}],
        [found | {"clobTokenIds": "oops"}],
    ):
        assert rules.read_market(wrong) is None


def test_reading_a_book():
    data = {"bids": [{"price": "0.4", "size": "10"}], "asks": [{"price": "0.6", "size": "5"}]}
    assert rules.read_book(data) == ([(0.4, 10.0)], [(0.6, 5.0)])
    assert rules.read_book({"error": "No orderbook exists"}) == ([], [])
    assert rules.read_book(None) == ([], [])
    assert rules.read_book({"bids": [{"price": "x"}]}) == ([], [])


def test_the_biggest_pools_are_looked_at_first():
    pools = [5, 19.9, 20, *range(100, 220)]
    listed = [rules.Reward(str(pool), pool, 0.03, 20) for pool in pools]
    kept = rules.candidates(listed)
    assert len(kept) == 110
    assert [r.pool for r in kept[:2]] == [219, 218]
    assert [r.pool for r in rules.candidates(listed[:3])] == [20]


# The service, with invented answers of the websites


class Answer:
    def __init__(self, status, data):
        self.status, self.data = status, data

    async def __aenter__(self):
        if self.status == 0:
            raise aiohttp.ClientError("no network")
        return self

    async def __aexit__(self, *problem):
        return False

    async def json(self, content_type=None):
        return self.data


class Websites:
    """Two pages of the reward list, a market for each, and their books."""

    def __init__(self):
        self.asked: list[tuple[str, dict]] = []
        self.pools = {"a": 100, "b": 500, "closed": 900, "broken": 300, "empty": 200, "small": 3}
        self.down = False

    def get(self, url, params=None, headers=None):
        params = params or {}
        self.asked.append((url, params))
        if self.down:
            return Answer(0, None)
        if url == rules.REWARDS_URL:
            return self.rewards(params.get("next_cursor"))
        if url == rules.MARKETS_URL:
            name = params["condition_ids"]
            market = {"question": f"Will {name} happen?", "clobTokenIds": f'["{name}", "no"]'}
            return Answer(200, [market | {"closed": name == "closed"}])
        name = params["token_id"]
        if name == "broken":
            return Answer(500, {})
        if name == "empty":
            return Answer(404, {"error": "No orderbook exists"})
        level = {"size": "1000"}
        return Answer(
            200, {"bids": [level | {"price": "0.41"}], "asks": [level | {"price": "0.43"}]}
        )

    def rewards(self, cursor):
        names = list(self.pools)
        some = names[3:] if cursor else names[:3]
        data = [{"condition_id": n, "total_daily_rate": self.pools[n]} for n in some]
        return Answer(200, {"data": data, "next_cursor": "LTE=" if cursor else "MQ=="})


def rewards(tmp_path) -> Rewards:
    service = Rewards(tmp_path / "rewards", tmp_path / "updown.db")
    service.pause = service.page_pause = 0
    return service


def test_a_scan_of_the_websites(tmp_path):
    web, service = Websites(), rewards(tmp_path)
    asyncio.run(service.scan(web))
    view = service.view({})
    # With nobody in the book, the whole pool would be ours.
    assert [row["title"] for row in view["rows"]] == [
        "Will empty happen?",
        "Will b happen?",
        "Will a happen?",
    ]
    assert view["rows"][0]["book_empty"]
    assert (view["markets"], view["pool"], view["missed"]) == (6, 2003, 1)
    assert view["top10"] == pytest.approx(sum(row["exp_200"] for row in view["rows"]))
    assert service.updated and not service.problem
    # The list is read once an hour, the books each time.
    before = sum(url == rules.REWARDS_URL for url, _ in web.asked)
    asyncio.run(service.scan(web))
    assert sum(url == rules.REWARDS_URL for url, _ in web.asked) == before == 2


def test_nothing_answers(tmp_path):
    web, service = Websites(), rewards(tmp_path)
    web.down = True
    with pytest.raises(aiohttp.ClientError):
        asyncio.run(service.scan(web))
    web.down = False
    asyncio.run(service.scan(web))
    lines = service.view({})["rows"]
    web.down = True
    with pytest.raises(aiohttp.ClientError):
        asyncio.run(service.scan(web))
    assert service.view({})["rows"] == lines  # what was known stays on the page


def test_a_look_that_breaks_leaves_no_progress(tmp_path):
    class Broken(Websites):
        def get(self, url, params=None, headers=None):
            if url == rules.BOOK_URL:
                raise RuntimeError("broken")
            return super().get(url, params, headers)

    service = rewards(tmp_path)
    with pytest.raises(RuntimeError):
        asyncio.run(service.scan(Broken()))
    assert service.view({})["progress"] is None


def test_the_weather_page_gives_its_alerts(tmp_path):
    class Weather(Websites):
        def get(self, url, params=None, headers=None):
            if url == rules.MARKETS_URL:
                title = "Highest temperature in Paris be 21°C on May 2?"
                return Answer(200, [{"question": title, "clobTokenIds": '["a"]'}])
            return super().get(url, params, headers)

    service = rewards(tmp_path)
    service.weather = lambda: {"paris": {"max": 30.0, "min": 9.0, "unit": "C"}}
    asyncio.run(service.scan(Weather()))
    row = service.view({})["rows"][0]
    assert row["kind"] == "weather" and row["advice"].startswith("Already lost")


def test_the_two_pages_are_linked(tmp_path):
    found = services(tmp_path, tmp_path / "updown.db")
    assert found["rewards"].weather == getattr(found["weather"], "today", None)


def test_the_example(tmp_path):
    rows = example_rows(NOW)
    kinds = {row["kind"] for row in rows}
    wanted = {"sport-pre", "sport-live", "favorite", "weather", "crypto", "news", "calm"}
    assert kinds == wanted
    assert any(row["book_empty"] for row in rows)
    assert [row["exp_200"] for row in rows] == sorted((r["exp_200"] for r in rows), reverse=True)
    service = Rewards(tmp_path, tmp_path / "updown.db", demo=True)
    asyncio.run(service.open())
    state = service.state({})
    assert state["rows"] and state["markets"] > len(state["rows"]) and state["updated"]
    assert state["demo"] is True and not state["running"]


def test_an_empty_page(tmp_path):
    view = rewards(tmp_path).view({})
    assert view["rows"] == [] and view["markets"] == 0 and view["top10"] == 0

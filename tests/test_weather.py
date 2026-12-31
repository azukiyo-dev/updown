import asyncio
from datetime import datetime, timezone

import pytest
from range_web import Session, market, no_wait

from updown.more.weather import Weather

# 16:10 in New York
NOW = datetime(2026, 8, 11, 20, 10, tzinfo=timezone.utc).timestamp()
HIGH = "highest-temperature-in-nyc-on-august-11-2026"
LOW = "lowest-temperature-in-nyc-on-august-11-2026"
YESTERDAY = "highest-temperature-in-nyc-on-august-10-2026"


def highs(final=None):
    """The five ranges of the high. `final` names the one that won, once it is over."""
    names = [
        ("h75", "be 75°F or below"),
        ("h76", "be between 76-77°F"),
        ("h78", "be between 78-79°F"),
        ("h80", "be between 80-81°F"),
        ("h82", "be 82°F or higher"),
    ]

    def result(cond):
        if final is None:
            return None
        return ["1", "0"] if cond == final else ["0", "1"]

    return [
        market(c, f"Will the highest temperature {q} on August 11?", final=result(c))
        for c, q in names
    ]


class Sky(Session):
    """The station of New York saw 75 F at night and 80.96 F in the afternoon."""

    def __init__(self):
        super().__init__()
        self.events[HIGH] = highs()
        self.events[LOW] = [
            market("l75", "Will the lowest temperature be between 75-76°F on August 11?"),
            market("l77", "Will the lowest temperature be 77°F or higher on August 11?"),
        ]
        self.events[YESTERDAY] = highs(final="h78")
        self.books = {f"{c}-no": 0.96 for c in ("h75", "h76", "h78", "h82", "l75")}
        self.books |= {"h80-yes": 0.70, "l75-yes": 0.90, "l77-no": 0.95}

    def reply(self, host, path, params):
        if host != "mesonet.agron.iastate.edu":
            return super().reply(host, path, params)
        mine = params["station"] == "LGA"
        if path.endswith("asos.py"):
            rows = ["05:51,75.00", "10:51,78.08", "14:51,80.96"]
            day = f"{params['year1']}-{params['month1']:02}-{params['day1']:02}"
            rows = rows if mine and day == "2026-08-11" else []
            return "\n".join(["station,valid,tmpf", *[f"LGA,{day} {row}" for row in rows]])
        last = {"tmpf": 80.06, "local_valid": "2026-08-11T15:51"}
        return {"data": [last] if mine else []}


def service(folder, web, now=NOW):
    found = Weather(folder, folder / "none.db")
    found.clock, found.web.pause, found.web.session = lambda: now, no_wait, web
    return found


def cycle(found):
    asyncio.run(found.cycle())
    return found


def new_york(found):
    return next(c for c in found.view({})["cities"] if c["id"] == "nyc")


def buys(found):
    return {bot["id"]: bot["buys"] for bot in found.view({})["bots"] if bot["buys"]}


def test_the_station_and_the_ranges(tmp_path):
    city = new_york(cycle(service(tmp_path, Sky())))
    assert (city["high"], city["low"], city["now"]) == (80.96, 75.0, 80.06)
    assert (city["day"], city["time"], city["last"]) == ("Tuesday, August 11", "16:10", "15:51")
    high, low = city["markets"]
    assert [r["state"] for r in high["ranges"]] == ["dead", "dead", "dead", "holds", "open"]
    assert [r["state"] for r in low["ranges"]] == ["likely", "dead"]
    dead = high["ranges"][0]
    assert dead["label"] == "75°F or below"
    assert (dead["no"], dead["left"]) == (0.96, 0.04)  # from the book a bot read
    assert high["ranges"][3]["yes"] == 0.70


def test_each_bot_buys_what_its_settings_allow(tmp_path):
    found = cycle(service(tmp_path, Sky()))
    assert buys(found) == {
        "dn_cap97": 3,
        "dn_cap99": 3,
        "dn_marge2": 2,
        "dn_frais": 3,
        "lk_16h": 1,
        "low_lk_9h": 1,
        "low_lk_12h": 1,
        "low_dn_97": 1,
    }
    line = found.view({})["journal"][0]
    assert line["action"] == "buy" and line["what"].startswith("New York")
    cycle(found)
    assert buys(found)["dn_cap97"] == 3  # once per range


def test_the_bots_sleep_at_night(tmp_path):
    late = NOW + 7 * 3600  # 23:10 in New York
    web = Sky()
    assert not buys(cycle(service(tmp_path, web, late)))
    assert not any(host == "clob.polymarket.com" for host, _, _ in web.calls)


def test_a_result_is_only_taken_from_polymarket(tmp_path):
    web = Sky()
    found = cycle(service(tmp_path, web))
    found.clock = lambda: NOW + 86400  # the next day, the market is not closed yet
    web.events[HIGH][3]["outcomePrices"] = '["0.999", "0.001"]'
    cycle(found)
    assert all(bot["won"] + bot["lost"] == 0 for bot in found.view({})["bots"])

    web.events[HIGH] = highs(final="h80")
    cycle(found)
    table = {bot["id"]: bot for bot in found.view({})["bots"]}
    assert (table["dn_cap97"]["won"], table["dn_cap97"]["open"]) == (3, 0)
    assert table["dn_cap97"]["profit"] == pytest.approx(3 * 20 * (1 / 0.96 - 1), abs=0.01)
    assert table["lk_16h"]["profit"] == pytest.approx(20 / 0.70 - 20, abs=0.01)
    assert table["low_lk_9h"]["open"] == 1  # the low has its own event
    settled = [line for line in found.view({})["journal"] if line["action"] == "settle"]
    assert settled and {line["source"] for line in settled} == {"polymarket"}


def test_positions_and_journal_stay_after_a_restart(tmp_path):
    first = cycle(service(tmp_path, Sky()))
    again = service(tmp_path, Sky())
    assert again.view({})["bots"] == first.view({})["bots"]
    assert again.view({})["journal"] == first.view({})["journal"]


def test_a_death_seen_before_a_restart_is_not_fresh_again(tmp_path):
    web = Sky()
    web.books = {}
    cycle(service(tmp_path, web))
    again = cycle(service(tmp_path, Sky(), NOW + 40 * 60))
    assert "dn_frais" not in buys(again) and buys(again)["dn_cap97"] == 3


def test_the_day_is_read_again_after_a_long_silence(tmp_path):
    web = Sky()
    found = cycle(service(tmp_path, web))

    def history():
        return sum(p.endswith("asos.py") and q["station"] == "LGA" for _, p, q in web.calls)

    found.clock = lambda: NOW + 120
    cycle(found)
    assert history() == 1
    found.clock = lambda: NOW + 3600
    cycle(found)
    assert history() == 2


def test_no_station_answers(tmp_path):
    web = Sky()
    web.down = {"mesonet.agron.iastate.edu"}
    found = service(tmp_path, web)
    with pytest.raises(OSError):
        cycle(found)
    assert new_york(found)["high"] is None


def test_without_polymarket_the_temperatures_are_still_followed(tmp_path):
    web = Sky()
    web.down = {"gamma-api.polymarket.com"}
    found = cycle(service(tmp_path, web))
    assert new_york(found)["high"] == 80.96 and new_york(found)["markets"] == []
    assert "Polymarket" in found.problem
    assert "gamma-api.polymarket.com" in found.view({})["problems"][0]["text"]


@pytest.mark.parametrize("broken", ["station", "events", "book"])
def test_an_answer_that_makes_no_sense(tmp_path, broken):
    class Broken(Sky):
        def reply(self, host, path, params):
            if broken == "station" and path.endswith("asos.py") and params["station"] == "LGA":
                return "ERROR: something"
            if broken == "events" and path == "/events":
                return {"error": "no"}
            if broken == "book" and host == "clob.polymarket.com":
                return "<html>"
            return super().reply(host, path, params)

    found = cycle(service(tmp_path, Broken()))
    city = new_york(found)
    assert not buys(found)
    assert city["high"] == (None if broken == "station" else 80.96)


def test_the_demo_is_filled_without_any_website(tmp_path):
    found = Weather(tmp_path / "weather", tmp_path / "none.db", demo=True)

    async def job():
        await found.open()
        with pytest.raises(ValueError):
            await found.start()

    asyncio.run(job())
    told = found.state({})
    assert not told["running"] and found.web.requests == 0
    states = {r["state"] for c in told["cities"] for m in c["markets"] for r in m["ranges"]}
    assert states >= {"dead", "holds", "likely", "open"}
    assert len(told["cities"]) == 27 and all(c["high"] is not None for c in told["cities"])
    assert any(bot["open"] for bot in told["bots"])
    assert any(bot["won"] for bot in told["bots"]) and any(bot["lost"] for bot in told["bots"])
    times = [line["time"] for line in told["journal"]]
    assert times == sorted(times, reverse=True)
    assert not (tmp_path / "weather").exists()


def test_off_until_someone_starts_it(tmp_path):
    found = Weather(tmp_path / "weather", tmp_path / "none.db")
    asyncio.run(found.open())
    told = found.state({})
    assert not told["running"] and len(told["cities"]) == 27
    assert told["journal"] == [] and all(bot["cash"] == 1000 for bot in told["bots"])


class TwoSkies(Sky):
    """Paris too: 59 F in the morning and 77 F in the afternoon."""

    def reply(self, host, path, params):
        if path.endswith("asos.py") and params["station"] == "LFPB":
            rows = ["05:00,59.00", "15:00,77.00"]
            return "\n".join(["station,valid,tmpf", *[f"LFPB,2026-08-11 {r}" for r in rows]])
        return super().reply(host, path, params)


def test_today_gives_the_extremes_of_the_day_while_it_runs(tmp_path):
    found = service(tmp_path, TwoSkies())

    async def run():
        ran = asyncio.Event()

        async def work(session):
            await found.cycle()
            ran.set()
            await asyncio.Event().wait()

        found.work = work
        assert found.today() == {}
        await found.start()
        await asyncio.wait_for(ran.wait(), 5)
        today = found.today()
        found.clock = lambda: NOW + 86400  # nothing measured yet on the new day
        assert found.today() == {}
        found.clock = lambda: NOW
        await found.stop()
        assert found.today() == {}
        return today

    # Named as in the questions of the markets, in their unit.
    assert asyncio.run(run()) == {
        "New York City": {"max": 80.96, "min": 75.0, "unit": "F"},
        "Paris": {"max": 25.0, "min": 15.0, "unit": "C"},
    }

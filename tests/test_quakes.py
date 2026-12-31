import asyncio
from datetime import datetime, timezone

import pytest
from range_web import Session, market, no_wait

from updown.more.quakes import Quakes


def utc(*when):
    return datetime(*when, tzinfo=timezone.utc).timestamp()


NOW = utc(2026, 8, 13, 17)  # a Thursday, the week started Monday 04:00 UTC
MONDAY_10H = utc(2026, 8, 17, 14)  # ten hours after the week
TUESDAY = utc(2026, 8, 18, 14)
TITLES = {
    5.5: "How many 5.5 or above earthquakes August 10 - August 16?",
    6.5: "How many 6.5 or above earthquakes August 10 - August 16?",
}
SIZES = [6.6, 5.7, 5.5, 6.9, 5.8, 5.9, 5.6, 5.5]


def ranges(mag, final=None):
    titles = ["≤5", "6", "7", "8", "11", ">11"] if mag == 5.5 else ["0", "1", ">1"]

    def result(title):
        if final is None:
            return None
        return ["1", "0"] if title == final[mag] else ["0", "1"]

    return [market(f"{mag}:{t}", title=t, final=result(t)) for t in titles]


class Ground(Session):
    """Eight earthquakes of 5.5 or more this week, two of them of 6.5 or more."""

    def __init__(self, sizes=SIZES):
        super().__init__()
        self.sizes = sizes
        self.events = {"q55": ranges(5.5), "q65": ranges(6.5)}
        for mag in (5.5, 6.5):
            self.books |= {f"{m['conditionId']}-no": 0.96 for m in ranges(mag)}
        self.books |= {"6.5:>1-yes": 0.90, "5.5:11-yes": 0.02}

    def reply(self, host, path, params):
        if path.endswith("/query"):
            start = utc(2026, 8, 10, 5)
            features = [
                {"properties": {"mag": size, "place": "Somewhere", "time": (start + n) * 1000}}
                for n, size in enumerate(self.sizes)
            ]
            return {"features": features[::-1]}
        if path.endswith("/count"):
            return {"count": sum(size >= float(params["minmagnitude"]) for size in self.sizes)}
        if path == "/public-search":
            events = [{"title": "Another question", "slug": "no"}]
            events += [{"title": TITLES[m], "slug": f"q{int(m * 10)}"} for m in TITLES]
            return {"events": events}
        return super().reply(host, path, params)


def service(folder, web, now=NOW):
    found = Quakes(folder, folder / "none.db")
    found.clock, found.web.pause, found.web.session = lambda: now, no_wait, web
    return found


def cycle(found):
    asyncio.run(found.cycle())
    return found


def buys(found):
    return {bot["id"]: bot["buys"] for bot in found.view({})["bots"] if bot["buys"]}


def settled(found):
    return [line for line in found.view({})["journal"] if line["action"] == "settle"]


def test_the_count_and_the_ranges_of_the_week(tmp_path):
    web = Ground()
    told = cycle(service(tmp_path, web)).view({})
    big, bigger = told["weeks"]
    assert (big["mag"], big["count"], bigger["mag"], bigger["count"]) == (5.5, 8, 6.5, 2)
    assert (big["from"], big["to"]) == ("August 10", "August 16")
    assert [r["state"] for r in big["ranges"]] == ["dead"] * 3 + ["open"] * 3
    assert [r["state"] for r in bigger["ranges"]] == ["dead", "dead", "certain"]
    assert [r["label"] for r in big["ranges"]][:2] == ["5 or fewer", "6"]
    assert big["ranges"][4]["chance"] == pytest.approx(0.177, abs=0.001)
    certain = bigger["ranges"][2]
    assert (certain["chance"], certain["yes"], certain["left"]) == (1, 0.90, 0.1)
    assert len(told["quakes"]) == 8 and told["quakes"][0]["time"] > told["quakes"][-1]["time"]
    asked = next(q for _, path, q in web.calls if path.endswith("/query"))
    assert asked["starttime"] == "2026-08-10T04:00:00" and asked["minmagnitude"] == 5.5


def test_each_bot_buys_what_its_settings_allow(tmp_path):
    found = cycle(service(tmp_path, Ground()))
    assert buys(found) == {
        "qk_dn_97": 5,
        "qk_dn_99": 5,
        "qk_dn_frais": 5,
        "qk_lock_gt": 1,
        "qk_model": 1,
    }
    cycle(found)
    assert buys(found)["qk_dn_97"] == 5


def test_an_open_market_is_not_settled_on_its_price(tmp_path):
    web = Ground()
    cycle(service(tmp_path, web))
    web.events["q55"][0]["outcomePrices"] = '["0.999", "0.001"]'
    later = cycle(service(tmp_path, web, MONDAY_10H))
    assert not settled(later)


def test_the_result_of_polymarket_settles_at_once(tmp_path):
    web = Ground()
    cycle(service(tmp_path, web))
    final = {5.5: "8", 6.5: ">1"}
    web.events = {"q55": ranges(5.5, final), "q65": ranges(6.5, final)}
    later = cycle(service(tmp_path, web, MONDAY_10H))
    assert len(settled(later)) == 17
    assert {line["source"] for line in settled(later)} == {"polymarket"}
    table = {bot["id"]: bot for bot in later.view({})["bots"]}
    assert (table["qk_dn_97"]["won"], table["qk_dn_97"]["lost"]) == (5, 0)
    assert (table["qk_model"]["won"], table["qk_model"]["lost"]) == (0, 1)


def test_without_a_result_the_count_settles_after_18_hours(tmp_path):
    web = Ground()
    cycle(service(tmp_path, web))
    later = cycle(service(tmp_path, web, TUESDAY))
    assert len(settled(later)) == 17
    assert {line["source"] for line in settled(later)} == {"usgs"}
    table = {bot["id"]: bot for bot in later.view({})["bots"]}
    assert (table["qk_lock_gt"]["won"], table["qk_dn_97"]["won"]) == (1, 5)
    asked = [q for _, path, q in web.calls if path.endswith("/count")]
    assert asked[0]["starttime"] == "2026-08-10T04:00:00"
    assert asked[0]["endtime"] == "2026-08-17T04:00:00"


def test_no_count_no_settlement(tmp_path):
    web = Ground()
    cycle(service(tmp_path, web))
    web.down = {"earthquake.usgs.gov", "gamma-api.polymarket.com"}
    later = service(tmp_path, web, TUESDAY)
    with pytest.raises(OSError):
        cycle(later)
    assert not settled(later) and any(bot["open"] for bot in later.view({})["bots"])


def test_a_new_week_starts_from_nothing(tmp_path):
    web = Ground()
    found = cycle(service(tmp_path, web))
    found.clock, web.sizes = lambda: TUESDAY, []
    cycle(found)
    big = found.view({})["weeks"][0]
    assert (big["from"], big["count"], big["ranges"]) == ("August 17", 0, [])


def test_positions_and_journal_stay_after_a_restart(tmp_path):
    first = cycle(service(tmp_path, Ground()))
    again = service(tmp_path, Ground())
    assert again.view({})["bots"] == first.view({})["bots"]
    assert again.view({})["journal"] == first.view({})["journal"]


def test_a_death_seen_before_a_restart_is_not_fresh_again(tmp_path):
    web = Ground()
    web.books = {}
    cycle(service(tmp_path, web))
    again = cycle(service(tmp_path, Ground(), NOW + 40 * 60))
    assert "qk_dn_frais" not in buys(again) and buys(again)["qk_dn_97"] == 5


def test_usgs_does_not_answer(tmp_path):
    web = Ground()
    web.down = {"earthquake.usgs.gov"}
    found = service(tmp_path, web)
    with pytest.raises(OSError):
        cycle(found)
    assert found.view({})["weeks"][0]["count"] is None and not buys(found)


def test_without_polymarket_the_earthquakes_are_still_counted(tmp_path):
    web = Ground()
    web.down = {"gamma-api.polymarket.com"}
    found = cycle(service(tmp_path, web))
    assert found.view({})["weeks"][0]["count"] == 8 and "Polymarket" in found.problem


@pytest.mark.parametrize("path, answer", [("/query", {"nothing": 1}), ("/events", "<html>")])
def test_an_answer_that_makes_no_sense(tmp_path, path, answer):
    class Broken(Ground):
        def reply(self, host, asked, params):
            return answer if asked.endswith(path) else super().reply(host, asked, params)

    found = service(tmp_path, Broken())
    if path == "/query":
        with pytest.raises(OSError):
            cycle(found)
    else:
        cycle(found)
    assert not buys(found) and found.view({})["problems"]


def test_the_demo_is_filled_without_any_website(tmp_path):
    found = Quakes(tmp_path / "quakes", tmp_path / "none.db", demo=True)
    asyncio.run(found.open())
    told = found.state({})
    assert not told["running"] and found.web.requests == 0
    states = {r["state"] for week in told["weeks"] for r in week["ranges"]}
    assert states == {"dead", "certain", "open"}
    assert [week["count"] > 0 for week in told["weeks"]] == [True, True] and told["quakes"]
    assert any(bot["open"] for bot in told["bots"])
    assert any(bot["won"] for bot in told["bots"]) and any(bot["lost"] for bot in told["bots"])
    times = [line["time"] for line in told["journal"]]
    assert times == sorted(times, reverse=True)
    assert not (tmp_path / "quakes").exists()

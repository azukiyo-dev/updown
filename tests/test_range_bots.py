import json

from updown.more.range_bots import Bots

SETTINGS = {"one": {"name": "One", "note": "Buys"}, "two": {"name": "Two", "note": "Buys too"}}


def what(cond="c1", side="no"):
    return {"cond": cond, "side": side, "what": f"Somewhere, {cond}"}


def test_a_buy_is_twenty_dollars_or_what_the_book_shows():
    bots = Bots(SETTINGS)
    full = bots.buy("one", what("c1"), 0.80, 1000, 0.30, 0.95, now=10)
    assert (full["shares"], full["cost"]) == (25.0, 20.0)
    thin = bots.buy("one", what("c2"), 0.80, 7, 0.30, 0.95, now=11)
    assert (thin["shares"], thin["cost"]) == (7.0, 5.6)
    (first, _) = bots.table()
    assert first["cash"] == 1000 - 25.6 and first["money"] == 1000 and first["buys"] == 2
    assert first["open"] == 2 and first["profit"] == 0


def test_what_is_not_bought():
    bots = Bots(SETTINGS)
    for ask, depth in ((None, 100), (0.96, 100), (0.29, 100), (0.80, 1.0)):
        assert bots.buy("one", what(), ask, depth, 0.30, 0.95, now=10) is None
    assert bots.buy("one", what(), 0.50, 100, 0.30, 0.95, now=10)
    assert bots.buy("one", what(), 0.50, 100, 0.30, 0.95, now=11) is None  # once per range
    assert bots.buy("one", what(side="yes"), 0.50, 100, 0.30, 0.95, now=11)
    assert bots.holds("one", "c1", "no") and not bots.holds("two", "c1", "no")


def test_a_bot_cannot_spend_more_than_it_has():
    bots = Bots(SETTINGS)
    for number in range(60):
        bots.buy("one", what(f"c{number}"), 0.50, 1000, 0.30, 0.95, now=number)
    (first, _) = sorted(bots.table(), key=lambda bot: bot["id"])
    assert first["buys"] == 50 and first["cash"] == 0


def test_a_result_pays_one_dollar_a_share_to_the_right_side():
    bots = Bots(SETTINGS)
    bots.buy("one", what("c1", "no"), 0.80, 1000, 0.30, 0.95, now=1)
    bots.buy("two", what("c1", "yes"), 0.80, 1000, 0.30, 0.95, now=1)
    held = {name: key for name, key, _ in bots.positions()}
    won = bots.settle("one", held["one"], yes_won=False, source="polymarket", now=2)
    lost = bots.settle("two", held["two"], yes_won=False, source="polymarket", now=2)
    assert (won["won"], won["profit"]) == (True, 5.0)
    assert (lost["won"], lost["profit"]) == (False, -20.0)
    assert [(b["id"], b["profit"], b["won"], b["lost"]) for b in bots.table()] == [
        ("one", 5.0, 1, 0),
        ("two", -20.0, 0, 1),
    ]
    assert bots.settle("one", held["one"], True, "polymarket", now=3) is None


def test_everything_is_there_after_a_restart(tmp_path):
    bots = Bots(SETTINGS, tmp_path)
    bots.buy("one", what("c1"), 0.80, 1000, 0.30, 0.95, now=1)
    bots.buy("one", what("c2"), 0.80, 1000, 0.30, 0.95, now=2)
    key = next(key for _, key, position in bots.positions() if position["cond"] == "c1")
    bots.settle("one", key, False, "polymarket", now=3)
    bots.extra["deaths"] = {"here": 5}
    bots.save()

    again = Bots(SETTINGS, tmp_path)
    assert again.table() == bots.table()
    assert again.latest(10) == bots.latest(10)
    assert [line["action"] for line in again.latest(10)] == ["settle", "buy", "buy"]
    assert again.extra == {"deaths": {"here": 5}}


def test_a_broken_file_starts_again(tmp_path):
    (tmp_path / "bots.json").write_text("{half", encoding="utf-8")
    (tmp_path / "journal.jsonl").write_text('not json\n{"time": 1}\n', encoding="utf-8")
    bots = Bots(SETTINGS, tmp_path)
    assert bots.table()[0]["cash"] == 1000
    assert bots.latest(10) == [{"time": 1}]
    bots.buy("one", what(), 0.80, 100, 0.30, 0.95, now=2)
    assert json.loads((tmp_path / "bots.json").read_text(encoding="utf-8"))["bots"]["one"]["n"] == 1

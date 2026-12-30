import asyncio

from test_wallets_fake import NOON, Polymarket

from updown.wallets import api, fees, markets

HINT = {"slug": "slug-a", "title": "Market a"}
UPDOWN = {"slug": f"btc-updown-5m-{NOON}", "title": "Bitcoin Up or Down"}


def resolve(server, known, now, hint=HINT):
    client = api.Client(server, pause=0)
    return asyncio.run(markets.resolve(client, {"a": hint}, known, now=now))["a"]


def test_outcomes_fees_and_winner_come_from_the_pages():
    found = resolve(Polymarket(winners={"a": 1}), {}, NOON)
    assert found["outcomes"] == ["Up", "Down"]
    assert (found["fee_rate"], found["rebate_rate"], found["category"]) == (0.07, 0.2, "crypto")
    assert found["winner"] == 1
    assert found["source"] == "gamma+clob"


def test_the_slug_gives_the_family_and_the_times():
    found = resolve(Polymarket(), {}, NOON, UPDOWN)
    assert (found["family"], found["start_ts"], found["end_ts"]) == ("btc_5m", NOON, NOON + 300)


def test_without_any_answer_the_usual_fee_of_the_category_is_used():
    found = resolve(Polymarket(), {}, NOON, UPDOWN)
    assert found["source"] == "none"
    assert found["fee_rate"] == fees.CATEGORY_FEES["crypto"][0]


def test_prices_do_not_name_a_winner_before_the_result_is_final():
    answer = Polymarket(winners={"a": 0}).gamma("a") | {"umaResolutionStatus": "proposed"}
    assert markets.build("a", HINT, NOON, gamma=answer)["winner"] is None


def test_a_running_market_is_not_read_again():
    server = Polymarket(winners={"a": None})
    known = {"a": resolve(server, {}, NOON, UPDOWN)}
    server.calls.clear()
    resolve(server, known, NOON + 250, UPDOWN)
    assert server.calls == []


def test_a_finished_market_is_read_until_it_has_a_winner():
    server = Polymarket(winners={"a": None})
    known = {"a": resolve(server, {}, NOON + 301, UPDOWN)}
    server.winners["a"] = 0
    assert resolve(server, known, NOON + 360, UPDOWN)["winner"] is None  # too soon
    known["a"] = resolve(server, known, NOON + 500, UPDOWN)
    assert known["a"]["winner"] == 0
    server.calls.clear()
    resolve(server, known, NOON + 5000, UPDOWN)
    assert server.calls == []


def test_one_source_alone_is_checked_a_second_time():
    server = Polymarket(winners={"a": None})
    fresh = markets.build("a", UPDOWN, NOON + 310, gamma=server.gamma("a"))
    fresh["winner"] = 0
    assert not markets.needs_refresh(fresh, NOON + 320)
    assert markets.needs_refresh(fresh, NOON + 1000)


def test_a_failed_second_reading_keeps_what_was_known():
    server = Polymarket(winners={"a": None})
    known = {"a": resolve(server, {}, NOON + 301)}
    server.refuse = 403
    again = resolve(server, known, NOON + 900)
    assert again["outcomes"] == ["Up", "Down"]
    assert again["source"] == "gamma+clob"

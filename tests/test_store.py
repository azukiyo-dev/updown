from helpers import START, tape

from updown.market import Market
from updown.store import Store
from updown.tape import Tape


def test_a_tape_comes_back_the_same():
    before = tape()
    after = Tape.unpack(before.market, before.pack())
    assert after.oracle == before.oracle
    assert after.binance == before.binance
    assert after.trades == before.trades
    assert [b.time for b in after.books] == [b.time for b in before.books]
    assert after.books[7].bids("up") == before.books[7].bids("up")
    assert after.books[7].asks("down") == before.books[7].asks("down")


def test_only_finished_markets_are_played(tmp_path):
    store = Store(tmp_path / "a" / "updown.db")
    running = Tape(Market("btc", 5, START + 300, 100.0))
    store.save(running)
    store.save(tape("down"))
    assert [t.market.start for t in store.tapes("btc", 5)] == [START]
    assert [m.start for m in store.markets("btc", 5)] == [START + 300, START]
    assert store.series() == [
        {"asset": "btc", "minutes": 5, "markets": 1, "first": START, "last": START}
    ]
    running.market.close, running.market.winner = 101.0, "up"
    store.set_result(running.market)
    assert [t.market.winner for t in store.tapes("btc", 5)] == ["down", "up"]
    store.close()


def test_one_market_can_be_read_alone(tmp_path):
    store = Store(tmp_path / "updown.db")
    store.save(tape())
    store.close()
    store = Store(tmp_path / "updown.db", read_only=True)
    assert len(store.tape("btc", 5, START).books) == 300
    assert store.tape("btc", 5, START + 300) is None
    store.close()

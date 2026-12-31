import pytest
from smart_helpers import DAY, NOW, fill, gamma, row, settle, wallet

from updown.more.smart_money import archive, feed, ranking
from updown.more.smart_money.store import Store, positions_of, wallet_rows


def rows_of(store, number):
    with store.open() as con:
        (found,) = con.execute(
            "SELECT id FROM wallets WHERE addr = ?", (wallet(number),)
        ).fetchone()
        return wallet_rows(con, found)


def held_by(store, number):
    with store.open() as con:
        return positions_of(con, [number])


def test_a_row_of_the_page_is_read():
    trade = feed.parse(row(1, "a", "buy", 1, 12.5, 0.43, NOW) | {"proxyWallet": "0x" + "A" * 40})
    assert trade.wallet == "0x" + "a" * 40
    assert (trade.outcome, trade.side, trade.price, trade.size) == (1, 0, 4300, 12.5)


@pytest.mark.parametrize(
    "change",
    [
        {"outcomeIndex": 999},
        {"outcomeIndex": None},
        {"size": 0},
        {"price": 1.2},
        {"price": "much"},
        {"proxyWallet": "nobody"},
        {"conditionId": ""},
    ],
)
def test_a_row_that_cannot_be_used_is_refused(change):
    assert feed.parse(row(1, "a", "buy", 0, 1, 0.5, NOW) | change) is None


def test_trades_with_an_unknown_side_are_counted():
    rows = [row(1, "a", "buy", 0, 1, 0.5, NOW), row(1, "a", "buy", 999, 1, 0.5, NOW + 1)]
    trades, refused = feed.sort_rows(rows)
    assert len(trades) == 1 and len(refused) == 1


def test_two_wallets_in_the_same_transaction_are_two_trades():
    first = row(1, "a", "buy", 0, 5, 0.5, NOW)
    second = first | {"proxyWallet": wallet(2)}
    assert feed.parse(first).uid != feed.parse(second).uid


def test_after_a_restart_nothing_is_counted_twice(tmp_path):
    rows = [row(1, "a", "buy", 0, n + 1, 0.5, NOW + n) for n in range(5)]
    assert fill(Store(tmp_path / "smart.db"), rows) == 5
    again = Store(tmp_path / "smart.db")
    assert fill(again, rows + [row(1, "a", "buy", 0, 9, 0.5, NOW + 9)]) == 1
    assert again.counts()["trades"] == 6 and again.counts()["wallets"] == 1


def filled(tmp_path):
    """Two old days of a wallet in two markets, and a recent trade."""
    store = Store(tmp_path / "smart.db")
    rows = [row(1, "a", "buy", 0, n + 1, 0.4, NOW - 3 * DAY + n) for n in range(30)]
    rows += [row(1, "b", "buy", 1, n + 1, 0.3, NOW - 2 * DAY + n) for n in range(30)]
    rows += [row(2, "a", "buy", 0, 1, 0.45, NOW - 3 * DAY + 40)]
    rows += [row(1, "a", "sell", 0, 1, 0.6, NOW - 60)]
    fill(store, rows)
    settle(store, gamma("a", winner=0), gamma("b", winner=1))
    return store, rows


def test_old_trades_are_compressed_and_still_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "BLOCK", 7)
    store, rows = filled(tmp_path)
    before = ranking.ranking(store, NOW)
    fills = rows_of(store, 1)
    assert archive.move(store, NOW, least=10) == 61
    assert store.counts() == {
        "trades": 62, "archived": 61, "wallets": 2, "markets": 2, "resolved": 2
    }  # fmt: skip
    assert rows_of(store, 1) == fills
    assert ranking.ranking(store, NOW)["wallets"] == before["wallets"]
    assert fill(store, rows) == 0  # a trade already compressed does not come back


def test_the_archive_grows_block_after_block(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "BLOCK", 7)
    store = Store(tmp_path / "smart.db")
    for day in range(3):
        fill(store, [row(1, "a", "buy", 0, n + 1, 0.4, NOW + day * DAY + n) for n in range(10)])
        assert archive.move(store, NOW + (day + 1) * DAY + 100, least=1) == 10
    assert [f[5] for f in rows_of(store, 1)] == list(range(1, 11)) * 3
    with store.open() as con:
        assert con.execute("SELECT COUNT(*) FROM wallet_blocks").fetchone()[0] == 5
        points = archive.series(con, [1])[(1, 0)]
    assert len(points) == 30 and list(points) == sorted(points)


def test_many_old_trades_are_compressed_some_wallets_at_a_time(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "AT_ONCE", 1)
    store = Store(tmp_path / "smart.db")
    fill(store, [row(n, "a", "buy", 0, n, 0.4, NOW - 2 * DAY) for n in range(1, 6)])
    assert archive.move(store, NOW, least=5) == 5
    assert store.counts()["archived"] == 5
    assert [rows_of(store, n)[0][5] for n in range(1, 6)] == [1, 2, 3, 4, 5]


def test_a_few_old_trades_wait(tmp_path):
    store, _ = filled(tmp_path)
    assert archive.move(store, NOW) == 0  # under 50 000
    assert store.counts()["archived"] == 0


def test_the_archive_never_passes_its_limit(tmp_path):
    store, _ = filled(tmp_path)
    archive.move(store, NOW, least=1)
    with store.open() as con:
        archive.trim(con, 0)
    assert store.counts()["archived"] == 0 and store.counts()["trades"] == 1
    assert store.size() > 0


def test_positions_not_read_for_a_day_are_dropped(tmp_path):
    store, _ = filled(tmp_path)
    from updown.more.smart_money import positions

    held = positions.parse({"conditionId": "a", "outcomeIndex": 0, "size": 3})
    ((number, _),) = store.wallets_due(NOW, (), 1)
    store.save_positions(number, [held], None, NOW)
    store.forget_old_positions(NOW + DAY - 1)
    assert len(held_by(store, number)) == 1
    store.forget_old_positions(NOW + DAY + 1)
    assert held_by(store, number) == []

import asyncio

import pytest
from test_wallets_fake import NOON, OTHER, WALLET, Polymarket, activity, trade

from updown.wallets import Wallets, analyze_wallet


def server():
    return Polymarket(
        trades=[
            trade(NOON, "a", "buy", 0, 100, 0.40, "taker"),
            trade(NOON + 10, "a", "buy", 1, 50, 0.50),
        ],
        activity=[activity(NOON + 900, "REDEEM", "a", usd=100, outcome=0)],
        winners={"a": 0},
    )


def first_pages(pages):
    """How many times the trades of the wallet were read from the start."""
    return sum(
        url.endswith("/trades") and p["takerOnly"] == "false" and p["offset"] == 0
        for url, p in pages.calls
    )


async def finished(wallets, address=WALLET):
    while wallets.status(address)["state"] == "running":
        await asyncio.sleep(0.01)
    return wallets.status(address)


def test_one_analysis_from_the_pages_to_the_result():
    steps = []
    result = asyncio.run(analyze_wallet(WALLET, lambda *step: steps.append(step), session=server()))
    assert result["summary"]["trades"] == 2
    assert result["summary"]["pnl_net"] == 33.32  # 100 - 40 - 25 - 1.68
    assert result["coverage"]["activity"] == {"REDEEM": 1}
    assert result["profile"]["name"] == "Somebody"
    assert steps[-1] == ("done", 100)
    assert [percent for _, percent in steps] == sorted(percent for _, percent in steps)


def test_an_added_wallet_is_listed_read_and_deleted(tmp_path):
    async def run():
        wallets = Wallets(tmp_path, session=server())
        assert wallets.add(WALLET.upper().replace("0X", "0x"))["state"] == "running"
        assert (await finished(wallets))["state"] == "done"
        return wallets

    wallets = asyncio.run(run())
    (entry,) = wallets.list()
    assert (entry["address"], entry["trades"], entry["name"]) == (WALLET, 2, "Somebody")
    assert wallets.read(WALLET)["summary"]["pnl_total"] == entry["pnl_total"]
    assert Wallets(tmp_path).list() == [entry]  # kept on disk
    assert wallets.delete(WALLET)
    assert wallets.list() == [] and wallets.read(WALLET) is None
    assert wallets.status(WALLET) is None
    assert not wallets.delete(WALLET)


def test_an_update_reads_only_what_is_new_and_keeps_the_rest(tmp_path):
    pages = server()

    def analyze(**options):
        return asyncio.run(analyze_wallet(WALLET, folder=tmp_path, session=pages, **options))

    analyze()
    later = trade(NOON + 7200, "b", "buy", 0, 10, 0.5)
    pages.winners["b"] = 1
    pages.trades = [later]  # the pages no longer give the old trades
    assert analyze()["summary"]["trades"] == 3
    assert analyze(full=True)["summary"]["trades"] == 1


def test_an_update_too_large_to_join_the_stored_trades_replaces_them(tmp_path):
    pages = server()

    def analyze():
        run = analyze_wallet(WALLET, folder=tmp_path, max_trades=2, session=pages)
        return asyncio.run(run)

    analyze()
    pages.trades += [trade(NOON + 7200 + i, "a", "buy", 0, i + 1, 0.5) for i in range(5)]
    result = analyze()
    assert [fill[0] - NOON for fill in result["fills"]] == [7203, 7204]
    assert result["coverage"]["truncated"]


def test_a_chosen_taker_level_is_remembered(tmp_path):
    pages = server()

    def analyze(**options):
        return asyncio.run(analyze_wallet(WALLET, folder=tmp_path, session=pages, **options))

    assert analyze(tier="Gold")["taker"]["declared"] == "Gold"
    assert analyze()["taker"]["declared"] == "Gold"
    assert analyze(tier="auto")["taker"]["declared"] is None


def test_the_same_wallet_never_runs_twice_at_once(tmp_path):
    pages = server()

    async def run():
        wallets = Wallets(tmp_path, session=pages)
        pages.hold()
        first = wallets.add(WALLET)
        await asyncio.sleep(0.01)
        second = wallets.add(WALLET)
        assert second["started"] == first["started"]
        pages.gate.set()
        await finished(wallets)
        assert first_pages(pages) == 1
        wallets.add(WALLET)  # once finished, it can be updated
        await finished(wallets)
        assert first_pages(pages) == 2

    asyncio.run(run())


def test_a_refusal_gives_a_message_and_saves_nothing(tmp_path):
    pages = server()
    pages.refuse = 403

    async def run():
        wallets = Wallets(tmp_path, session=pages)
        wallets.add(WALLET)
        status = await finished(wallets)
        assert status["state"] == "error"
        assert "answered 403" in status["error"]
        assert wallets.list() == []
        pages.refuse = None
        wallets.add(WALLET)
        assert (await finished(wallets))["state"] == "done"

    asyncio.run(run())


def test_an_address_without_trades_is_an_error(tmp_path):
    async def run():
        wallets = Wallets(tmp_path, session=server())
        wallets.session.trades = []
        wallets.add(OTHER)
        status = await finished(wallets, OTHER)
        assert "no trade" in status["error"]

    asyncio.run(run())


def test_deleting_stops_the_analysis(tmp_path):
    pages = server()

    async def run():
        wallets = Wallets(tmp_path, session=pages)
        pages.hold()
        wallets.add(WALLET)
        await asyncio.sleep(0.01)
        assert wallets.delete(WALLET)
        pages.gate.set()
        await asyncio.sleep(0.05)
        assert wallets.status(WALLET) is None
        assert wallets.list() == []
        await wallets.close()

    asyncio.run(run())


@pytest.mark.parametrize("address", ["", "0x123", "../../secret", "0x" + "g" * 40, None])
def test_only_a_wallet_address_is_accepted(tmp_path, address):
    wallets = Wallets(tmp_path)
    for action in (wallets.read, wallets.delete, wallets.status):
        with pytest.raises(ValueError):
            action(address)
    with pytest.raises(ValueError):
        asyncio.run(analyze_wallet(address, folder=tmp_path))


def test_damaged_files_do_not_block_a_new_analysis(tmp_path):
    (tmp_path / "index.json").write_text("{half", encoding="utf-8")
    (tmp_path / f"{WALLET}.raw.json.gz").write_bytes(b"not gzip")
    (tmp_path / "markets.json.gz").write_bytes(b"\x1f\x8b\x08\x00cut")
    result = asyncio.run(analyze_wallet(WALLET, folder=tmp_path, session=server()))
    assert result["summary"]["trades"] == 2
    assert len(Wallets(tmp_path).list()) == 1

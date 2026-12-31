import aiohttp
import pytest
from smart_helpers import run, wallet

from updown.more.smart import Smart


@pytest.fixture
def demo(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the demo must not use the network")

    monkeypatch.setattr(aiohttp, "ClientSession", refuse)
    service = Smart(tmp_path / "smart", tmp_path / "updown.db", demo=True)
    service.example()
    return service


def test_the_example_shows_every_case(demo):
    state = demo.state({})
    tags = {w["tag"] for w in state["wallets"]}
    assert {"confirmed", "not confirmed", "not settled enough", "partial"} <= tags
    assert {c["ok"] for c in state["copy"]} == {True, False}
    assert state["demoted"] and state["positions"] and state["trades"]
    assert state["agreement"][0]["wallets"] >= 3
    counts = state["counts"]
    assert counts["trades"] > counts["archived"] > 0
    assert 0 < counts["resolved"] < counts["markets"]
    assert 0 < state["disk"]["bytes"] < state["disk"]["limit"]


def test_the_example_is_invented(demo):
    addresses = {w["address"] for w in demo.state({})["wallets"]}
    assert all(a.startswith("0x") and a[6:36] == "0" * 30 for a in addresses)


def test_one_wallet(demo):
    state = demo.state({})
    best = state["wallets"][0]
    found = demo.state({"wallet": best["address"].upper().replace("X", "x")})["wallet"]
    assert found["stats"]["pnl"] == best["pnl"] and found["row"] == best
    assert found["stats"]["n_trades"] == best["n_trades"]
    shown = found["markets"]
    assert len(shown) == min(24, best["n_markets"]) and found["trades"]
    assert len({m["market"] for m in shown}) == len(shown)
    assert found["trades"][0]["ts"] >= found["trades"][-1]["ts"]


def test_the_worst_and_the_best_markets_of_a_wallet_with_many():
    from updown.more.smart_money.detail import ends

    assert ends(list(range(5))) == [4, 3, 2, 1, 0]
    assert ends(list(range(30))) == list(range(12)) + list(range(29, 17, -1))


def test_a_wallet_never_seen(demo):
    assert "not seen" in demo.state({"wallet": wallet(9)})["wallet"]["error"]
    with pytest.raises(ValueError, match="not a wallet address"):
        demo.state({"wallet": "hello"})


def test_the_demo_cannot_be_started(demo):
    with pytest.raises(ValueError):
        run(demo.start())


def test_a_page_never_started_is_empty(tmp_path):
    state = Smart(tmp_path / "smart", tmp_path / "updown.db").state({})
    assert state["wallets"] == [] and state["phase"] == "at rest"
    assert state["counts"]["trades"] == 0 and state["disk"]["bytes"] == 0
    assert not (tmp_path / "smart").exists()

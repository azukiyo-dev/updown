"""`updown split`, `updown merge` and `updown permit`, with a fake exchange. Invented keys."""

import asyncio
import json
import os
import subprocess
import sys
import time

import pytest

from updown import cli
from updown.market import Market
from updown.real import commands, manual, permit
from updown.real.exchange import Answer
from updown.real.ledger import Lock

PRIVATE = "0x" + "4c" * 32
WALLET = "0x" + "1" * 40
RELAYER = "0d9f1c52-aaaa-bbbb-cccc-7b7e3f0a9d11"
SECRETS = ("4c4c4c4c", "11111111", "0d9f1c52", "7b7e3f0a")
CHAIN_HASH = "0x" + "cd" * 32


class Exchange:
    """The account and the relayer. `how` says what happens to what is sent."""

    how = "done"
    dollars = 100.0
    sent: list = []
    looks: list = []

    def __init__(self, keys):
        self.keys = keys

    def need_pairs(self, values=None, ask=None):
        if not values.get("UPDOWN_RELAYER_KEY"):
            ask("Relayer API key: ")

    async def connect(self):
        pass

    async def clock(self):
        return time.time()

    async def money(self):
        return self.dollars, True

    async def send_pairs(self, action, market, pairs, held=(0.0, 0.0), sending=None):
        if self.how == "closed":
            return Answer("refused", text="Nothing was sent")
        sending({"action": action, "pairs": pairs, "up": 0.0, "down": 0.0})
        sending({"action": action, "pairs": pairs, "id": "tx-1", "until": time.time() + 600})
        self.sent.append((action, market.condition, pairs))
        if self.how == "raises":
            raise OSError(f"cut {PRIVATE} {RELAYER}")
        if self.how == "refused":
            return Answer("refused", order="tx-1", text=f"failed for {WALLET}")
        if self.how == "done":
            return Answer("filled", 1.0, pairs, "tx-1", tx_hash=CHAIN_HASH)
        return Answer("unknown", order="tx-1", text="Not confirmed yet")

    async def look_pairs(self, pending, market):
        self.looks.append(pending["pairs"])
        if self.how in ("late", "happened"):
            return Answer("filled", 1.0, pending["pairs"], "tx-1")
        return Answer("unknown", order="tx-1")


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """Run a command with everything fake. Returns the code, the output and the errors."""

    async def nothing(session):
        pass

    async def find(session, asset, minutes, start):
        return Market(asset, minutes, start, up_token="1", down_token="2", condition="0xab")

    Exchange.how, Exchange.dollars, Exchange.sent, Exchange.looks = "done", 100.0, [], []
    monkeypatch.setattr(manual, "Polymarket", Exchange)
    monkeypatch.setattr(manual, "check_region", nothing)
    monkeypatch.setattr(manual.gamma, "find", find)
    monkeypatch.setattr(manual, "LOOK", 0)
    monkeypatch.setattr(manual, "LOOK_FOR", 0)
    monkeypatch.setenv("UPDOWN_PRIVATE_KEY", PRIVATE)
    monkeypatch.setenv("UPDOWN_WALLET", WALLET)
    monkeypatch.setenv("UPDOWN_RELAYER_KEY", RELAYER)
    monkeypatch.setenv("UPDOWN_RELAYER_ADDRESS", WALLET)
    monkeypatch.delenv("UPDOWN_PERMIT", raising=False)
    for module in (manual, commands):
        monkeypatch.setattr(module, "at_a_terminal", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *a: "trade real money")

    def command(*words):
        capsys.readouterr()
        code = cli.main([*words, "--data", str(tmp_path)])
        out, err = capsys.readouterr()
        for secret in SECRETS:
            assert secret not in out + err
        for path in tmp_path.rglob("*"):
            if path.is_file() and path.name != "lock":
                assert not any(s in path.read_text(encoding="utf-8") for s in SECRETS)
        return code, out, err

    return command


def answer(out):
    (line,) = out.strip().splitlines()
    return json.loads(line)


def test_without_real_it_only_says_what_it_would_do(run, monkeypatch):
    monkeypatch.setattr(manual, "Polymarket", None)  # not even built
    code, out, _ = run("split", "btc-5", "10")
    assert code == 0 and "nothing is sent" in out and "$10.00" in out
    code, out, _ = run("merge", "eth-updown-15m-1800000000", "3.456", "--json")
    said = answer(out)
    assert (code, said["result"], said["real"], said["pairs"]) == (0, "done", False, 3.45)
    assert said["market"] == "eth-updown-15m-1800000000"


@pytest.mark.parametrize(
    "market, pairs",
    [
        ("btc-7", "10"),
        ("abc-5", "10"),
        ("btc-updown-5m-1800000001", "10"),
        ("btc-5", "0"),
        ("btc-5", "-3"),
        ("btc-5", "nan"),
    ],
)
def test_a_wrong_market_or_amount(run, market, pairs):
    code, out, _ = run("split", market, pairs, "--json")
    assert (code, answer(out)["result"]) == (1, "refused")


@pytest.mark.parametrize("action", ["split", "merge"])
def test_done_with_the_transaction(run, action):
    code, out, err = run(action, "btc-5", "10", "--real", "--json")
    said = answer(out)
    assert (code, said["result"], said["pairs"], said["real"]) == (0, "done", 10, True)
    assert (said["transaction"], said["hash"]) == ("tx-1", CHAIN_HASH)
    assert said["market"].startswith("btc-updown-5m-")
    assert Exchange.sent == [(action, "0xab", 10)]
    assert f"{action} " in err  # what is confirmed is shown, away from the JSON


def test_for_a_person_one_sentence(run):
    code, out, _ = run("split", "btc-5", "10", "--real")
    assert code == 0 and "Done" in out and "tx-1" in out


@pytest.mark.parametrize(
    "how, code, result",
    [
        ("refused", 1, "refused"),
        ("closed", 1, "refused"),
        ("unknown", 3, "unknown"),
        ("late", 0, "done"),
        ("raises", 3, "unknown"),
    ],
)
def test_what_happened(run, how, code, result):
    Exchange.how = how
    got, out, _ = run("split", "btc-5", "10", "--real", "--json")
    assert (got, answer(out)["result"]) == (code, result)


@pytest.mark.parametrize("typed", ["", "yes", "Trade real money"])
def test_nothing_without_the_phrase(run, monkeypatch, typed):
    monkeypatch.setattr("builtins.input", lambda *a: typed)
    code, out, _ = run("split", "btc-5", "10", "--real", "--json")
    assert (code, answer(out)["result"], Exchange.sent) == (1, "refused", [])


def test_nothing_without_a_terminal(run, monkeypatch):
    monkeypatch.setattr(manual, "at_a_terminal", lambda: False)
    code, out, _ = run("split", "btc-5", "10", "--real", "--json")
    assert code == 1 and "terminal" in answer(out)["text"] and Exchange.sent == []


def test_not_more_than_the_wallet_holds(run):
    Exchange.dollars = 5.0
    code, out, _ = run("split", "btc-5", "10", "--real", "--json")
    assert code == 1 and "only $5.00" in answer(out)["text"] and Exchange.sent == []
    Exchange.dollars = 0.0
    assert run("merge", "btc-5", "10", "--real")[0] == 0  # a merge needs no money


def test_a_market_that_is_over_is_not_split(run):
    code, out, _ = run("split", "btc-updown-5m-1500000000", "1", "--real", "--json")
    assert code == 1 and "over" in answer(out)["text"] and Exchange.sent == []


def test_not_while_a_real_bot_runs(run, tmp_path):
    lock = Lock(tmp_path / "real" / "lock")
    try:
        code, out, _ = run("split", "btc-5", "10", "--real", "--json")
    finally:
        lock.release()
    assert code == 1 and "already running" in answer(out)["text"]


def test_an_earlier_one_without_answer_is_settled_first(run):
    Exchange.how = "unknown"
    assert run("split", "btc-updown-5m-4000000200", "10", "--real")[0] == 3
    code, out, _ = run("split", "btc-updown-5m-4000000200", "10", "--real", "--json")
    assert code == 1 and "may still happen" in answer(out)["text"]
    Exchange.how = "happened"
    code, out, _ = run("split", "btc-updown-5m-4000000200", "10", "--real", "--json")
    assert code == 1 and "did happen" in answer(out)["text"]
    assert len(Exchange.sent) == 1  # nothing was sent twice
    Exchange.how = "done"
    assert run("split", "btc-updown-5m-4000000200", "10", "--real")[0] == 0


def permit_token(run, monkeypatch, capsys, tmp_path, *words):
    monkeypatch.setattr("sys.stdout.isatty", lambda: False, raising=False)
    code, out, err = run("permit", *words)
    assert code == 0 and "without asking again" in err
    return out.strip()


def test_a_permit_replaces_the_terminal_up_to_its_amount(run, monkeypatch, capsys, tmp_path):
    token = permit_token(run, monkeypatch, capsys, tmp_path, "--max", "25")
    assert len(token) == 64
    assert token not in (tmp_path / "real" / "permit.json").read_text()
    monkeypatch.setenv("UPDOWN_PERMIT", token)
    monkeypatch.setattr(manual, "at_a_terminal", lambda: False)
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("nobody is there to answer"))
    assert run("split", "btc-5", "20", "--real")[0] == 0
    code, out, _ = run("split", "btc-5", "6", "--real", "--json")
    assert code == 1 and "permit" in answer(out)["text"] and len(Exchange.sent) == 1
    assert run("merge", "btc-5", "20", "--real")[0] == 0  # merging only brings money back
    Exchange.how = "refused"
    assert run("split", "btc-5", "5", "--real")[0] == 1
    Exchange.how = "done"
    assert run("split", "btc-5", "5", "--real")[0] == 0  # the refused one was given back


def test_an_unknown_split_stays_counted_in_the_permit(run, monkeypatch, capsys, tmp_path):
    token = permit_token(run, monkeypatch, capsys, tmp_path, "--max", "25")
    monkeypatch.setenv("UPDOWN_PERMIT", token)
    Exchange.how = "raises"
    assert run("split", "btc-5", "20", "--real")[0] == 3
    with pytest.raises(ValueError, match="permit"):
        permit.spend(tmp_path / "real", token, 6)


@pytest.mark.parametrize("token", ["", "0" * 64, "no"])
def test_a_wrong_permit_allows_nothing(run, monkeypatch, capsys, tmp_path, token):
    permit_token(run, monkeypatch, capsys, tmp_path, "--max", "25")
    monkeypatch.setenv("UPDOWN_PERMIT", token or "x")
    code, out, _ = run("split", "btc-5", "1", "--real", "--json")
    assert code == 1 and "permit" in answer(out)["text"] and Exchange.sent == []


def test_a_permit_ends(tmp_path):
    token = permit.make(tmp_path, 10, 2, now=1000)
    permit.check(tmp_path, token, now=1000 + 7199)
    with pytest.raises(ValueError, match="permit"):
        permit.check(tmp_path, token, now=1000 + 7200)


def test_with_a_permit_nothing_is_asked(run, monkeypatch, capsys, tmp_path):
    token = permit_token(run, monkeypatch, capsys, tmp_path, "--max", "25")
    monkeypatch.setenv("UPDOWN_PERMIT", token)
    monkeypatch.delenv("UPDOWN_RELAYER_KEY")
    code, out, _ = run("split", "btc-5", "1", "--real", "--json")
    assert code == 1 and "environment" in answer(out)["text"]


@pytest.mark.parametrize(
    "words, stdin, stdout, typed",
    [
        (("--max", "25"), False, False, "trade real money"),
        (("--max", "25"), True, True, "trade real money"),  # it would show on the screen
        (("--max", "25"), True, False, "yes"),
        (("--max", "0"), True, False, "trade real money"),
        (("--max", "nan"), True, False, "trade real money"),
        (("--max", "25", "--hours", "48"), True, False, "trade real money"),
    ],
)
def test_no_permit_without_a_person(run, monkeypatch, tmp_path, words, stdin, stdout, typed):
    monkeypatch.setattr(commands, "at_a_terminal", lambda: stdin)
    monkeypatch.setattr("sys.stdout.isatty", lambda: stdout, raising=False)
    monkeypatch.setattr("builtins.input", lambda *a: typed)
    code, out, _ = run("permit", *words)
    assert code == 1 and out == ""
    assert not (tmp_path / "real" / "permit.json").exists()


def test_the_lock_is_given_back(run):
    for _ in range(2):
        assert run("split", "btc-5", "1", "--real")[0] == 0
    Exchange.how = "raises"
    run("split", "btc-5", "1", "--real")
    asyncio.run(asyncio.sleep(0))
    Exchange.how = "done"
    assert run("split", "eth-5", "1", "--real")[0] == 0


@pytest.mark.parametrize(
    "words",
    [
        ["split", "btc-5", "1", "--real", "--json"],
        ["permit", "--max", "5"],
    ],
)
def test_an_empty_input_is_not_a_person(tmp_path, words):
    """On Windows the empty input says it is a terminal. Nothing may wait for it."""
    code = "import sys; from updown.cli import main; sys.exit(main(sys.argv[1:]))"
    env = {k: v for k, v in os.environ.items() if not k.startswith("UPDOWN_")}
    env["PYTHONPATH"] = os.pathsep.join(sys.path)
    done = subprocess.run(
        [sys.executable, "-c", code, *words, "--data", str(tmp_path)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        env=env,
    )
    assert done.returncode == 1 and "terminal" in done.stdout + done.stderr

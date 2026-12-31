import os
import subprocess
import sys
from pathlib import Path

import pytest

import updown
from updown import cli


def test_a_backtest_in_the_terminal(capsys):
    assert cli.main(["backtest", "--demo", "fair-price:Five orders", "late-shots"]) == 0
    text = capsys.readouterr().out
    assert "562 markets" in text and "Fair price (Five orders)" in text and "Late shots" in text


def test_the_list_of_strategies(capsys):
    assert cli.main(["strategies"]) == 0
    text = capsys.readouterr().out
    for name in ("fair-price", "sudden-drop", "late-shots", "favorite", "presets: "):
        assert name in text


def test_a_mistake_is_explained(tmp_path, capsys):
    assert cli.main(["backtest", "--data", str(tmp_path), "fair-price"]) == 1
    assert "Nothing is recorded yet" in capsys.readouterr().err
    assert cli.main(["backtest", "--demo", "fair-price,nothing=3"]) == 1
    assert "nothing" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["btc", "btc-7", "dog-5", "btc-5-5"])
def test_an_unknown_market(name):
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["run", "--markets", name])


def test_the_markets():
    args = cli.build_parser().parse_args(["run", "--markets", "btc-5", "ETH-15"])
    assert args.markets == [("btc", 5), ("eth", 15)]
    assert len(cli.build_parser().parse_args(["run"]).markets) == 9


def test_a_backtest_with_slower_orders(capsys):
    def profit(*more):
        assert cli.main(["backtest", "--demo", "late-shots", *more]) == 0
        return capsys.readouterr().out.splitlines()[1]

    assert "+55.43 $" in profit("--delay", "0.2")
    assert "+55.43 $" not in profit("--delay", "2")


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows calls it a terminal")
def test_real_money_is_refused_when_nobody_can_type(tmp_path):
    limits = ["--max-order", "2", "--max-market", "2", "--max-day", "5", "--max-loss", "5"]
    command = [sys.executable, "-m", "updown", "trade", "fair-price", "--real", *limits]
    told = subprocess.run(
        [*command, "--data", str(tmp_path)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=20,
        env=os.environ | {"PYTHONPATH": str(Path(updown.__file__).parents[1])},
    )
    assert told.returncode == 1
    assert "in a terminal" in told.stderr

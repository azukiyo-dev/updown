import pytest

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

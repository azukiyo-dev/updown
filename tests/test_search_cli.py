"""`updown search` and `updown check` in the terminal."""

import csv

import pytest
from recordings import outcomes, record

from updown import cli
from updown.search import find


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    record(folder / "updown.db", outcomes(200, dear=1.0))
    return str(folder)


def files(data):
    from pathlib import Path

    return sorted(Path(data, "searches").glob("*.csv"))


def test_a_search(data, capsys):
    words = [
        "search",
        "favorite",
        "--data",
        data,
        "--vary",
        "price=0.75:0.9:0.05",
        "--workers",
        "1",
    ]
    assert cli.main(words) == 0
    text = capsys.readouterr().out
    assert "200 markets of btc 5 min: the first 140 to search, the last 60 to check" in text
    assert "5 combinations" in text and "5 of 5 tried" in text
    assert "(the current settings)" in text and "price=0.75" in text
    assert "with the same results" in text
    assert "holds up" in text
    assert "passes every test: favorite" in text and "updown check favorite" in text
    (path,) = files(data)
    assert str(path) in text
    with open(path, encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert rows[0]["verdict"] == "holds" and rows[0]["passes"] == "yes"
    assert rows[-1]["verdict"] == ""  # loses, so it was not tested


def test_without_the_tests_of_the_best(data, capsys):
    words = ["search", "favorite", "--data", data, "--tries", "3", "--check", "0", "--workers", "1"]
    assert cli.main(words) == 0
    text = capsys.readouterr().out
    assert "3 of 3 tried" in text and "verdict" not in text


def test_ctrl_c_keeps_what_was_found(data, capsys, monkeypatch):
    played = find.measure
    calls = []

    def stopped(job):
        calls.append(job)
        if len(calls) > 2:
            raise KeyboardInterrupt
        return played(job)

    monkeypatch.setattr(find, "measure", stopped)
    monkeypatch.setattr(find.Search, "chunk", 2)
    words = ["search", "favorite", "--data", data, "--tries", "9", "--workers", "1"]
    assert cli.main(words) == 0
    text = capsys.readouterr().out
    assert "Stopped after 4 of 9" in text
    assert " left" not in text.split("Stopped after")[0].splitlines()[-1]
    (path,) = files(data)
    assert len(path.read_text(encoding="utf-8").splitlines()) == 5


def test_two_processes(data, capsys):
    words = ["search", "favorite", "--data", data, "--vary", "price=0.85,0.9", "--workers", "2"]
    assert cli.main(words) == 0
    assert "3 of 3 tried" in capsys.readouterr().out


def test_a_check(data, capsys):
    words = ["check", "favorite,price=0.85", "--data", data, "--workers", "1"]
    assert cli.main(words) == 0
    text = capsys.readouterr().out
    for words in ("Slices of time", "Random draws", "Biggest slice", "3 best markets", "Days",
                  "Other coins", "Enough markets", "Hours (UTC)", "Verdict: It holds up",
                  "Strong:"):  # fmt: skip
        assert words in text


def test_a_check_on_the_demo(capsys):
    words = ["check", "fair-price:Five orders", "--demo", "--draws", "500", "--workers", "1"]
    assert cli.main(words) == 0
    text = capsys.readouterr().out
    assert "562 markets" in text and "Verdict: " in text


@pytest.mark.parametrize(
    "words, text",
    [
        (["search", "favorite", "--demo", "--vary", "nothing=1"], "no setting named nothing"),
        (["search", "nothing", "--demo"], "No strategy named nothing"),
        (["check", "favorite", "--market", "eth-5", "--demo"], "No recorded market"),
    ],
)
def test_a_mistake_is_explained(capsys, words, text):
    assert cli.main(words) == 1
    assert text in capsys.readouterr().err


def test_nothing_recorded_yet(tmp_path, capsys):
    assert cli.main(["search", "favorite", "--data", str(tmp_path)]) == 1
    assert "Nothing is recorded yet" in capsys.readouterr().err


def test_the_number_of_results_to_test():
    parser = cli.build_parser()
    assert parser.parse_args(["search", "favorite"]).check == 10
    assert parser.parse_args(["search", "favorite", "--check", "all"]).check is None
    with pytest.raises(SystemExit):
        parser.parse_args(["search", "favorite", "--check", "some"])
    args = parser.parse_args(["search", "favorite", "--vary", "a=1", "--vary", "b=2", "c=3"])
    assert args.vary == ["a=1", "b=2", "c=3"]

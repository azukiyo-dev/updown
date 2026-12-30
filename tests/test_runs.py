import json
import time

import pytest

from updown import runs, rust


def write(folder, name="maker/20270115-120000", **fields):
    now = time.time() * 1000
    state = {
        "schema": 1, "bot": "maker", "mode": "real", "status": "running", "started": now,
        "time": now, "market": {"asset": "btc", "minutes": 5},
        "strategies": [{"id": "a", "name": "A", "curve": [[now, 2]]}, {"id": "b", "name": "B"}],
        **fields,
    }  # fmt: skip
    path = folder / name
    path.mkdir(parents=True)
    (path / "state.json").write_text(json.dumps(state))
    return path


def test_each_strategy_of_a_program_is_shown(tmp_path):
    write(tmp_path)
    first, second = runs.states(tmp_path)
    assert first["id"] == "maker/20270115-120000/a" and second["strategy"]["name"] == "B"
    assert (first["asset"], first["minutes"], first["mode"]) == ("btc", 5, "real")
    assert first["strategy"]["curve"][0][0] == pytest.approx(time.time(), abs=5)


def test_a_silent_program_is_lost(tmp_path):
    write(tmp_path, time=(time.time() - 60) * 1000)
    write(tmp_path, "maker/20270115-130000", status="halted", time=0)
    assert [s["status"] for s in runs.states(tmp_path)] == ["halted"] * 2 + ["lost"] * 2


def test_a_broken_or_unknown_file_is_skipped(tmp_path):
    (write(tmp_path) / "state.json").write_text("{oops")
    write(tmp_path, "maker/20270115-130000", schema=2)
    assert runs.states(tmp_path) == []


def test_the_events_of_one_strategy(tmp_path):
    path = write(tmp_path)
    lines = [
        {"time": 1000, "strategy": "a", "kind": "fill"},
        {"time": 2000, "strategy": "b", "kind": "fill"},
        {"time": 3000, "kind": "note"},
    ]
    text = "\n".join(json.dumps(line) for line in lines) + '\n{"time": 4000, "ki'
    (path / "events.jsonl").write_text(text)
    found = runs.events(tmp_path, "maker/20270115-120000", "a")
    assert [event["time"] for event in found] == [1, 3]


def test_the_stop_file(tmp_path):
    path = write(tmp_path)
    runs.ask_to_stop(tmp_path, "maker/20270115-120000")
    assert (path / "stop").exists()


@pytest.mark.parametrize("name", ["../secret", "maker", "", "maker/../../x", "maker/unknown"])
def test_nothing_outside_the_runs_can_be_touched(tmp_path, name):
    inside = tmp_path / "runs"
    write(inside)
    (tmp_path / "secret").mkdir()
    (tmp_path / "secret" / "state.json").write_text("{}")
    with pytest.raises(ValueError):
        runs.ask_to_stop(inside, name)
    with pytest.raises(ValueError):
        runs.events(inside, name, "a")


def test_without_the_rust_part_the_page_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.setattr(rust, "find", lambda name="": None)
    with pytest.raises(ValueError, match="cargo build"):
        rust.start_simulator(tmp_path, "btc", 5)

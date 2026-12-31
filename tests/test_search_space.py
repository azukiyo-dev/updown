"""The values a search tries."""

from dataclasses import replace

import pytest

from updown.search import space
from updown.strategies import Setting, make
from updown.strategies.favorite import Favorite

FAVORITE = make("favorite")
FAIR = make("fair-price")


def grid(words, strategy=FAVORITE):
    return space.parse_vary(words, type(strategy), strategy.values)


def test_the_values_of_a_range_and_of_a_list():
    axes = grid(["price=0.8:0.9:0.05", "begin=40,60,90", "loss=0"])
    assert axes == {"price": [0.8, 0.85, 0.9], "begin": [40, 60, 90], "loss": [0]}
    assert grid(["price=0.8:0.93:0.05"])["price"] == [0.8, 0.85, 0.9]
    assert grid(["edge=0.02:0.2:0.02"], FAIR)["edge"] == pytest.approx(
        [0.02 * i for i in range(1, 11)]
    )


def test_a_name_alone_gets_values_around_the_current_one():
    values = grid(["price"])["price"]
    assert len(values) >= 5 and FAVORITE.price in values
    assert all(0.5 <= value <= 0.99 for value in values)


def test_without_names_every_main_setting_but_the_size_is_tried():
    axes = space.automatic(type(FAIR), FAIR.values)
    assert set(axes) == {s.key for s in FAIR.settings if not s.section} - {"stake"}
    pairs = make("sell-pairs")
    assert "shares" not in space.automatic(type(pairs), pairs.values)
    for setting in FAIR.settings:
        if setting.key in axes:
            assert FAIR.values[setting.key] in axes[setting.key]


@pytest.mark.parametrize(
    "word, text",
    [
        ("nothing=1", "no setting named nothing"),
        ("price=0.2", "between"),
        ("price=0.8:0.9:0", "step"),
        ("price=0.9:0.8:0.05", "backwards"),
        ("price=0.8:0.9", "from:to:step"),
        ("price=high", "not a number"),
        ("price=", "not a number"),
    ],
)
def test_a_wrong_value_is_explained(word, text):
    with pytest.raises(ValueError, match=text):
        grid([word])


def test_a_setting_named_twice_is_refused():
    with pytest.raises(ValueError, match="twice"):
        grid(["price=0.8", "price=0.9"])


def test_every_combination_when_there_are_few_enough():
    axes = grid(["price=0.8,0.9", "begin=40,60"])
    combos, total = space.draw(type(FAVORITE), FAVORITE.values, axes, tries=100)
    assert total == 4
    assert combos[0] == {}  # the current settings come first
    full = {tuple(sorted((FAVORITE.values | c).items())) for c in combos}
    assert len(full) == len(combos) == 5  # price 0.88 and begin 60 are not on the grid


def test_the_current_settings_are_not_tried_twice():
    axes = grid(["price=0.88,0.9"])
    combos, total = space.draw(type(FAVORITE), FAVORITE.values, axes, tries=100)
    assert combos == [{}, {"price": 0.9}] and total == 2


def test_the_draw_is_limited_and_can_be_repeated():
    axes = grid(["price=0.6:0.98:0.01", "begin=40:200:10"])
    one = space.draw(type(FAVORITE), FAVORITE.values, axes, tries=50, seed=3)
    assert one == space.draw(type(FAVORITE), FAVORITE.values, axes, tries=50, seed=3)
    assert one != space.draw(type(FAVORITE), FAVORITE.values, axes, tries=50, seed=4)
    combos, total = one
    assert len(combos) == 50 and total == 39 * 17
    assert len({tuple(sorted(c.items())) for c in combos}) == 50


def test_impossible_combinations_are_left_out():
    axes = grid(["lowest=0.5,0.9", "highest=0.7,0.95"], FAIR)
    combos, total = space.draw(type(FAIR), FAIR.values, axes, tries=100)
    assert total == 3
    assert {"lowest": 0.9, "highest": 0.7} not in combos
    axes = grid(["begin=20,60", "stop=10,30"])
    combos, total = space.draw(type(FAVORITE), FAVORITE.values, axes, tries=100)
    assert total == 3 and {"begin": 20, "stop": 30} not in combos
    with pytest.raises(ValueError, match="No possible"):
        space.draw(type(FAVORITE), FAVORITE.values, grid(["begin=10", "stop=90"]), tries=10)


def test_a_very_large_space_is_drawn_from_without_listing_it():
    axes = space.automatic(type(FAIR), FAIR.values)
    combos, total = space.draw(type(FAIR), FAIR.values, axes, tries=140_000)
    assert total > 100_000_000
    assert len(combos) == 140_000
    assert len({tuple(sorted(c.items())) for c in combos}) == 140_000
    assert all((FAIR.values | c)["lowest"] <= (FAIR.values | c)["highest"] for c in combos[:500])


class Long(Favorite):
    """A strategy with more settings, most of them in a section."""

    id = "long"
    settings = (
        *Favorite.settings,
        Setting("quiet", "Quiet", 0, 0, 10, 1, section="Filters"),
        Setting("wide", "Wide", 0, 0, 10, 1, section="Filters"),
    )
    presets = {"Filtered": {"wide": 8}}


MAIN = {"price", "highest", "begin", "stop", "loss", "drop", "take"}


def test_settings_in_a_section_are_only_tried_when_they_are_turned_on():
    assert set(space.automatic(Long, Long().values)) == MAIN
    assert set(space.automatic(Long, Long("Filtered").values)) == MAIN | {"wide"}
    assert set(space.automatic(Long, Long(quiet=3).values)) == MAIN | {"quiet"}
    assert list(space.parse_vary(["quiet"], Long, Long().values)) == ["quiet"]


def test_a_strategy_with_every_setting_in_a_section_is_still_searched():
    class Hidden(Long):
        settings = tuple(replace(s, section="All") for s in Long.settings)

    assert set(space.automatic(Hidden, Hidden().values)) == {s.key for s in Long.settings} - {
        "stake"
    }

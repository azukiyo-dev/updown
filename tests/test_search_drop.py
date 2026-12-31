"""When a combination is dropped before it has seen every market."""

from random import Random

from updown.search import drop


def compare(mine, theirs):
    diff = drop.Diff()
    for a, b in zip(mine, theirs):
        diff.add(a - b)
    return diff


def draws(count, won, gain, loss, seed):
    random = Random(seed)
    return [gain if random.random() < won else -loss for _ in range(count)]


def test_one_that_loses_again_and_again_is_dropped():
    assert drop.clearly_worse(compare(draws(100, 0.2, 1, 1, 1), [0.0] * 100))


def test_one_that_is_only_a_little_behind_is_kept():
    best = draws(100, 0.92, 1, 10, 1)
    behind = [value - 0.05 if i % 3 == 0 else value for i, value in enumerate(best)]
    behind[7] -= 10  # one bad market more
    assert sum(behind) < sum(best)
    assert not drop.clearly_worse(compare(behind, best))


def test_two_that_differ_in_a_few_markets_are_not_compared():
    best = [1.0] * 100
    worse = [1.0] * 81 + [0.5] * 19
    assert not drop.clearly_worse(compare(worse, best))
    assert drop.clearly_worse(compare([1.0] * 80 + [0.5] * 20, best))


def test_the_same_results_are_kept():
    assert not drop.clearly_worse(compare([1.0, -2.0] * 50, [1.0, -2.0] * 50))


def test_good_ones_are_very_rarely_dropped():
    """1 000 combinations as good as the reference, each with its own luck."""
    reference = draws(200, 0.9, 1, 9, 0)
    dropped = sum(
        drop.clearly_worse(compare(draws(200, 0.9, 1, 9, seed), reference))
        for seed in range(1, 1001)
    )
    assert dropped <= 20


def test_one_that_almost_never_plays_cannot_get_enough_markets():
    assert drop.cannot_reach(played=0, seen=49, markets=393)
    assert not drop.cannot_reach(played=1, seen=49, markets=393)
    assert not drop.cannot_reach(played=20, seen=196, markets=393)
    assert drop.cannot_reach(played=5, seen=196, markets=393)
    assert not drop.cannot_reach(played=0, seen=10, markets=25)  # nobody could reach 30


def test_the_first_looks_are_spread_over_the_whole_period():
    markets = list(range(400))
    looks = drop.looks(markets)
    assert [len(look) for look in looks] == [50, 50, 100]
    seen = [start for look in looks for start in look]
    assert len(seen) == len(set(seen)) == 200
    assert min(looks[0]) == 0 and max(looks[0]) >= 200
    assert all(look == sorted(look) for look in looks)


def test_with_few_markets_nothing_is_dropped_early():
    assert drop.looks(list(range(79))) == []
    assert len(drop.looks(list(range(200)))) == 2  # 25 markets are too few to judge

import numpy as np
import pandas as pd
import pytest

from biketriplab.analysis import Options, _scale_with_tails, daily_rank, iqr_scores, proportional_rank
from biketriplab.context import _mid_cdf, _quantile, choose_minimum, references


def test_vectorized_statistics_match_direct_definitions():
    rng = np.random.default_rng(10)
    values = []
    starts = []
    sizes = []
    query = []
    expected = []
    for size in (1, 2, 3, 4, 11, 63, 64, 129, 321):
        group = rng.integers(0, 23, size=size)
        for v in range(-1, 25):
            starts.append(len(values))
            sizes.append(size)
            query.append(v)
            expected.append(
                [
                    ((group < v).sum() + 0.5 * (group == v).sum()) / size,
                    *np.quantile(group, [0.1, 0.5, 0.9]),
                ]
            )
        values.extend(sorted(group))
    args = (np.array(values), np.array(starts), np.array(sizes))
    actual = np.column_stack(
        [_mid_cdf(*args, np.array(query)), *(_quantile(*args, x) for x in (0.1, 0.5, 0.9))]
    )
    np.testing.assert_allclose(actual, expected)


def frame(a, b, t, hour=8, weekday=1):
    return dict(
        a=a, b=b, same=a == b, seconds=t, meters=1000, speed=3600 / t, hour=hour, weekday=weekday
    )


def test_directional_routes_backoff_ties_and_absence():
    hist = pd.DataFrame([frame("A", "B", 100)] * 6 + [frame("B", "A", 300)] * 4)
    q = pd.DataFrame(
        [
            frame("B", "A", 300),
            frame("A", "B", 200, weekday=6),
            frame("X", "A", 300),
            frame("X", "A", 500, hour=17),
            frame("Z", "Z", 100),
        ]
    )
    ref = references(hist, q, minimum=4)
    assert ref.level.tolist() == [1, 2, 3, 4, 0]
    assert ref.n.tolist() == [4, 6, 10, 10, 0]
    assert ref.p_time.tolist() == [0.5, 1, 0.8, 1, 0.5]
    np.testing.assert_allclose(ref.median[:4], [300, 100, 100, 100])
    assert np.isnan(ref.median[-1]) and ref.ratio[-1] == 0
    assert references(hist, q, 4, "no_slot").level.tolist() == [2, 2, 4, 4, 0]
    assert references(hist, q, 4, "no_same").level[-1] == 3
    assert references(hist, q, 4, "no_od").level[0] == 3
    # Other queries, even repeated ones, cannot change a historical reference.
    large = references(hist, pd.concat([q] * 30, ignore_index=True), 4)
    np.testing.assert_array_equal(ref.features(), large.features()[: len(q)])


def test_minimum_does_not_use_test_and_prefers_larger_tied_group():
    history = pd.DataFrame([frame("A", "B", 100)] * 40)
    x, grid = choose_minimum(history, history)
    assert x == 30 and all(r["mae_log"] == 0 and r["coverage"] == 1 for r in grid)


def test_iqr_constant_and_percentile_tails():
    h = pd.DataFrame([frame("A", "B", 100)] * 4)
    scores = iqr_scores(h, pd.DataFrame([frame("A", "B", 100), frame("A", "B", 101)]))
    np.testing.assert_array_equal(scores, [0, 1])
    c = np.array([0.2, 0.5, 0.5, 0.6])
    x = _scale_with_tails(c, np.array([0.1, 0.2, 0.3, 0.5, 0.6, 0.8, 1]))
    assert (np.diff(x) > 0).all() and x[3] == 0.5 and 0 < x[0] < x[-1] < 1


def test_daily_rank_fixed_order_on_ties():
    dates = np.array(["a", "b", "a", "b", "a"])
    assert daily_rank([7, 7, 4, 8, 7], dates).tolist() == [1, 2, 3, 1, 2]


def test_quota_each_prefix_all_group_sizes():
    rng = np.random.default_rng(2027)
    for n in range(1, 44):
        for nsame in range(n + 1):
            same = rng.permutation(np.arange(n) < nsame)
            dates = np.repeat("2025-08-01", n)
            r = daily_rank(rng.integers(0, 6, size=n), dates)
            ranks = proportional_rank(r, dates, same)
            order = np.argsort(ranks)
            assert np.array_equal(ranks[order], np.arange(1, n + 1))
            assert np.all(np.abs(np.cumsum(same[order]) * n - np.arange(1, n + 1) * nsame) * 2 <= n)
            for g in (False, True):
                assert np.all(np.diff(r[order][same[order] == g]) > 0)
    dates = np.array(["a", "a", "b", "b"])
    np.testing.assert_array_equal(
        proportional_rank(np.array([1, 2, 1, 2]), dates, np.array([False, True, True, True])),
        [2, 1, 1, 2],
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"daily": 0},
        {"daily": 201},
        {"trees": 2},
        {"clusters": 9},
        {"width": 5},
        {"minimum": 5},
        {"seed": -1},
    ],
)
def test_invalid_parameters_are_rejected(kwargs):
    with pytest.raises(ValueError):
        Options(**kwargs)

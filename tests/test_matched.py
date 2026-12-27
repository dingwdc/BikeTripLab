import numpy as np

from scripts.matched_quota import paired_interval


def test_interval_is_paired_by_day():
    a = np.array([7, 1, 3])
    b = np.array([6, 0, 2])
    idx = np.array([[0, 1, 0], [1, 2, 2], [2, 2, 2]])
    assert paired_interval(a, b, idx) == dict(mean=1.0, lower=1.0, upper=1.0, wins=3, ties=0, losses=0)
    out = paired_interval(np.array([6, 1, 0]), b, idx)
    assert out["wins"] == out["losses"] == out["ties"] == 1
    assert out["lower"] < 0 < out["upper"]

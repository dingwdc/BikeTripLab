"""Directional, historical reference distributions with explicit backoff.

Only the history is sorted and counted. Query rows never condition each other.
Integer group keys index a contiguous segment of the time/speed order statistics.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

LEVELS = ["参照不足", "站点对 · 时段 · 星期类型", "相同站点对", "里程段 · 时段", "相近里程"]
VARIANTS = {"full", "no_od", "no_slot", "no_same"}


@dataclass
class Reference:
    level: np.ndarray
    n: np.ndarray
    median: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    p_time: np.ndarray
    p_speed: np.ndarray
    ratio: np.ndarray

    @classmethod
    def empty(cls, n: int):
        return cls(
            np.zeros(n, dtype="int8"),
            np.zeros(n, dtype="int32"),
            *(np.full(n, np.nan) for _ in range(3)),
            np.full(n, 0.5),
            np.full(n, 0.5),
            np.zeros(n),
        )

    def features(self):
        return np.column_stack((self.p_time, self.p_speed, self.ratio))

    def coverage(self):
        return [int(x) for x in np.bincount(self.level, minlength=5)]

    def slice(self, key):
        return Reference(*(a[key] for a in vars(self).values()))


def _group_keys(history, query, variant, width):
    """Generate matching integer keys. Codes of unknown stations never match history."""
    if variant not in VARIANTS or width not in (2, 3, 4, 6, 8, 12):
        raise ValueError("参照配置无效。")
    hist_ids = pd.Index(
        pd.concat([history.a.astype(str), history.b.astype(str)], ignore_index=True).unique()
    )
    base = len(hist_ids) + 1
    bins = np.unique(np.quantile(history.meters, np.arange(1, 12) / 12))

    def keys(frame):
        slot = frame.hour.to_numpy(dtype="int64") // width
        weekend = (frame.weekday.to_numpy() >= 5).astype("int64")
        a = hist_ids.get_indexer(frame.a.astype(str)) + 1
        b = hist_ids.get_indexer(frame.b.astype(str)) + 1
        od = a * base + b
        distance = np.searchsorted(bins, frame.meters, side="right")
        if variant != "no_same":
            distance = distance * 2 + frame.same.to_numpy(dtype="int64")
        # Equality of the two stations is intrinsic to OD. The no_same ablation
        # removes explicit separation only in the backoff tiers.
        return {1: (od * 24 + slot) * 2 + weekend, 2: od, 3: distance * 24 + slot, 4: distance}

    h, q = keys(history), keys(query)
    for level in (1, 2, 3, 4):
        if variant == "no_od" and level in (1, 2):
            continue
        if variant == "no_slot" and level in (1, 3):
            continue
        yield level, h[level], q[level]


def _positions(hkeys, qkeys):
    keys, count = np.unique(hkeys, return_counts=True)
    group = np.searchsorted(keys, qkeys)
    group = np.clip(group, 0, len(keys) - 1)
    start = np.cumsum(count) - count
    return start[group], np.where(keys[group] == qkeys, count[group], 0)


def _quantile(sorted_values, start, size, p):
    x = (size - 1) * p
    lo = x.astype("int64")
    hi = np.minimum(lo + 1, size - 1)
    lower = sorted_values[start + lo]
    return lower + (x - lo) * (sorted_values[start + hi] - lower)


def _mid_cdf(sorted_values, start, size, values):
    """Vectorized binary search inside each group's [start, start+size).

    Use mid-ranks for ties. Neutral ranks for a constant group that matches q.
    """

    def bound(right):
        lo = start.copy()
        hi = start + size
        while np.any(lo < hi):
            mid = (lo + hi) // 2
            x = sorted_values[np.minimum(mid, len(sorted_values) - 1)]
            advance = (x <= values if right else x < values) & (lo < hi)
            lo = np.where(advance, mid + 1, lo)
            hi = np.where(advance, hi, mid)
        return lo - start

    return (bound(False) + bound(True)) / (2 * size)


def references(
    history: pd.DataFrame, query: pd.DataFrame, minimum=20, variant="full", width=4
) -> Reference:
    if minimum < 2:
        raise ValueError("历史分组至少需要 2 条行程。")
    out = Reference.empty(len(query))
    for level, hk, qk in _group_keys(history, query, variant, width):
        idx = np.flatnonzero(out.level == 0)
        if not len(idx):
            break
        start, count = _positions(hk, qk[idx])
        take = count >= minimum
        if not take.any():
            continue
        idx, start, count = idx[take], start[take], count[take]
        out.level[idx] = level
        out.n[idx] = count
        for name, field in (("seconds", out.p_time), ("speed", out.p_speed)):
            hv = history[name].to_numpy()
            sorted_values = hv[np.lexsort((hv, hk))]
            qv = query[name].to_numpy()[idx]
            field[idx] = _mid_cdf(sorted_values, start, count, qv)
            if name == "seconds":
                for attr, p in [("lower", 0.1), ("median", 0.5), ("upper", 0.9)]:
                    getattr(out, attr)[idx] = _quantile(sorted_values, start, count, p)
                out.ratio[idx] = np.log(qv) - np.log(out.median[idx])
    return out


def choose_minimum(history, validation, width=4, options=(10, 20, 30)):
    """Choose by July median-prediction loss only. No test outcomes or labels."""
    warm = []
    log_time = np.log(validation.seconds.to_numpy())
    neutral = np.log(history.seconds.median())
    for minimum in options:
        prediction = np.full(len(validation), neutral, dtype=float)
        assigned = np.zeros(len(validation), dtype=bool)
        for _, hk, qk in _group_keys(history, validation, "full", width):
            idx = np.flatnonzero(~assigned)
            if not len(idx):
                break
            start, count = _positions(hk, qk[idx])
            keep = count >= minimum
            idx = idx[keep]
            if len(idx):
                t = history.seconds.to_numpy()
                v = t[np.lexsort((t, hk))]
                prediction[idx] = np.log(_quantile(v, start[keep], count[keep], 0.5))
                assigned[idx] = True
        warm.append(
            dict(
                minimum=int(minimum),
                mae_log=float(np.abs(log_time - prediction).mean()),
                coverage=float(assigned.mean()),
            )
        )
    best = min(warm, key=lambda d: (d["mae_log"], -d["coverage"], -d["minimum"]))
    return best["minimum"], warm

"""Time-split anomaly ranking. Evaluation signals never enter the feature matrices."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from itertools import combinations
from time import perf_counter

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from threadpoolctl import threadpool_limits

from .clean import CLOCK_LIMIT, Dataset
from .context import LEVELS, Reference, choose_minimum, references
from .patterns import fit_patterns, phase, summarize_patterns
from .spatial import spatial_report

METHODS = {
    "iqr": "全局 IQR",
    "base": "基础孤立森林",
    "context": "分层孤立森林",
    "balanced": "分组配额",
    "no_od": "移除站点对",
    "no_slot": "移除时段分组",
    "no_same": "合并同站参照",
    "elapsed": "按时间戳时长重训",
    "random": "随机对照",
}


@dataclass(frozen=True)
class Options:
    seed: int = 2027
    daily: int = 50
    trees: int = 128
    width: int = 4
    minimum: int = 0
    clusters: int = 0
    extended: bool = True

    def __post_init__(self):
        if self.width not in (2, 3, 4, 6, 8, 12) or self.minimum not in (0, 10, 20, 30):
            raise ValueError("时间段宽度或最小样本数不合法。")
        if not (1 <= self.daily <= 200 and 16 <= self.trees <= 300 and 0 <= self.seed <= 2147483644):
            raise ValueError("日复核量、种子或树数量超出允许区间。")
        if self.clusters and not 3 <= self.clusters <= 8:
            raise ValueError("簇数应为 3 到 8，或使用 0 自动选择。")


@dataclass
class Experiment:
    test: pd.DataFrame
    report: dict
    rejected: pd.DataFrame
    scores: dict[str, np.ndarray]
    ranks: dict[str, np.ndarray]


def base_features(df: pd.DataFrame):
    # Absolute time residuals and return hour are deliberately excluded.
    return np.column_stack(
        (
            np.log1p(df.seconds),
            np.log1p(df.meters),
            np.log1p(df.speed),
            *phase(df),
            (df.weekday >= 5).astype(float),
            df.same.astype(float),
        )
    )


def iqr_scores(train, test):
    names = ["seconds", "meters", "speed"]
    q1, q3 = np.quantile(train[names].to_numpy(), [0.25, 0.75], axis=0)
    spread = q3 - q1
    unit = np.where(spread > 0, spread, 1.0)
    raw = test[names].to_numpy()
    excursion = np.maximum((q1 - 1.5 * spread - raw) / unit, (raw - q3 - 1.5 * spread) / unit)
    return np.maximum(0.0, excursion.max(axis=1))


def daily_rank(score, dates):
    """Descending score, stable query order (end, then original input order) for ties."""
    n = len(score)
    pos = np.arange(n)
    order = np.lexsort((pos, -np.asarray(score), np.asarray(dates)))
    starts = np.r_[True, dates[order][1:] != dates[order][:-1]]
    ranks = np.zeros(n, dtype="int32")
    ranks[order] = pos - np.maximum.accumulate(pos * starts) + 1
    return ranks


def proportional_rank(rank, dates, same):
    """Interleave the two queues while preserving within-queue score order.

    After k picks on any completed day, exactly floor(k * n_same/n + 0.5)
    picks are same-station returns. No future day, labels or clock checks are used.
    """
    n = len(rank)
    out = np.empty(n, dtype="int32")
    order = np.lexsort((rank, dates))
    edges = np.r_[0, np.flatnonzero(dates[order][1:] != dates[order][:-1]) + 1, n]
    for lo, hi in zip(edges, edges[1:], strict=False):
        idx = order[lo:hi]
        group = same[idx]
        size = len(idx)
        positions = np.arange(1, size + 1, dtype="int64")
        counts = (2 * positions * int(group.sum()) + size) // (2 * size)
        slots = np.diff(counts, prepend=0).astype(bool)
        out[idx[group]] = positions[slots]
        out[idx[~group]] = positions[~slots]
    return out


def _forest(train, validation, test, options):
    forest = IsolationForest(
        n_estimators=options.trees,
        max_samples=min(512, len(train)),
        random_state=options.seed,
        n_jobs=1,
        contamination="auto",
    )
    forest.fit(train.astype("float32"))
    val = -forest.score_samples(validation.astype("float32"))
    scores = -forest.score_samples(test.astype("float32"))
    return val, scores


def _scale_with_tails(calibration, query):
    """Smoothed validation percentile. Keep order *also* outside validation extrema."""
    x, counts = np.unique(calibration, return_counts=True)
    n = len(calibration)
    q = (counts.cumsum() - counts * 0.5) / n
    scaled = np.interp(query, x, q)
    below = query < x[0]
    above = query > x[-1]
    scaled[below] = q[0] / (1 + x[0] - query[below])
    scaled[above] = 1 - (1 - q[-1]) / (1 + query[above] - x[-1])
    return scaled


def _context_scores(dataset, opt, minimum, base, variant):
    train, valid, test = dataset.train, dataset.validation, dataset.test
    query = pd.concat(
        [
            x[["a", "b", "meters", "seconds", "speed", "same", "hour", "weekday"]]
            for x in (train, valid, test)
        ],
        ignore_index=True,
    )
    ref = references(dataset.history, query, minimum, variant, opt.width)
    augmented = np.column_stack((base, ref.features()))
    cut1, cut2 = len(train), len(train) + len(valid)
    val, score = _forest(augmented[:cut1], augmented[cut1:cut2], augmented[cut2:], opt)
    return _scale_with_tails(val, score), ref.slice(slice(cut2, None))


def _with_elapsed(df):
    replacement = df.copy(deep=False)
    replacement["seconds"] = (df.end - df.start).dt.total_seconds()
    replacement["speed"] = df.meters / replacement.seconds * 3.6
    return replacement


def _labels(df, ref: Reference):
    """Describe observable discrepancies. These are not model contribution estimates."""
    bands = np.full(len(df), "多项特征联合偏离", dtype=object)
    bands[ref.p_speed >= 0.95] = "同类均速偏高"
    bands[ref.p_speed <= 0.05] = "同类均速偏低"
    bands[ref.p_time >= 0.95] = "同类时长偏长"
    bands[ref.p_time <= 0.05] = "同类时长偏短"
    bands[ref.level == 0] = "历史参照不足"
    bands[
        (ref.level != 0)
        & (ref.p_time > 0.05)
        & (ref.p_time < 0.95)
        & (ref.p_speed > 0.05)
        & (ref.p_speed < 0.95)
    ] = "无单项极端偏离"
    return bands


def _overlap(a, b):
    num = int((a & b).sum())
    return dict(shared=num, jaccard=num / max(int((a | b).sum()), 1))


def _audit(df, ranks, opt, ref):
    delta = df.delta.to_numpy()
    clock_valid = np.isfinite(delta)
    unusual = clock_valid & (np.abs(delta) > CLOCK_LIMIT)
    has_clock = bool(clock_valid.any())
    raw_rate = float(unusual.sum() / clock_valid.sum()) if has_clock else None
    days = df.date.astype(str).to_numpy()
    unique, dayids = np.unique(days, return_inverse=True)
    dayrows = np.bincount(dayids)
    all_rates = []
    for k, rank in ranks.items():
        pick = rank <= opt.daily
        checked = int((pick & clock_valid).sum())
        flagged = int((pick & unusual).sum()) if checked else None
        rate = flagged / checked if checked else None
        row = dict(
            method=k,
            name=METHODS[k],
            selected=int(pick.sum()),
            checked=checked,
            flagged=flagged,
            rate=rate,
            lift=rate / raw_rate if raw_rate and checked else None,
            same=int((pick & df.same.to_numpy()).sum()),
            sparse=int((pick & (ref.level >= 3)).sum()),
            median_seconds=float(df.seconds[pick].median()),
            median_meters=float(df.meters[pick].median()),
            day_hits=np.bincount(dayids[pick & unusual], minlength=len(unique)).tolist()
            if checked
            else [],
            threshold_counts={
                str(t): int((pick & clock_valid & (np.abs(delta) > t)).sum()) for t in (30, 60, 300)
            }
            if checked
            else {},
            **_overlap(pick, ranks["context"] <= opt.daily),
        )
        # The elapsed-duration sensitivity run directly uses clock elapsed time.
        # Its clock comparison would have different information available.
        if k == "elapsed":
            row.update(rate=None, flagged=None, lift=None, checked=0, day_hits=[], threshold_counts={})
        all_rates.append(row)
    paired = {}
    if has_clock:
        rates = {i["method"]: i for i in all_rates}
        for k in ("iqr", "base", "balanced", "no_od", "no_slot", "no_same", "random"):
            if k not in rates:
                continue
            diff = np.array(rates["context"]["day_hits"]) - np.array(rates[k]["day_hits"])
            rng = np.random.default_rng(opt.seed)
            sims = rng.choice(diff, size=(5000, len(diff)), replace=True).mean(axis=1)
            paired[k] = dict(
                mean=float(diff.mean()),
                wins=int((diff > 0).sum()),
                ties=int((diff == 0).sum()),
                interval=np.quantile(sims, [0.025, 0.975]).tolist(),
            )
    overlaps = []
    for a, b in combinations(ranks, 2):
        overlaps.append(dict(a=a, b=b, **_overlap(ranks[a] <= opt.daily, ranks[b] <= opt.daily)))
    return dict(
        days=unique.tolist(),
        daily_total=dayrows.tolist(),
        daily_same=(np.bincount(dayids, weights=df.same.to_numpy(dtype=float)) / dayrows).tolist(),
        daily_median_seconds=df.groupby("date", observed=True, sort=True).seconds.median().tolist(),
        clock_total=int(clock_valid.sum()),
        clock_flags=int(unusual.sum()) if has_clock else None,
        clock_rate=raw_rate,
        limit=CLOCK_LIMIT,
        metrics=all_rates,
        overlap=overlaps,
        paired=paired,
    )


def _summaries(df, ranks, opt, ref, labels, names):
    pick = ranks["balanced"] <= opt.daily
    heat = np.zeros((7, 24), dtype=int)
    hits = np.zeros_like(heat)
    np.add.at(heat, (df.weekday, df.hour), 1)
    np.add.at(hits, (df.weekday[pick], df.hour[pick]), 1)
    routes = (
        df.assign(picked=pick)
        .groupby(["a", "b"], observed=True, sort=False)
        .agg(
            n=("line", "size"),
            picks=("picked", "sum"),
            origin=("origin", "first"),
            destination=("destination", "first"),
            seconds=("seconds", "median"),
            meters=("meters", "median"),
        )
        .reset_index()
    )
    routes["rate"] = 1000 * routes.picks / routes.n
    routes = routes.sort_values(["n", "a", "b"], ascending=[False, True, True])
    hours = np.bincount(df.hour, minlength=24)
    return dict(
        levels=[
            dict(level=i, title=LEVELS[i], n=int(n), picked=int((pick & (ref.level == i)).sum()))
            for i, n in enumerate(ref.coverage())
        ],
        heat=heat.tolist(),
        hits=hits.tolist(),
        hours=hours.tolist(),
        routes=routes.head(60).to_dict("records"),
        route_count=len(routes),
        stations=int(pd.concat([df.a.astype(str), df.b.astype(str)]).nunique()),
        same=int(df.same.sum()),
        median_seconds=float(df.seconds.median()),
        median_meters=float(df.meters.median()),
        total_meters=float(df.meters.sum()),
        median_speed=float(df.speed.median()),
        patterns=summarize_patterns(df, labels, names, pick),
        original_patterns=summarize_patterns(df, labels, names, ranks["context"] <= opt.daily),
        reasons={str(k): int(v) for k, v in df.loc[pick, "reason"].value_counts().items()},
    )


def run(
    data: Dataset, opt: Options = Options(), progress: Callable[[int, str], None] | None = None
) -> Experiment:
    with threadpool_limits(limits=1):
        return _run(data, opt, progress or (lambda *_: None))


def _run(data, opt, step):
    start = perf_counter()
    step(20, "用验证集确定历史样本门槛")
    train, val, test = data.train, data.validation, data.test.copy()
    minimum, grid = choose_minimum(
        data.history, val, opt.width, (opt.minimum,) if opt.minimum else (10, 20, 30)
    )
    scores = {}
    elapsed = {}
    step(28, "拟合全局规则和基础孤立森林")
    t = perf_counter()
    scores["iqr"] = iqr_scores(train, test)
    elapsed["iqr"] = perf_counter() - t
    t = perf_counter()
    base = np.vstack([base_features(x) for x in (train, val, test)])
    j, i = len(train), len(train) + len(val)
    calibration, score = _forest(base[:j], base[j:i], base[i:], opt)
    scores["base"] = _scale_with_tails(calibration, score)
    elapsed["base"] = perf_counter() - t
    step(41, "构建历史站点对与里程参照")
    t = perf_counter()
    scores["context"], ref = _context_scores(data, opt, minimum, base, "full")
    missing = ref.level == 0
    scores["context"][missing] = scores["base"][missing]
    elapsed["context"] = perf_counter() - t
    if opt.extended:
        for j, variant in enumerate(("no_od", "no_slot", "no_same")):
            step(51 + 7 * j, "消融实验 · " + METHODS[variant])
            t = perf_counter()
            s, ablation = _context_scores(data, opt, minimum, base, variant)
            absent = ablation.level == 0
            s[absent] = scores["base"][absent]
            scores[variant] = s
            elapsed[variant] = perf_counter() - t
        if test.delta.notna().all():
            step(72, "复算时间戳口径下的排序")
            t = perf_counter()
            alt = Dataset(
                *(_with_elapsed(x) for x in (data.history, train, val, test)),
                data.quality,
                data.rejected,
            )
            alt_base = np.vstack([base_features(x) for x in (alt.train, alt.validation, alt.test)])
            s, r = _context_scores(alt, opt, minimum, alt_base, "full")
            absent = r.level == 0
            if absent.any():
                a, b = _forest(alt_base[: len(train)], alt_base[len(train) : i], alt_base[i:], opt)
                s[absent] = _scale_with_tails(a, b)[absent]
            scores["elapsed"] = s
            elapsed["elapsed"] = perf_counter() - t
            del alt, alt_base
    step(78, "聚类并检验多次初始化的一致性")
    t = perf_counter()
    y, names, grid_k = fit_patterns(
        train, val, test, opt.seed, [opt.clusters] if opt.clusters else range(3, 9)
    )
    elapsed["clustering"] = perf_counter() - t
    scores["random"] = np.random.default_rng(opt.seed + 11).random(len(test))
    days = test.date.astype(str).to_numpy()
    ranks = {key: daily_rank(s, days) for key, s in scores.items()}
    ranks["balanced"] = proportional_rank(ranks["context"], days, test.same.to_numpy())
    scores["balanced"] = scores["context"]
    test["cluster"] = y
    test["reason"] = _labels(test, ref)
    for key, a in vars(ref).items():
        test[key] = a
    step(85, "核对每日名单与时长差，汇总行为模式")
    report = dict(
        options=asdict(opt),
        quality=data.quality,
        minimum=minimum,
        minimum_grid=grid,
        cluster_grid=grid_k,
        audit=_audit(test, ranks, opt, ref),
        overview=_summaries(test, ranks, opt, ref, y, names),
        times=elapsed,
    )
    if data.quality["scheme"] == "months":
        report["spatial"] = spatial_report(test, ranks, opt.daily)
    report["analysis_seconds"] = perf_counter() - start
    return Experiment(test, report, data.rejected, scores, ranks)

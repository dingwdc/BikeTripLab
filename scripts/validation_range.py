"""Post-hoc range check on May–July only. Never update the reported model choices."""

from __future__ import annotations

import argparse
import csv
import math
import sys
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from sklearn.cluster import MiniBatchKMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from biketriplab.clean import Input, load_one  # noqa: E402
from biketriplab.context import LEVELS  # noqa: E402
from biketriplab.export import dump_json, metadata, save_csv  # noqa: E402
from biketriplab.patterns import pattern_features  # noqa: E402
from biketriplab.sources import MANIFEST, verify  # noqa: E402

MONTHS = ("2025-05", "2025-06", "2025-07")
MINIMUMS = (10, 20, 30, 40, 50, 80, 100, 200, 400)
KS = range(3, 13)
SEED = 2027
CUTOFF = "2025-08-01"


def load_months(data):
    """Clip on local return time before feature generation, including late July starts."""
    frames = []
    with TemporaryDirectory() as temp:
        for month in MONTHS:
            src = data / f"{month}.csv"
            verify(src, MANIFEST["files"][month])
            # The pinned files use sortable local ISO dates. Only inspect the return
            # field for the cutoff. Never pass an out-of-window row to the loader.
            kept = Path(temp) / src.name
            with (
                src.open(encoding="utf-8-sig", newline="") as inp,
                kept.open("w", encoding="utf-8", newline="") as out,
            ):
                reader, writer = csv.reader(inp, strict=True), csv.writer(out)
                header = next(reader)
                end = header.index("Return")
                writer.writerow(header)
                writer.writerows(r for r in reader if r[end][:10] < CUTOFF)
            frame, _, _ = load_one(Input(kept))
            if not ((frame.start.dt.year == 2025) & (frame.start.dt.month == int(month[-2:]))).all():
                raise ValueError(f"Unexpected departure month in {src.name}")
            frames.append(
                frame[["start", "end", "a", "b", "hour", "weekday", "same", "meters", "seconds"]]
            )
    data = pd.concat(frames, ignore_index=True).sort_values("end", kind="stable", ignore_index=True)
    zone = data.end.dt.tz
    edges = data.end.searchsorted(pd.DatetimeIndex([*MONTHS, CUTOFF], tz=zone))
    if edges[0] != 0 or edges[-1] != len(data) or np.any(np.diff(edges) <= 0):
        raise ValueError("Expected three nonempty return months before August.")
    return [
        data.iloc[lo:hi].reset_index(drop=True) for lo, hi in zip(edges[:-1], edges[1:], strict=True)
    ]


def thresholds(history, validation):
    """Independent lookup by grouped counts and medians, without ranking any test trips."""
    cuts = np.unique(np.quantile(history.meters, np.arange(1, 12) / 12))

    def keys(frame):
        return pd.DataFrame(
            {
                "a": frame.a.astype(str),
                "b": frame.b.astype(str),
                "slot": frame.hour // 4,
                "weekend": frame.weekday >= 5,
                "band": np.searchsorted(cuts, frame.meters, side="right"),
                "same": frame.same,
                "seconds": frame.seconds,
            }
        )

    h, v = keys(history), keys(validation)
    groups = (["a", "b", "slot", "weekend"], ["a", "b"], ["band", "same", "slot"], ["band", "same"])
    counts, medians = [], []
    for fields in groups:
        stats = h.groupby(fields, sort=False).seconds.agg(["size", "median"])
        lookup = stats.reindex(pd.MultiIndex.from_frame(v[fields]))
        counts.append(lookup["size"].fillna(0).to_numpy(dtype=int))
        medians.append(lookup["median"].to_numpy())
    target = np.log(v.seconds.to_numpy())
    rows = []
    for minimum in MINIMUMS:
        level = np.zeros(len(v), dtype=int)
        prediction = np.full(len(v), h.seconds.median(), dtype=float)
        for i, (size, mid) in enumerate(zip(counts, medians, strict=True), 1):
            eligible = (level == 0) & (size >= minimum)
            level[eligible] = i
            prediction[eligible] = mid[eligible]
        hist = np.bincount(level, minlength=5)
        n = len(v)
        row = dict(
            minimum=minimum,
            mae_log=float(np.abs(target - np.log(prediction)).mean()),
            coverage=float((level > 0).mean()),
            od_share=float((hist[1] + hist[2]) / n),
        )
        for i, count in enumerate(hist):
            row[f"level_{i}_n"] = int(count)
            row[f"level_{i}_share"] = float(count / n)
        rows.append(row)
    return rows


def clusters(train, validation):
    """Repeat the original validation-only scoring rule and fixed initialization seeds."""
    scaler = StandardScaler()
    x = scaler.fit_transform(pattern_features(train))
    v = scaler.transform(pattern_features(validation))
    sample = np.random.default_rng(SEED).choice(len(v), size=1800, replace=False)
    rows = []
    for k in KS:
        labels = []
        for seed in range(SEED, SEED + 3):
            model = MiniBatchKMeans(
                n_clusters=k, n_init=3, batch_size=2048, max_iter=75, random_state=seed
            )
            labels.append(model.fit(x).predict(v))
        sil = float(silhouette_score(v[sample], labels[0][sample]))
        ari = float(np.mean([adjusted_rand_score(a, b) for a, b in combinations(labels, 2)]))
        smallest = float(np.bincount(labels[0], minlength=k).min() / len(v))
        penalty = 0.25 if smallest < 0.01 else 0.0
        rows.append(
            dict(
                k=k,
                silhouette=sil,
                ari=ari,
                smallest=smallest,
                merit=sil + 0.15 * ari - penalty,
                penalty=penalty,
            )
        )
    return rows


def compare_original(name, rows, key, expected):
    # Only the two validation grids are read, never a test report or test export.
    with (ROOT / "results" / "full" / f"{name}.csv").open(encoding="utf-8-sig", newline="") as fp:
        old = list(csv.DictReader(fp))
    if [int(r[key]) for r in old] != list(expected):
        raise ValueError(f"Unexpected original grid in {name}")
    by_key = {r[key]: r for r in rows}
    errors = []
    for r in old:
        for field, value in r.items():
            current = by_key[int(r[key])][field]
            errors.append(abs(current - float(value)))
            if not math.isclose(current, float(value), rel_tol=1e-10, abs_tol=1e-12):
                raise ValueError(f"Validation score differs for {key}={r[key]}, {field}")
    return dict(rows=len(old), fields=list(old[0]), max_abs_error=max(errors))


def main(data, out):
    history, train, validation = load_months(data)
    splits = {
        name: dict(count=len(part), start=part.end.min().isoformat(), end=part.end.max().isoformat())
        for name, part in zip(
            ("history", "train", "validation"), (history, train, validation), strict=True
        )
    }
    print(splits, flush=True)
    grid = thresholds(history, validation)
    threshold_check = compare_original("thresholds", grid, "minimum", (10, 20, 30))
    print(
        "minimum / mae_log / OD share",
        [(r["minimum"], r["mae_log"], r["od_share"]) for r in grid],
        flush=True,
    )
    cluster_grid = clusters(train, validation)
    cluster_check = compare_original("clusters", cluster_grid, "k", range(3, 9))
    print("K / merit", [(r["k"], r["merit"]) for r in cluster_grid], flush=True)
    best_m = min(grid, key=lambda r: (r["mae_log"], -r["coverage"], -r["minimum"]))
    best_k = max(cluster_grid, key=lambda r: (r["merit"], -r["k"]))
    summary = dict(
        purpose="Post-hoc validation range exploration only. No test data or model changes.",
        inputs={m: MANIFEST["files"][m] for m in MONTHS},
        return_before=CUTOFF,
        timezone="Europe/Helsinki",
        splits=splits,
        seed=SEED,
        slot_hours=4,
        history_distance_quantiles=12,
        levels=LEVELS,
        cluster_seeds=[SEED, SEED + 1, SEED + 2],
        silhouette_sample=1800,
        original_fixed=dict(minimum=30, k=8),
        original_validation_check=dict(thresholds=threshold_check, clusters=cluster_check),
        expanded_grid_best=dict(minimum=best_m["minimum"], k=best_k["k"]),
        software=metadata(),
    )
    out.mkdir(exist_ok=True, parents=True)
    save_csv(out / "thresholds.csv", grid)
    save_csv(out / "clusters.csv", cluster_grid)
    (out / "summary.json").write_text(dump_json(summary), encoding="utf-8")
    print(summary["original_validation_check"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("runtime/data"))
    parser.add_argument("--out", type=Path, default=Path("output/validation"))
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        main(args.data, args.out)

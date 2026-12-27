"""Post-hoc stress tests of the ranking policy. Use only the pinned public trips."""

from __future__ import annotations

import argparse
import gc
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from biketriplab.analysis import (  # noqa: E402
    Options,
    _forest,
    _scale_with_tails,
    base_features,
    daily_rank,
    iqr_scores,
    proportional_rank,
)
from biketriplab.clean import Input, load_dataset  # noqa: E402
from biketriplab.context import choose_minimum, references  # noqa: E402
from biketriplab.export import dump_json, metadata, save_csv  # noqa: E402
from biketriplab.sources import public_files  # noqa: E402

SEEDS = (2027, 2028, 2029, 2030, 2031)
BUDGETS = (10, 25, 50, 100, 200)


def describe(y, rank, quota):
    pick = rank <= quota
    chosen = y.iloc[np.flatnonzero(pick)]
    return dict(
        n=len(chosen),
        same=int(chosen.same.sum()),
        routes=len(chosen[["a", "b"]].drop_duplicates()),
        duration_discrepancies=int((chosen.delta.abs() > 60).sum()),
        median_seconds=float(chosen.seconds.median()),
        median_meters=float(chosen.meters.median()),
    )


def ranking(seed, xtrain, xval, xtest, dates, same):
    val, test = _forest(xtrain, xval, xtest, Options(seed=seed))
    context = daily_rank(_scale_with_tails(val, test), dates)
    balanced = proportional_rank(context, dates, same)
    return {"context": context, "balanced": balanced}


def main(folder, out):
    files = public_files(folder, holdout=True)
    august = load_dataset([Input(p) for p in files[:4]], calendar=True)
    aug = august.test
    frozen = [august.quality["splits"][p] for p in ("history", "train", "validation")]
    del august
    gc.collect()
    ds = load_dataset([Input(p) for p in files], calendar=True)
    assert frozen == [ds.quality["splits"][p] for p in ("history", "train", "validation")]
    assert len(aug) == ds.quality["skipped"]
    test = pd.concat([aug, ds.test], ignore_index=True)
    minimum, _ = choose_minimum(ds.history, ds.validation)
    features = []
    for frame in (ds.train, ds.validation, test):
        ref = references(ds.history, frame, minimum=minimum)
        if (ref.level == 0).any() and frame is test:
            raise ValueError("The frozen public test set is expected to have full backoff coverage.")
        features.append(np.column_stack([base_features(frame), ref.features()]))
    dates = test.date.astype(str).to_numpy()
    same = test.same.to_numpy()
    sets = {seed: ranking(seed, *features, dates, same) for seed in SEEDS}
    iqr = daily_rank(iqr_scores(ds.train, test), dates)
    rows = []
    stability = []
    per_seed = []
    for month, frame, idx in (
        ("2025-08", aug, slice(None, len(aug))),
        ("2025-09", ds.test, slice(len(aug), None)),
    ):
        for k in BUDGETS:
            for method, rank in {**sets[2027], "iqr": iqr}.items():
                rows.append(dict(month=month, daily=k, method=method, **describe(frame, rank[idx], k)))
        for method in ("context", "balanced"):
            masks = {}
            for seed, res in sets.items():
                r = res[method][idx]
                masks[seed] = r <= 50
                per_seed.append(dict(month=month, seed=seed, method=method, **describe(frame, r, 50)))
            for a, b in combinations(SEEDS, 2):
                union = int((masks[a] | masks[b]).sum())
                both = int((masks[a] & masks[b]).sum())
                stability.append(
                    dict(
                        month=month,
                        method=method,
                        seed_a=a,
                        seed_b=b,
                        shared=both,
                        union=union,
                        jaccard=both / union,
                    )
                )
        print(month, [r for r in rows if r["daily"] == 50 and r["month"] == month], flush=True)
    out.mkdir(parents=True, exist_ok=True)
    save_csv(out / "budgets.csv", rows)
    save_csv(out / "seeds.csv", per_seed)
    save_csv(out / "pairs.csv", stability)
    summary = (
        pd.DataFrame(stability)
        .groupby(["month", "method"])
        .jaccard.agg(["min", "mean", "max"])
        .reset_index()
        .to_dict("records")
    )
    info = dict(
        seeds=SEEDS,
        budgets=BUDGETS,
        minimum=minimum,
        software=metadata(),
        explanation="Post-hoc sensitivity analysis, not a new holdout. Frozen time splits and historical "
        "references. Five forest seeds, all 10 unordered seed pairs per month and method, daily top 50. "
        "Budgets vary only for the original seed. Discrepancies are NOT confirmed fraud.",
        jaccard=summary,
    )
    (out / "summary.json").write_text(dump_json(info), encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("runtime/data"))
    parser.add_argument("--out", type=Path, default=Path("output/sensitivity"))
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        main(args.data, args.out)

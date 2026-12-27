"""Post-hoc controls. Compare rankers under an identical daily allocation.

Run after exporting default full and september experiments with all test rows.
The code only consumes the pinned official results, never a user's uploads.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from biketriplab.analysis import Options, proportional_rank  # noqa: E402
from biketriplab.export import dump_json, metadata, save_csv  # noqa: E402
from biketriplab.sources import MANIFEST  # noqa: E402
from biketriplab.spatial import positions, station_table  # noqa: E402

RANKERS = ("iqr", "base", "context", "no_od", "no_slot", "no_same", "random")
SEED = 2027
REPLICATES = 10000


def paired_interval(a, b, indices):
    """Paired resampling of calendar days. Differences are counts per 50 reviews."""
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    avg = d[indices].mean(axis=1)
    lo, hi = np.quantile(avg, [0.025, 0.975])
    return dict(
        mean=float(d.mean()),
        lower=float(lo),
        upper=float(hi),
        wins=int((d > 0).sum()),
        ties=int((d == 0).sum()),
        losses=int((d < 0).sum()),
    )


def load_official(folder, month):
    from dataclasses import asdict

    doc = json.loads((folder / "report.json").read_text(encoding="utf8"))
    specs = dict(MANIFEST["files"])
    if month == "2025-09":
        specs.update(MANIFEST["holdout"])
    if (
        doc["options"] != asdict(Options())
        or doc["quality"]["scheme"] != "months"
        or [f["sha256"] for f in doc["quality"]["files"]] != [s["sha256"] for s in specs.values()]
    ):
        raise ValueError("Expected the pinned month files and unmodified default settings.")
    cols = [
        "a",
        "b",
        "origin",
        "destination",
        "date",
        "meters",
        "seconds",
        "delta",
        "same",
        "cluster",
        "hour",
        "weekday",
        "start",
        "rank_balanced",
        *["rank_" + k for k in RANKERS],
    ]
    df = pd.read_csv(
        folder / "test-scores.csv.gz", dtype={"a": str, "b": str}, usecols=cols, keep_default_na=False
    )
    if (
        len(df) != doc["quality"]["splits"]["test"]["count"]
        or not df.date.str.startswith(month).all()
        or not df.same.equals(df.a == df.b)
    ):
        raise ValueError("The test rows do not match the experiment.")
    return df, doc


def analyse(folder, month):
    df, doc = load_official(folder, month)
    dates = df.date.to_numpy()
    same = df.same.to_numpy()
    day, code = np.unique(dates, return_inverse=True)
    counts = np.bincount(code)
    n_same = np.bincount(code[same], minlength=len(day))
    expected = (2 * 50 * n_same + counts) // (2 * counts)
    if counts.min() < 50:
        raise ValueError("The matched comparison needs at least 50 trips on every day.")
    _, _, straight = positions(df, station_table())
    eligible = ~same & np.isfinite(straight)
    meters = df.meters.to_numpy()
    gap = eligible & (meters < 0.8 * straight) & (straight - meters > 200)
    clock = df.delta.abs().to_numpy() > 60
    rng = np.random.default_rng(SEED)
    index = rng.integers(0, len(day), size=(REPLICATES, len(day)))
    totals = []
    daily = []
    paired = []
    matrix = {}
    control = df.rank_balanced.to_numpy() <= 50
    for name in RANKERS:
        rank = proportional_rank(df["rank_" + name].to_numpy(), dates, same)
        if name == "context" and not np.array_equal(rank, df.rank_balanced):
            raise ValueError("Recomputed main ranking differs from the saved one.")
        pick = rank <= 50
        masks = dict(
            picks=pick,
            same=pick & same,
            clock=pick & clock,
            eligible=pick & eligible,
            gap=pick & gap,
            both=pick & gap & clock,
        )
        by_day = {k: np.bincount(code[v], minlength=len(day)) for k, v in masks.items()}
        if not ((by_day["picks"] == 50).all() and np.array_equal(by_day["same"], expected)):
            raise ValueError("The daily allocation changed across rankers.")
        matrix[name] = by_day
        for i, date in enumerate(day):
            daily.append(
                dict(month=month, day=date, ranker=name, **{k: int(v[i]) for k, v in by_day.items()})
            )
        totals.append(
            dict(
                month=month,
                ranker=name,
                **{k: int(v.sum()) for k, v in masks.items()},
                routes=len(df.loc[pick, ["a", "b"]].drop_duplicates()),
                shared_with_context=int((pick & control).sum()),
                jaccard_with_context=float((pick & control).sum() / (pick | control).sum()),
                median_seconds=float(df.loc[pick, "seconds"].median()),
                median_meters=float(df.loc[pick, "meters"].median()),
            )
        )
    for name in RANKERS:
        if name == "context":
            continue
        for metric in ["clock", "gap"]:
            paired.append(
                dict(
                    month=month,
                    reference="context",
                    comparator=name,
                    metric=metric,
                    **paired_interval(matrix["context"][metric], matrix[name][metric], index),
                )
            )
    main = next(x for x in totals if x["ranker"] == "context")
    orig = next(x for x in doc["spatial"]["counts"] if x["method"] == "balanced")
    if main["gap"] != orig["gap_200"] or main["eligible"] != orig["eligible"]:
        raise ValueError("The spatial audit differs from the published report.")
    # Make weekend denominators explicit on the available departure dates.
    parts = []
    for weekend in [False, True]:
        mask = (df.weekday >= 5).to_numpy() == weekend
        hist = np.bincount(df.hour[mask], minlength=24)
        for h, n in enumerate(hist):
            parts.append(
                dict(
                    month=month,
                    weekend=weekend,
                    hour=h,
                    trips=int(n),
                    group_n=int(hist.sum()),
                    share=float(n / hist.sum()),
                )
            )
    return totals, daily, paired, parts


def main(root, out):
    outputs = [analyse(root / m, k) for m, k in (("full", "2025-08"), ("september", "2025-09"))]
    out.mkdir(exist_ok=True, parents=True)
    for i, filename in enumerate(["totals", "daily", "paired", "departure_hours"]):
        save_csv(out / (filename + ".csv"), [r for data in outputs for r in data[i]])
    meta = dict(
        seed=SEED,
        replicates=REPLICATES,
        software=metadata(),
        description="Post-hoc paired controls, not an additional holdout. All methods receive the same daily same/different-station allocation of 50 slots. A gap counts only eligible observations with distance under 80 percent of the geodesic and shortfall >200 m. The other flag is an absolute clock discrepancy >60 s. Neither is a ground truth label.",
        uncertainty="Percentile 95% intervals from resampling whole paired return dates with replacement, conditional on the observed season and fixed models. Unit: difference in daily number of flags per 50 reviews, context minus comparator. Serial dependence and exploratory multiple comparisons limit inference.",
        hours="Group shares of departure hour among trips RETURNED within each test month, by departure weekend status. Monday to Friday includes holidays.",
    )
    (out / "metadata.json").write_text(dump_json(meta), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("output"))
    parser.add_argument("--out", type=Path, default=Path("output/matched"))
    args = parser.parse_args()
    main(args.output, args.out)

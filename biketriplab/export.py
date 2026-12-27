"""Lossless analysis exports, spreadsheet-safe text, and a blinded review protocol."""

from __future__ import annotations

import csv
import gzip
import io
import itertools
import json
import platform
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn

from . import __version__
from .analysis import METHODS, Experiment
from .context import LEVELS

CHOICES = {"review": "值得复核", "explain": "可合理解释", "unclear": "证据不足"}
BLIND_FIELDS = [
    "case",
    "start",
    "end",
    "a",
    "b",
    "origin",
    "destination",
    "meters",
    "seconds",
    "speed",
    "delta",
    "level",
    "n",
    "lower",
    "median",
    "upper",
    "judgement",
    "note",
]


def safe_cell(value):
    if isinstance(value, str):
        if value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) or value.startswith(
            ("\t", "\r", "\n")
        ):
            return "'" + value
    return value


def write_csv(fp, rows, columns=None):
    rows = iter(rows)
    first = next(rows, None)
    if first is None and not columns:
        return
    cols = columns or list(first)
    writer = csv.writer(fp, lineterminator="\r\n")
    writer.writerow(cols)
    for row in itertools.chain([first], rows) if first is not None else ():
        writer.writerow([safe_cell(row.get(key)) for key in cols])


def csv_text(rows, columns=None):
    fp = io.StringIO(newline="")
    write_csv(fp, rows, columns)
    return "\ufeff" + fp.getvalue()


def save_csv(path, rows, columns=None):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as fp:
        write_csv(fp, rows, columns)


def dump_json(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def metadata():
    return {
        "software": __version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scikit_learn": sklearn.__version__,
    }


def trip_frame(ex: Experiment):
    t = ex.test.copy(deep=False)
    t["id"] = np.arange(len(t)) + 1
    for key in ("start", "end"):
        t[key] = t[key].dt.strftime("%Y-%m-%d %H:%M:%S%z")
    for method, score in ex.scores.items():
        t[f"score_{method}"] = score
        t[f"rank_{method}"] = ex.ranks[method]
    return t


def blind_pool(ex: Experiment):
    """The shuffled key is kept apart from the sheet. No scores or ranks are shown."""
    day = ex.test.date.astype(str).to_numpy()
    unique = sorted(set(day))
    target = [d for d in ("2025-08-13", "2025-08-17") if d in unique]
    if len(target) < 2:  # take the most recent weekday/weekend when using other data
        target = []
        for weekend in (False, True):
            days = [d for d in unique if (pd.Timestamp(d).weekday() >= 5) == weekend]
            if days:
                target.append(days[-1])
    eligible = np.isin(day, target)
    masks = {
        m: (rank <= ex.report["options"]["daily"]) & eligible
        for m, rank in ex.ranks.items()
        if m != "elapsed"
    }
    picked = np.flatnonzero(np.logical_or.reduce(list(masks.values())))
    np.random.default_rng(ex.report["options"]["seed"] + 166).shuffle(picked)
    result = []
    for i, index in enumerate(picked):
        memberships = [m for m, mask in masks.items() if mask[index]]
        result.append(
            {"case": f"R{i + 1:04d}", "id": int(index + 1), "day": day[index], "methods": memberships}
        )
    return result


def blind_rows(ex: Experiment, pool):
    for rec in pool:
        r = ex.test.iloc[rec["id"] - 1]
        row = {col: r[col] for col in BLIND_FIELDS if col in r.index}
        row.update(
            case=rec["case"],
            start=r.start.isoformat(),
            end=r.end.isoformat(),
            level=LEVELS[int(r.level)],
            judgement="",
            note="",
        )
        yield {k: None if pd.isna(v) else v for k, v in row.items()}


def tally(pool, answers):
    groups = {}
    known = {item["case"] for item in pool}
    if not set(answers).issubset(known):
        raise ValueError("存在不属于此批次的复核编号。")
    answered = 0
    for item in pool:
        label = answers.get(item["case"], "")
        if label and label not in CHOICES:
            raise ValueError("复核意见不在可选值内。")
        if label:
            answered += 1
        for m in item["methods"]:
            stat = groups.setdefault(
                m, dict(method=m, name=METHODS[m], total=0, answered=0, review=0, explain=0, unclear=0)
            )
            stat["total"] += 1
            if label:
                stat["answered"] += 1
                stat[label] += 1
    done = bool(pool) and answered == len(pool)
    for stat in groups.values():
        stat["support"] = stat["review"] / stat["total"] if done else None
        stat["unclear_rate"] = stat["unclear"] / stat["total"] if done else None
    return {
        "total": len(pool),
        "answered": answered,
        "complete": done,
        "days": sorted({row["day"] for row in pool}),
        "metrics": list(groups.values()) if done else [],
    }


def import_blind(key: Path, ratings: Path):
    pool = json.loads(key.read_text(encoding="utf-8"))
    answers = {}
    reverse = {v: k for k, v in CHOICES.items()}
    with ratings.open(encoding="utf-8-sig", newline="") as fp:
        for row in csv.DictReader(fp):
            case = row["case"]
            if case in answers:
                raise ValueError(f"重复复核编号 {case}")
            response = (row.get("judgement") or "").strip()
            if response and not (row.get("note") or "").strip():
                raise ValueError(f"请写明 {case} 的判断理由。")
            answers[case] = reverse.get(response, response)
    return tally(pool, answers)


def coverage_table(ex):
    table = []
    test = ex.test
    same = test.same.to_numpy()
    k = ex.report["options"]["daily"]
    for name, ranks in ex.ranks.items():
        pick = ranks <= k
        group = test.iloc[np.flatnonzero(pick)]
        counts = group.groupby("date", observed=True).same.agg(["sum", "size"])
        expected = test.groupby("date", observed=True).same.mean() * counts["size"]
        diff = (counts["sum"] - expected).abs()
        table.append(
            dict(
                method=name,
                name=METHODS[name],
                picked=int(pick.sum()),
                same=int((same & pick).sum()),
                routes=int(group[["a", "b"]].drop_duplicates().shape[0]),
                origins=int(group.a.nunique()),
                clusters=int(group.cluster.nunique()),
                max_diff=float(diff.max()),
                mean_diff=float(diff.mean()),
            )
        )
    return table


def enrich(ex):
    pool = blind_pool(ex)
    ex.report["coverage"] = coverage_table(ex)
    ex.report["review"] = tally(pool, {})
    ex.report["runtime"] = metadata()
    return pool


def export_run(ex: Experiment, output: Path, all_scores: bool = True):
    output.mkdir(parents=True, exist_ok=True)
    pool = enrich(ex)
    report = ex.report
    (output / "report.json").write_text(dump_json(report), encoding="utf-8")
    save_csv(
        output / "methods.csv",
        (
            {k: v for k, v in item.items() if k not in ("day_hits", "threshold_counts")}
            for item in report["audit"]["metrics"]
        ),
    )
    save_csv(output / "coverage.csv", report["coverage"])
    if "spatial" in report:
        save_csv(output / "spatial.csv", report["spatial"]["counts"])
    save_csv(output / "overlap.csv", report["audit"]["overlap"])
    save_csv(
        output / "patterns.csv",
        ({k: v for k, v in p.items() if k != "hours"} for p in report["overview"]["patterns"]),
    )
    save_csv(output / "clusters.csv", report["cluster_grid"]["grid"])
    save_csv(output / "thresholds.csv", report["minimum_grid"])
    save_csv(
        output / "sources.csv",
        (
            {k: v for k, v in f.items() if k not in ["mapping", "reasons"]} | f["reasons"]
            for f in report["quality"]["files"]
        ),
    )
    save_csv(
        output / "quality-issues.csv", ex.rejected.to_dict("records"), ["source", "line", "reasons"]
    )
    save_csv(output / "review.csv", blind_rows(ex, pool), BLIND_FIELDS)
    private = output / "private"
    private.mkdir(exist_ok=True)
    (private / "key.json").write_text(dump_json(pool), encoding="utf-8")
    picked = ex.ranks["balanced"] <= report["options"]["daily"]
    view = trip_frame(ex)
    save_csv(
        output / "candidates.csv",
        view.loc[picked].sort_values(["date", "rank_balanced"]).to_dict("records"),
    )
    if all_scores:
        # CSV textual values are neutralized for spreadsheet applications.
        for col in ("a", "b", "origin", "destination", "source"):
            view[col] = view[col].astype(str).map(safe_cell)
        with gzip.open(output / "test-scores.csv.gz", "wt", encoding="utf-8", newline="") as fp:
            view.to_csv(fp, index=False, lineterminator="\n", float_format="%.12g", chunksize=10000)

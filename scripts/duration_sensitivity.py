"""Check how a ceiling on recorded duration changes a fixed model's daily lists.

Usage: python scripts/duration_sensitivity.py [output_directory_or_02_zip] [--check]
Code (c) 2026 BikeTripLab contributors, shared under the main project's MIT license.
Journey data (c) City Bike Finland via HSL, retrieved on 2026-12-27, CC BY 4.0.
Source https://dev.hsl.fi/citybikes/od-trips-2025/
License https://creativecommons.org/licenses/by/4.0/
This supplementary analysis filters and reranks previously scored monthly trips.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import sys
from collections import Counter
from contextlib import contextmanager
from datetime import date
from itertools import groupby
from math import isfinite
from pathlib import Path
from typing import NamedTuple
from zipfile import ZipFile

BUDGET = 50
LIMITS = (None, 86400, 14400)
RUNS = {"full": (8, 31, 455786), "september": (9, 30, 319740)}
REFERENCE = Path(__file__).resolve().parents[1] / "results" / "duration_sensitivity.csv"


class Trip(NamedTuple):
    rank: int
    quota_rank: int
    seconds: float
    origin: str
    destination: str
    cluster: int

    @property
    def same(self):
        return self.origin == self.destination


@contextmanager
def records(path, run):
    name = f"{run}/test-scores.csv.gz"
    if path.is_dir():
        with gzip.open(path / name, "rt", encoding="utf-8-sig", newline="") as f:
            yield csv.DictReader(f)
    else:
        with (
            ZipFile(path) as archive,
            archive.open("output/" + name) as raw,
            gzip.open(raw, "rt", encoding="utf-8-sig", newline="") as f,
        ):
            yield csv.DictReader(f)


def rerank(rows):
    """Select the two groups from trips already sorted by their original daily rank."""
    same = [r for r in rows if r.same]
    other = [r for r in rows if not r.same]
    n = len(rows)
    if n < BUDGET:
        raise ValueError("Fewer than 50 eligible trips in one day")
    # Exact round-half-up, including dates with no members of one group.
    q = (2 * BUDGET * len(same) + n) // (2 * n)
    return same[:q] + other[: BUDGET - q]


def analyze(path, run):
    month, days, population = RUNS[run]
    counts = {limit: Counter() for limit in LIMITS}
    pairs = {limit: (set(), set()) for limit in LIMITS}
    dates = []
    with records(path, run) as stream:
        for day, group in groupby(stream, key=lambda r: r["date"]):
            dates.append(day)
            trips = sorted(
                Trip(
                    int(r["rank_context"]),
                    int(r["rank_balanced"]),
                    float(r["seconds"]),
                    r["a"],
                    r["b"],
                    int(r["cluster"]),
                )
                for r in group
            )
            if any(
                not isfinite(t.seconds)
                or t.seconds <= 0
                or not t.origin
                or not t.destination
                or t.cluster not in range(8)
                for t in trips
            ):
                raise ValueError(f"Invalid trip on {day}")
            ranks = list(range(1, len(trips) + 1))
            if [t.rank for t in trips] != ranks or sorted(t.quota_rank for t in trips) != ranks:
                raise ValueError(f"Invalid ranks on {day}")
            original = {t for t in trips if t.quota_rank <= BUDGET}
            old_quota = sum(t.same for t in original)
            for limit in LIMITS:
                keep = [r for r in trips if limit is None or r.seconds <= limit]
                direct = keep[:BUDGET]
                balanced = rerank(keep)
                if limit is None and set(balanced) != original:
                    raise ValueError(f"Cannot reproduce original list on {day}")
                counts[limit].update(
                    retained=len(keep),
                    removed_from_original=sum(
                        limit is not None and r.seconds > limit for r in original
                    ),
                    same_before=sum(r.same for r in direct),
                    same_after=sum(r.same for r in balanced),
                    changed_quota_days=int(sum(r.same for r in balanced) != old_quota),
                    overlap=len(original.intersection(balanced)),
                    quota_cluster_1=sum(r.cluster == 1 for r in balanced),
                    quota_cluster_7=sum(r.cluster == 7 for r in balanced),
                )
                for selected, dest in zip((direct, balanced), pairs[limit], strict=True):
                    dest.update((r.origin, r.destination) for r in selected)
    expected = [date(2025, month, d).isoformat() for d in range(1, days + 1)]
    if dates != expected or counts[None]["retained"] != population:
        raise ValueError(f"Expected the original 2025-{month:02} test set")
    for limit in LIMITS:
        yield {
            "month": month,
            "max_seconds": limit or "all",
            "monthly_slots": BUDGET * days,
            **counts[limit],
            "pairs_before": len(pairs[limit][0]),
            "pairs_after": len(pairs[limit][1]),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input",
        nargs="?",
        type=Path,
        default=Path("output"),
        help="Experiment output directory or original 02 ZIP",
    )
    parser.add_argument("--check", action="store_true", help="Compare with the published six rows")
    args = parser.parse_args()
    if not args.input.exists():
        parser.error("Specify the original 02 ZIP or the experiment output directory.")
    result = [row for run in RUNS for row in analyze(args.input, run)]
    if args.check:
        with REFERENCE.open(encoding="utf-8-sig", newline="") as f:
            reference = list(csv.DictReader(f))
        calculated = [{k: str(v) for k, v in row.items()} for row in result]
        if reference != calculated:
            raise SystemExit("Duration sensitivity results differ from the published table.")
        print(f"Matched {len(result)} monthly duration scenarios.")
        return
    out = csv.DictWriter(sys.stdout, fieldnames=list(result[0]), lineterminator="\n")
    out.writeheader()
    out.writerows(result)


if __name__ == "__main__":
    main()

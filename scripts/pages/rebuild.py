"""Rebuild the standalone BikeTripLab page. CPython 3.10+, no dependencies."""

from __future__ import annotations

import argparse
import calendar
import csv
import json
import re
from collections import Counter
from datetime import datetime
from hashlib import sha256
from io import StringIO
from math import isfinite
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
TOKEN = "__TRIP_DATA_JSON__"
MONTHS = {
    "full": (8, 455786, 19850, 1546, 283, 67, 1353),
    "september": (9, 319740, 13592, 1488, 295, 67, 1267),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_csv(text):
    return list(csv.DictReader(StringIO(text, newline="")))


def integer(value):
    n = float(value)
    require(n.is_integer(), f"Expected integer-valued field, got {value}")
    return int(n)


def build_month(read, name):
    month, size, population_same, before_same, before_pairs, same, pairs = MONTHS[name]
    prefix = f"2025-{month:02d}"
    days = calendar.monthrange(2025, month)[1]
    dates = [f"{prefix}-{d:02d}" for d in range(1, days + 1)]
    expected = days * 50
    rows = read_csv(read(name, "candidates.csv"))
    patterns = read_csv(read(name, "patterns.csv"))
    coverage = {r["method"]: r for r in read_csv(read(name, "coverage.csv"))}
    audit = json.loads(read(name, "report.json"))["audit"]
    totals = audit["daily_total"]
    by_day = [round(t * p) for t, p in zip(totals, audit["daily_same"], strict=True)]
    require(
        audit["days"] == dates
        and len(totals) == days
        and sum(totals) == size
        and sum(by_day) == population_same
        and all(t >= 50 for t in totals),
        f"{prefix}: unexpected test period or population",
    )
    for method, same_count, pair_count in (
        ("context", before_same, before_pairs),
        ("balanced", same, pairs),
    ):
        c = coverage[method]
        require(
            tuple(int(c[k]) for k in ("picked", "same", "routes"))
            == (expected, same_count, pair_count),
            f"{prefix}: coverage mismatch for {method}",
        )
    require(len(rows) == expected, f"{prefix}: wrong candidate count")
    require(len({(r["source"], r["line"]) for r in rows}) == expected, "Duplicate source row")
    require(len({(r["a"], r["b"]) for r in rows}) == pairs, "Directed pair count mismatch")
    require(sum(r["a"] == r["b"] for r in rows) == same, "Same-station count mismatch")
    counts = Counter(int(r["cluster"]) for r in rows)
    require(len(patterns) == 8 and {int(r["id"]) for r in patterns} == set(range(8)), "Cluster IDs")
    require(sum(int(r["n"]) for r in patterns) == size, "Cluster population mismatch")
    labels = {}
    for c in patterns:
        i = int(c["id"])
        require(counts[i] == int(c["picks"]), f"Cluster {i} count mismatch")
        require(re.fullmatch(r"[\u4e00-\u9fff]{2,20}", c["name"]), "Expected Chinese label")
        labels[i] = c["name"]
    rows.sort(key=lambda r: (r["date"], int(r["rank_balanced"])))
    stations = {}
    output = []
    for day, date in enumerate(dates):
        group = rows[day * 50 : (day + 1) * 50]
        n = totals[day]
        s = by_day[day]
        require(len({int(r["rank_context"]) for r in group}) == 50, "Tied context ranks")
        taken, last = 0, {False: 0, True: 0}
        for rank, r in enumerate(group, start=1):
            departure, arrival = (
                datetime.strptime(r[k], "%Y-%m-%d %H:%M:%S%z") for k in ("start", "end")
            )
            require(
                r["date"] == date == r["end"][:10]
                and r["start"].endswith("+0300")
                and r["end"].endswith("+0300")
                and int(r["rank_balanced"]) == rank,
                f"{date}: date, timezone or rank mismatch",
            )
            require(
                r["source"] == r["start"][:7] + ".csv"
                and re.fullmatch(r"2025-0[5-9]\.csv", r["source"])
                and int(r["line"]) >= 2,
                f"{date}: invalid file reference",
            )
            for col, label in (("a", "origin"), ("b", "destination")):
                key, text = r[col], r[label]
                require(re.fullmatch(r"[0-9*]\d{2}", key), "Unexpected station ID")
                require(
                    0 < len(text) <= 100 and text.replace("\u00a0", " ").isprintable(),
                    "Invalid station name",
                )
                require(stations.setdefault(key, text) == text, "Ambiguous station name")
            flag = r["a"] == r["b"]
            taken += int(flag)
            pos = int(r["rank_context"])
            require(
                str(flag) == r["same"]
                and taken == (2 * rank * s + n) // (2 * n)
                and last[flag] < pos <= n
                and float(r["score_balanced"]) == float(r["score_context"]),
                f"{date}: quota, score or within-group order mismatch",
            )
            last[flag] = pos
            distance, seconds, delta = (integer(r[k]) for k in ("meters", "seconds", "delta"))
            require(
                distance > 0
                and seconds > 0
                and (arrival - departure).total_seconds() == seconds + delta,
                "Time or distance mismatch",
            )
            require(re.fullmatch(r"[\u4e00-\u9fff]{2,20}", r["reason"]), "Unexpected reason")
            require(
                int(r["cluster"]) in labels and int(r["n"]) >= 30 and 1 <= int(r["level"]) <= 4,
                "Missing historical reference or cluster",
            )
            values = [float(r[k]) for k in ("median", "p_time", "p_speed", "score_context")]
            require(
                all(isfinite(x) for x in values)
                and values[0] > 0
                and all(0 <= x <= 1 for x in values[1:]),
                "Invalid median or percentile",
            )
            # Only these fields reach the browser. IDs remain strings to preserve leading zeroes.
            output.append(
                {
                    "start": r["start"][:19],
                    "end": r["end"][:19],
                    "source": r["source"],
                    "line": int(r["line"]),
                    "a": r["a"],
                    "b": r["b"],
                    "m": distance,
                    "s": seconds,
                    "delta": delta,
                    "cluster": int(r["cluster"]),
                    "reason": r["reason"],
                    "level": int(r["level"]),
                    "n": int(r["n"]),
                    "median": values[0],
                    "ptime": values[1],
                    "pspeed": values[2],
                    "score": values[3],
                    "before": pos,
                    "rank": rank,
                }
            )
    print(f"{prefix}: {expected:,} candidates, {same} same-station, {pairs:,} directed pairs")
    return {
        "days": totals,
        "same": by_day,
        "before": [before_same, before_pairs],
        "after": [same, pairs],
        "labels": labels,
        "stations": stations,
        "rows": output,
    }


def render(read):
    months = {number[0]: build_month(read, name) for name, number in MONTHS.items()}
    text = json.dumps(months, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    for char in "<>&\u2028\u2029":
        text = text.replace(char, f"\\u{ord(char):04x}")
    template = (HERE / "page.template").read_text("utf-8")
    require(template.count(TOKEN) == 1, "Invalid HTML template")
    return template.replace(TOKEN, text).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description="Build the BikeTripLab static candidate explorer.")
    parser.add_argument(
        "input",
        type=Path,
        help="output directory (containing full and september), or the original 02 ZIP",
    )
    parser.add_argument(
        "--check", action="store_true", help="Compare with existing index.html without writing"
    )
    parser.add_argument("--out", type=Path, default=HERE / "index.html")
    args = parser.parse_args()
    if args.input.is_dir():

        def read(folder, file):
            return (args.input / folder / file).read_text(encoding="utf-8-sig")

        content = render(read)
    else:
        with ZipFile(args.input) as archive:

            def read(folder, file):
                return archive.read(f"output/{folder}/{file}").decode("utf-8-sig")

            content = render(read)
    require(args.out.suffix.lower() == ".html", "Expected .html output")
    if args.check:
        require(content == args.out.read_bytes(), f"Generated HTML differs from {args.out}")
        print("Existing HTML matches regenerated bytes")
    else:
        args.out.write_bytes(content)
        print(f"Saved {args.out}")
    print("SHA-256", sha256(content).hexdigest())


if __name__ == "__main__":
    main()

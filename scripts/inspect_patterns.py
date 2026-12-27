"""Recount full HSL pattern groups and daily top-50 subsets from the two score exports.

Run from the repository root with python scripts/inspect_patterns.py --output output [--json].
Only the standard library is used. Cluster names are annotations learned from training data.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

MONTHS = {"full": "2025-08", "september": "2025-09"}
DAILY = 50
BLOCKS = ("凌晨", "清晨", "上午", "午后", "傍晚", "晚间")
SCORE_FIELDS = "start end date a b same hour weekday seconds cluster rank_balanced".split()
PATTERN_FIELDS = "id name n picks per1000 peak same weekend".split()


def read_rows(path: Path, required: list[str]):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        names = reader.fieldnames or []
        if len(names) != len(set(names)) or not set(required).issubset(names):
            raise ValueError(f"{path} 表头重复或缺少必要字段")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path} 第 {reader.line_num} 行列数错误")
            yield reader.line_num, row


@dataclass
class Counts:
    hours: list[int] = field(default_factory=lambda: [0] * 24)
    weekdays: list[int] = field(default_factory=lambda: [0] * 7)
    same: int = 0
    weekday_blocks: list[int] = field(default_factory=lambda: [0] * 6)
    different_gt_3600: int = 0
    different_gt_14400: int = 0

    def add(self, day: int, hour: int, same: bool, seconds: float):
        self.hours[hour] += 1
        self.weekdays[day] += 1
        self.same += same
        if day < 5:
            self.weekday_blocks[hour // 4] += 1
        self.different_gt_3600 += not same and seconds > 3600
        self.different_gt_14400 += not same and seconds > 14400

    def summary(self):
        n = sum(self.hours)
        weekend = sum(self.weekdays[5:])
        blocks = [sum(self.hours[i : i + 4]) for i in range(0, 24, 4)]
        weekend_blocks = [
            n_all - n_week for n_all, n_week in zip(blocks, self.weekday_blocks, strict=True)
        ]
        # Apply the training summary's cutoffs to observed counts for comparison only.
        period = None
        if n:
            period = "周末" if 5 * weekend >= 3 * n else "周中" if 5 * weekend <= n else "混合"
        return {
            "n": n,
            "same": self.same,
            "different": n - self.same,
            "weekend": weekend,
            "weekday_16_19": self.weekday_blocks[4],
            "weekday_class": period,
            "peak_hour": self.hours.index(max(self.hours)) if n else None,
            "peak_block": BLOCKS[blocks.index(max(blocks))] if n else None,
            "hours": self.hours,
            "weekdays": self.weekdays,
            "blocks": dict(zip(BLOCKS, blocks, strict=True)),
            "weekday_blocks": dict(zip(BLOCKS, self.weekday_blocks, strict=True)),
            "weekend_blocks": dict(zip(BLOCKS, weekend_blocks, strict=True)),
            "different_gt_3600": self.different_gt_3600,
            "different_gt_14400": self.different_gt_14400,
        }


@dataclass
class Group:
    all: Counts = field(default_factory=Counts)
    selected: Counts = field(default_factory=Counts)

    def summary(self):
        total, selected = self.all.summary(), self.selected.summary()
        if not total["n"]:
            raise ValueError("没有对应的测试行程")
        return {"all": total, "selected": selected, "per1000": 1000 * selected["n"] / total["n"]}


def check_pattern(row, group):
    total = group["all"]
    expected = {
        "n": total["n"],
        "picks": group["selected"]["n"],
        "peak": total["peak_hour"],
        "per1000": group["per1000"],
        "same": total["same"] / total["n"],
        "weekend": total["weekend"] / total["n"],
    }
    for key, value in expected.items():
        matches = (
            int(row[key]) == value
            if isinstance(value, int)
            else math.isclose(float(row[key]), value, rel_tol=1e-10, abs_tol=1e-12)
        )
        if not matches:
            raise ValueError(f"{key} 应为 {value}，表中为 {row[key]}")


def inspect_month(folder: Path, month: str):
    patterns = {}
    for line, row in read_rows(folder / "patterns.csv", PATTERN_FIELDS):
        key = int(row["id"])
        if key in patterns or key < 0:
            raise ValueError(f"{folder}/patterns.csv 第 {line} 行簇号重复或无效")
        patterns[key] = row
    groups = {key: Group() for key in patterns}
    monthly = Group()
    ranks = defaultdict(set)
    scores = folder / "test-scores.csv.gz"
    for line, row in read_rows(scores, SCORE_FIELDS):
        try:
            start, end = datetime.fromisoformat(row["start"]), datetime.fromisoformat(row["end"])
            date = row["date"]
            if not date.startswith(month + "-") or end.date().isoformat() != date or end <= start:
                raise ValueError("还车日与测试月或时间戳不符")
            hour, day = start.hour, start.weekday()
            if (hour, day) != (int(row["hour"]), int(row["weekday"])):
                raise ValueError("出发小时或星期与当地时间戳不符")
            same = row["a"] == row["b"]  # Station IDs are strings, including leading zeroes.
            if not row["a"] or not row["b"] or row["same"] != str(same):
                raise ValueError("同站标志与站号不符")
            seconds, cluster, rank = (
                float(row["seconds"]),
                int(row["cluster"]),
                int(row["rank_balanced"]),
            )
            if not math.isfinite(seconds) or seconds <= 0 or cluster not in groups:
                raise ValueError("时长或簇号无效")
            if rank < 1 or rank in ranks[date]:
                raise ValueError("日内配额排名重复或无效")
            ranks[date].add(rank)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{scores} 第 {line} 行 {exc}") from exc
        for group in (monthly, groups[cluster]):
            group.all.add(day, hour, same, seconds)
            if rank <= DAILY:
                group.selected.add(day, hour, same, seconds)

    for date, values in ranks.items():
        if max(values) != len(values):
            raise ValueError(f"{date} 日内配额排名不连续")
    clusters = []
    for key, row in patterns.items():
        try:
            result = groups[key].summary()
            check_pattern(row, result)
        except ValueError as exc:
            raise ValueError(f"{folder}/patterns.csv 簇 {key} 的 {exc}") from exc
        clusters.append({"id": key, "name": row["name"], **result})
    return {**monthly.summary(), "clusters": clusters}


def show_tables(months):
    print("按还车日配额排名前 50 条入选。每千条入选数以该簇所有测试行程为分母。")
    print(
        "星期和小时取当地出发时间。周一至五占至少 80% 记为周中，周末占至少 60% 记为周末，其余记为混合。"
    )
    print("四小时段从 0 时开始划分，并列取最早一段。名称来自训练集，不用于筛选。")
    for month, report in months.items():
        print(f"\n{month}  16–19 时含 16:00 至 19:59，按记录时长统计异站行程。")
        print(
            "|簇号|训练名称|范围|条数|每千条入选|同站|异站|周末|周一至五16–19时|星期分类|最多时段|峰值小时|异站>3600秒|异站>14400秒|"
        )
        print("|" + "---|" * 14)
        for group in [*report["clusters"], {"id": "合计", "name": "全月", **report}]:
            for scope, title in (("all", "全体"), ("selected", "入选")):
                c = group[scope]
                rate = f"{group['per1000']:.4f}" if scope == "all" else "—"
                peak = c["peak_hour"] if c["n"] else "—"
                print(
                    f"|{group['id']}|{group['name']}|{title}|{c['n']}|{rate}|"
                    f"{c['same']}|{c['different']}|"
                    f"{c['weekend']}|{c['weekday_16_19']}|{c['weekday_class'] or '—'}|"
                    f"{c['peak_block'] or '—'}|{peak}|"
                    f"{c['different_gt_3600']}|{c['different_gt_14400']}|"
                )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=Path("output"), help="Directory with full and september"
    )
    parser.add_argument("--json", action="store_true", help="Include hourly and weekday distributions")
    args = parser.parse_args(argv)
    try:
        months = {month: inspect_month(args.output / folder, month) for folder, month in MONTHS.items()}
    except (OSError, EOFError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps({"daily_limit": DAILY, "months": months}, ensure_ascii=False, indent=2))
    else:
        show_tables(months)


if __name__ == "__main__":
    main()

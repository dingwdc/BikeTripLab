"""Read-only, standard-library checks for the three published HSL experiments."""

from __future__ import annotations

import argparse
import calendar
import csv
import gzip
import hashlib
import json
import math
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations, groupby
from pathlib import Path
from statistics import mean, median, quantiles

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "biketriplab" / "resources"
MODES = ("demo", "full", "september")
METHODS = {"iqr", "base", "context", "balanced", "no_od", "no_slot", "no_same", "elapsed", "random"}
RANKERS = METHODS - {"balanced", "elapsed"}
MATCH_COUNTS = ("picks", "same", "clock", "eligible", "gap", "both")
SPLITS = ("history", "train", "validation", "test")
REASONS = {
    "duplicate": "重复记录",
    "bad_time": "时间无法解析",
    "time_order": "还车不晚于借车",
    "bad_station": "站号为空或过长",
    "bad_distance": "里程无效或非正",
    "bad_duration": "时长无效或非正",
}
SAMPLE = RES / "hsl-demo.csv.gz"
STATIONS = RES / "hsl-stations.csv"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def equal(actual, expected, label):
    if isinstance(expected, float) and isinstance(actual, int | float):
        require(math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-11), label)
    else:
        require(actual == expected, label)


def check_fields(row, label, **expected):
    for key, value in expected.items():
        equal(row[key], value, f"{label} / {key}")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp, strict=True)
        fields = reader.fieldnames
        require(fields and len(set(fields)) == len(fields), f"{path.name} 表头")
        return list(reader)


def digest(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def keyed(rows, key="method"):
    mapping = {r[key]: r for r in rows}
    equal(len(mapping), len(rows), f"{key} 重复")
    return mapping


def tables(folder, report):
    """Check all exported aggregate cells, including leading zeroes on identifiers."""
    a, o = report["audit"], report["overview"]
    maps = {
        "methods": a["metrics"],
        "coverage": report["coverage"],
        "spatial": report["spatial"]["counts"],
        "clusters": report["cluster_grid"]["grid"],
        "thresholds": report["minimum_grid"],
        "patterns": o["patterns"],
        "overlap": a["overlap"],
        "sources": [r | r["reasons"] for r in report["quality"]["files"]],
    }
    for name, rows in maps.items():
        expected = [
            {k: "" if v is None else str(v) for k, v in row.items() if not isinstance(v, list | dict)}
            for row in rows
        ]
        equal(read_csv(folder / f"{name}.csv"), expected, f"{folder.name}/{name}.csv 与报告不符")


def check_splits(mode, quality):
    files, splits = quality["files"], quality["splits"]
    names = [f"2025-{i:02d}.csv" for i in range(5, 10 if mode == "september" else 9)]
    equal([r["file"] for r in files], [SAMPLE.name] if mode == "demo" else names, "来源文件顺序")
    manifest = read_json(RES / "sources.json")
    sources = manifest["files"] | manifest["holdout"]
    for f in files:
        expected = digest(SAMPLE) if mode == "demo" else sources[f["file"][:7]]["sha256"]
        check_fields(
            f,
            f["file"],
            raw=f["valid"] + f["invalid"],
            sha256=expected,
            timezone="Europe/Helsinki",
            duration_source="column",
        )
        require(f["invalid"] + f["overlap"] <= sum(f["reasons"].values()), "剔除原因总数")
    for field in ("raw", "valid", "invalid", "overlap"):
        equal(quality[field], sum(x[field] for x in files), f"质量汇总 / {field}")
    equal(quality["reasons"], {k: sum(f["reasons"][k] for f in files) for k in REASONS}, "原因分项")
    month = 9 if mode == "september" else 8
    equal(set(splits), set(SPLITS), "时间分区")
    for key, expected in zip(SPLITS, (5, 6, 7, month), strict=True):
        s = splits[key]
        start, end = (datetime.fromisoformat(s[k]) for k in ("start", "end"))
        require(start <= end and s["count"] > 0, f"{key} 区间")
        for d in (start, end):
            equal(d.strftime("%Y-%m %z"), f"2025-{expected:02d} +0300", f"{key} 时间隔离")
    total = sum(s["count"] for s in splits.values()) + quality["skipped"] + quality["outside"]
    check_fields(quality, "分区汇总", valid=total, scheme="months")
    require(quality["outside"] >= 0 and (quality["skipped"] > 0) == (month == 9), "跳过及跨月数")


def quota(k, same, total):
    return (2 * k * same + total) // (2 * total)


def check_report(mode, report):
    """Invariants calculated only from the public, aggregate report."""
    q, a, o = report["quality"], report["audit"], report["overview"]
    check_splits(mode, q)
    check_fields(
        report["options"],
        "默认实验参数",
        daily=50,
        seed=2027,
        width=4,
        trees=128,
        extended=True,
        minimum=0,
        clusters=0,
    )
    grids = report["minimum_grid"]
    equal([r["minimum"] for r in grids], [10, 20, 30], "参照样本候选")
    best = min(grids, key=lambda r: (r["mae_log"], -r["coverage"], -r["minimum"]))
    equal(report["minimum"], best["minimum"], "最小参照样本选择")
    grid = report["cluster_grid"]
    equal([r["k"] for r in grid["grid"]], list(range(3, 9)), "聚类候选")
    for row in grid["grid"]:
        merit = row["silhouette"] + 0.15 * row["ari"] - (0.25 if row["smallest"] < 0.01 else 0)
        equal(row["merit"], merit, "聚类评分")
    equal(grid["k"], max(grid["grid"], key=lambda r: (r["merit"], -r["k"]))["k"], "簇数选择")
    n, month = q["splits"]["test"]["count"], 9 if mode == "september" else 8
    days = calendar.monthrange(2025, month)[1]
    daily = report["options"]["daily"]
    total = days * daily
    check_fields(
        a,
        "测试月",
        days=[f"2025-{month:02d}-{i:02d}" for i in range(1, days + 1)],
        limit=60,
        clock_total=n,
        clock_rate=a["clock_flags"] / n,
    )
    equal(sum(a["daily_total"]), n, "每日总量")
    equal(len(a["daily_total"]), days, "还车日数")
    same, target, diff = 0, 0, []
    for count, rate in zip(a["daily_total"], a["daily_same"], strict=True):
        require(count >= daily and 0 <= rate <= 1, "日样本量或同站占比越界")
        s = round(rate * count)
        equal(rate, s / count, "每日同站占比")
        same += s
        target += quota(daily, s, count)
        diff.append(abs(quota(daily, s, count) - daily * rate))
    equal(o["same"], same, "同站汇总")
    check_fields(
        keyed(report["coverage"])["balanced"],
        "按日配额",
        same=target,
        max_diff=max(diff),
        mean_diff=mean(diff),
    )
    metrics, coverage = keyed(a["metrics"]), keyed(report["coverage"])
    equal(set(metrics), METHODS, "九种比较方法")
    equal(set(coverage), METHODS, "九种覆盖统计")
    equal(set(a["paired"]), METHODS - {"elapsed", "context"}, "配对比较方法")
    equal(metrics["context"]["shared"], total, "分层名单自交集")
    for m, row in metrics.items():
        check_fields(coverage[m], m, picked=total, same=row["same"], name=row["name"])
        check_fields(row, m, selected=total, jaccard=row["shared"] / (2 * total - row["shared"]))
        require(0 <= row["same"] <= total and 0 < coverage[m]["routes"] <= total, f"{m} 覆盖数")
        if m == "elapsed":
            check_fields(
                row,
                "时间戳重训豁免",
                flagged=None,
                checked=0,
                rate=None,
                lift=None,
                day_hits=[],
                threshold_counts={},
            )
            continue
        t = row["threshold_counts"]
        require(0 <= t["300"] <= t["60"] <= t["30"] <= total, f"{m} 时差阈值计数")
        check_fields(
            row,
            m,
            checked=total,
            flagged=t["60"],
            rate=t["60"] / total,
            lift=(t["60"] / total) / a["clock_rate"],
        )
        hits = row["day_hits"]
        require(
            len(hits) == days and sum(hits) == t["60"] and all(0 <= h <= daily for h in hits),
            f"{m} 每日时差计数",
        )
        if m != "context":
            delta = [x - y for x, y in zip(metrics["context"]["day_hits"], hits, strict=True)]
            check_fields(
                a["paired"][m], m, mean=mean(delta), wins=sum(x > 0 for x in delta), ties=delta.count(0)
            )
    pairs = {frozenset((r["a"], r["b"])) for r in a["overlap"]}
    equal(pairs, {frozenset(p) for p in combinations(METHODS, 2)}, "两两比较完整性")
    equal(len(pairs), len(a["overlap"]), "重复的两两比较")
    for r in a["overlap"]:
        shared = r["shared"]
        require(0 <= shared <= total, "交集大小")
        equal(r["jaccard"], shared / (2 * total - shared), "名单交并比")
        if "context" in (r["a"], r["b"]):
            peer = r["a"] if r["b"] == "context" else r["b"]
            equal(metrics[peer]["shared"], shared, "分层名单交集")
    for field in ("patterns", "original_patterns"):
        patterns = o[field]
        equal(set(keyed(patterns, "id")), set(range(grid["k"])), "簇编号")
        for p in patterns:
            check_fields(
                p,
                field,
                n=sum(p["hours"]),
                peak=p["hours"].index(max(p["hours"])),
                per1000=1000 * p["picks"] / p["n"],
            )
        equal(sum(p["n"] for p in patterns), n, "模式规模")
        equal(sum(p["picks"] for p in patterns), total, "模式候选数")
        equal(
            [sum(col) for col in zip(*(p["hours"] for p in patterns), strict=True)],
            o["hours"],
            "模式小时分布",
        )
    equal([sum(col) for col in zip(*o["heat"], strict=True)], o["hours"], "时段分布")
    equal(sum(map(sum, o["hits"])), total, "时段候选数")
    equal(sum(o["reasons"].values()), total, "原因候选数")
    s = report["spatial"]
    check_fields(s["source"], "站点来源", sha256=digest(STATIONS), size=STATIONS.stat().st_size)
    counts = keyed(s["counts"])
    equal(set(counts), METHODS | {"all"}, "空间核对方法")
    check_fields(counts["all"], "空间总数", matched=s["matched"], eligible=s["eligible"])
    equal(sum(x[4] for x in s["nodes"]), s["matched"] * 2, "站点借还量")
    for m, r in counts.items():
        equal(r["n"], n if m == "all" else total, "空间核对分母")
        require(
            0
            <= r["gap_500"]
            <= r["gap_200"]
            <= r["gap_100"]
            <= r["eligible"]
            <= r["matched"]
            <= r["n"],
            f"{m} 空间差额门槛",
        )
    review = report["review"]
    check_fields(
        review,
        "初始盲评状态",
        answered=0,
        complete=False,
        metrics=[],
        days=["2025-09-28", "2025-09-30"] if month == 9 else ["2025-08-13", "2025-08-17"],
    )
    require(2 * daily <= review["total"] <= 2 * daily * (len(METHODS) - 1), "盲评并集数")


def frozen(aug, sep):
    for key in SPLITS[:-1]:
        equal(aug["quality"]["splits"][key], sep["quality"]["splits"][key], f"{key} 分区冻结")
    equal(aug["quality"]["files"], sep["quality"]["files"][:4], "冻结文件")
    equal(aug["quality"]["splits"]["test"]["count"], sep["quality"]["skipped"], "跳过整个八月")
    for key in ("minimum_grid", "cluster_grid", "options"):
        equal(aug[key], sep[key], f"{key} 冻结")


def check_sample(raw_dir=None, september=True):
    sample = defaultdict(dict)
    with gzip.open(SAMPLE, "rt", encoding="utf-8", newline="") as fp:
        reader = csv.reader(fp, strict=True)
        header = next(reader)
        equal(header[-2:], ["_source", "_line"], "抽样追溯列")
        for row in reader:
            name, line = row[-2], int(row[-1])
            require(len(row) == 10 and line >= 2 and line not in sample[name], "抽样来源记录重复或缺失")
            sample[name][line] = row[:-2]
    source = read_json(RES / "sources.json")
    equal(set(sample), {k + ".csv" for k in source["files"]}, "抽样月份")
    for rows in sample.values():
        equal(len(rows), 12000, "分月抽样数")
    if raw_dir is None:
        return
    files = source["files"] | (source["holdout"] if september else {})
    for i, (month, meta) in enumerate(files.items()):
        path = raw_dir / f"{month}.csv"
        equal(path.stat().st_size, meta["size"], f"{month} 原文件大小")
        equal(digest(path), meta["sha256"], f"{month} 原文件摘要")
        if path.name not in sample:
            continue
        subset = sample[path.name]
        with path.open(encoding="utf-8-sig", newline="") as fp:
            reader = csv.reader(fp, strict=True)
            equal(next(reader), header[:-2], f"{month} 表头")
            for index, record in enumerate(reader, 2):
                if index in subset:
                    equal(record, subset[index], f"{month} 来源记录 {index}")
        expected = random.Random(2027 + i).sample(range(2, index + 1), 12000)
        equal(set(expected), set(subset), f"{month} 固定种子抽样")


def check_sensitivity(folder, reports):
    summary = read_json(folder / "summary.json")
    seeds, budgets = list(range(2027, 2032)), [10, 25, 50, 100, 200]
    check_fields(
        summary, "敏感性设置", seeds=seeds, budgets=budgets, minimum=reports["full"]["minimum"]
    )
    pairs = read_csv(folder / "pairs.csv")
    equal(len(pairs), 40, "种子对数量")
    equal(len(summary["jaccard"]), 4, "稳定性汇总数量")
    seen = set()
    for mode in ("full", "september"):
        r = reports[mode]
        a = r["audit"]
        month = a["days"][0][:7]
        n = len(a["days"]) * 50
        for m in ("context", "balanced"):
            sub = [p for p in pairs if p["month"] == month and p["method"] == m]
            values = []
            for p in sub:
                shared, union = int(p["shared"]), int(p["union"])
                equal(shared + union, 2 * n, "种子对交并计数")
                require(0 <= shared <= n, "种子对交集大小")
                equal(float(p["jaccard"]), shared / union, "种子对交并比")
                values.append(shared / union)
                seen.add((month, m, int(p["seed_a"]), int(p["seed_b"])))
            require(all((month, m, x, y) in seen for x, y in combinations(seeds, 2)), "种子对缺失")
            item = next(t for t in summary["jaccard"] if t["month"] == month and t["method"] == m)
            check_fields(item, "稳定性", min=min(values), mean=mean(values), max=max(values))
        for filename, field, grid, methods in [
            ("seeds", "seed", seeds, {"context", "balanced"}),
            ("budgets", "daily", budgets, {"context", "balanced", "iqr"}),
        ]:
            rows = read_csv(folder / f"{filename}.csv")
            equal(len(rows), 2 * len(methods) * len(grid), f"{filename} 行数")
            here = [p for p in rows if p["month"] == month]
            equal(
                {(p["method"], int(p[field])) for p in here},
                {(m, k) for m in methods for k in grid},
                f"{filename} 实验组合",
            )
            for p in here:
                k = int(p.get("daily", 50))
                m = p["method"]
                equal(int(p["n"]), k * len(a["days"]), f"{filename} 名单规模")
                if m == "balanced":
                    expected = sum(
                        quota(k, round(x * y), x)
                        for x, y in zip(a["daily_total"], a["daily_same"], strict=True)
                    )
                    equal(int(p["same"]), expected, "预算配额")
                if k == 50 and int(p.get("seed", 2027)) == 2027:
                    metric = keyed(a["metrics"])[m]
                    equal(int(p["routes"]), keyed(r["coverage"])[m]["routes"], "敏感性主实验覆盖")
                    equal(int(p["duration_discrepancies"]), metric["flagged"], "敏感性主实验时差")
                    for key in ("same", "median_seconds", "median_meters"):
                        equal(float(p[key]), metric[key], f"敏感性主实验 {key}")


def check_performance(folder, test_n):
    scale = read_json(folder / "scale.json")
    equal([r["n"] for r in scale["results"]], [20000, 100000, 387257], "规模测试组")
    for group in scale["results"]:
        runs = group["runs"]
        equal(len(runs), scale["repeats"], "规模测试轮数")
        for r in runs:
            check_fields(r, "规模测量", raw=group["n"], total_s=r["load_s"] + r["analyze_s"])
            require(0 < r["test"] <= r["valid"] <= r["raw"] and r["peak_mib"] > 0, "规模测试计数")
        for key in runs[0]:
            equal(group["median"][key], median(r[key] for r in runs), f"规模中位数 {key}")
    for database in ("sqlite", "mysql"):
        for suffix in ("", "-before"):
            perf = read_json(folder / f"{database}{suffix}.json")
            check_fields(perf, "接口实验", database=database, test_size=test_n, source="full")
            equal(len(keyed(perf["results"], "endpoint")), 6, "接口组数")
            for r in perf["results"]:
                samples = r["samples_ms"]
                require(len(samples) == r["n"] == 50 and min(samples) > 0, "接口原始计时")
                p95 = quantiles(samples, n=100, method="inclusive")[94]
                check_fields(r, r["endpoint"], p50_ms=median(samples), p95_ms=p95, max_ms=max(samples))


def matched_table(folder, name, month, fields, expected):
    rows = read_csv(folder / f"{name}.csv")
    equal(len(rows), expected, f"同配额 {name} 记录数")
    data = {}
    for r in rows:
        if r["month"] != month:
            continue
        key = tuple(r.pop(field) for field in fields)
        require(key not in data, f"同配额 {name} 重复键")
        r.pop("month")
        data[key] = {
            k: float(v)
            if k
            in {
                "mean",
                "lower",
                "upper",
                "share",
                "jaccard_with_context",
                "median_seconds",
                "median_meters",
            }
            else int(v)
            for k, v in r.items()
        }
    return data


def check_matched(folder, report):
    """Reconcile the post-hoc tables with each other and with the original balanced queue."""
    a = report["audit"]
    days = a["days"]
    month = days[0][:7]
    meta = read_json(folder / "metadata.json")
    check_fields(
        meta, "同配额设置", seed=report["options"]["seed"], replicates=10000, software=report["runtime"]
    )
    for key in ("description", "uncertainty", "hours"):
        require(meta[key].strip(), f"同配额说明 / {key}")
    daily = matched_table(folder, "daily", month, ("ranker", "day"), 427)
    totals = matched_table(folder, "totals", month, ("ranker",), 14)
    paired = matched_table(folder, "paired", month, ("reference", "comparator", "metric"), 24)
    hours = matched_table(folder, "departure_hours", month, ("weekend", "hour"), 96)
    equal(len(daily), len(days) * len(RANKERS), "同配额每日组合")
    equal(len(totals), len(RANKERS), "同配额月度组合")
    equal(len(paired), 2 * (len(RANKERS) - 1), "同配额配对组合")
    equal(len(hours), 48, "同配额时段组合")
    for weekend in (False, True):
        heat = report["overview"]["heat"]
        group = heat[5:] if weekend else heat[:5]
        group_n = sum(map(sum, group))
        for h in range(24):
            count = sum(row[h] for row in group)
            check_fields(
                hours[str(weekend), str(h)],
                "出发时段",
                trips=count,
                group_n=group_n,
                share=count / group_n,
            )
    for ranker in sorted(RANKERS):
        total = totals[ranker,]
        for i, day in enumerate(days):
            row = daily[ranker, day]
            n = a["daily_total"][i]
            s = round(n * a["daily_same"][i])
            check_fields(row, f"{day} 同配额 / {ranker}", picks=50, same=quota(50, s, n))
            require(
                0 <= row["both"] <= row["gap"] <= row["eligible"] <= 50 - row["same"]
                and row["both"] <= row["clock"] <= 50 - row["gap"] + row["both"],
                f"{day} 同配额交集 / {ranker}",
            )
        for field in MATCH_COUNTS:
            equal(
                total[field],
                sum(daily[ranker, d][field] for d in days),
                f"同配额月合计 / {ranker} / {field}",
            )
        shared = total["shared_with_context"]
        require(
            0 <= shared <= total["picks"] and 0 < total["routes"] <= total["picks"], "同配额覆盖范围"
        )
        equal(total["jaccard_with_context"], shared / (2 * total["picks"] - shared), "同配额交并比")
        if ranker == "context":
            metric = keyed(a["metrics"])["balanced"]
            space = keyed(report["spatial"]["counts"])["balanced"]
            check_fields(
                total,
                "同配额与主实验",
                shared_with_context=metric["selected"],
                routes=keyed(report["coverage"])["balanced"]["routes"],
                clock=metric["flagged"],
                gap=space["gap_200"],
                eligible=space["eligible"],
                median_seconds=metric["median_seconds"],
                median_meters=metric["median_meters"],
            )
            equal([daily[ranker, d]["clock"] for d in days], metric["day_hits"], "同配额每日时差")
            continue
        for metric in ("clock", "gap"):
            row = paired["context", ranker, metric]
            diff = [daily["context", d][metric] - daily[ranker, d][metric] for d in days]
            check_fields(
                row,
                "同配额配对差",
                mean=mean(diff),
                wins=sum(x > 0 for x in diff),
                ties=diff.count(0),
                losses=sum(x < 0 for x in diff),
            )
            # A resampled daily mean cannot fall outside the observed paired differences.
            require(min(diff) <= row["lower"] <= row["upper"] <= max(diff), "配对区间越界")
    return daily, totals


def row_id(start, end, a, origin, b, destination, meters, seconds):
    # Compact representation for exact provenance checks on the pinned files.
    value = (start, end, a, origin, b, destination, float(meters), float(seconds))
    return hashlib.sha256(repr(value).encode()).digest()


def source_rows(mode, report, raw_dir):
    """Recount the pinned HSL source rows independently of pandas. No general CSV inference."""
    quality = report["quality"]
    target = 9 if mode == "september" else 8
    counts, issues, test = Counter(), {}, {}
    for f in quality["files"]:
        demo = mode == "demo"
        path = SAMPLE if demo else raw_dir / f["file"]
        opener = gzip.open if demo else open
        seen = set()
        with opener(path, "rt", encoding="utf-8-sig", newline="") as fp:
            reader = csv.reader(fp, strict=True)
            next(reader)
            for i, row in enumerate(reader, 2):
                key = (row[8], int(row[9])) if demo else (path.name, i)
                start, end, a, _, b, _, meters, seconds = row[:8]
                # All complete clocks in the 2025-05..09 source are local ISO timestamps.
                bad_time = len(start) != 19 or len(end) != 19
                identity = tuple(row[:8])
                errors = (
                    identity in seen,
                    bad_time,
                    not bad_time and start >= end,
                    not (1 <= len(a.strip()) <= 64 and 1 <= len(b.strip()) <= 64),
                    not float(meters or 0) > 0,
                    not float(seconds or 0) > 0,
                )
                seen.add(identity)
                if any(errors):
                    issues[key] = " / ".join(
                        tag for tag, hit in zip(REASONS.values(), errors, strict=True) if hit
                    )
                    continue
                month = int(end[5:7])
                counts[month] += 1
                if month == target:
                    test[key] = row_id(
                        start,
                        end,
                        a.strip(),
                        row[3].strip()[:120] or a.strip(),
                        b.strip(),
                        row[5].strip()[:120] or b.strip(),
                        meters,
                        seconds,
                    )
        equal(i - 1, f["raw"], f"{path.name} 原始记录数")
    for key, month in zip(SPLITS, (5, 6, 7, target), strict=True):
        equal(counts[month], quality["splits"][key]["count"], f"原始记录分月 {key}")
    equal(counts[8] if target == 9 else 0, quality["skipped"], "源文件跳月数")
    equal(sum(n for m, n in counts.items() if m > target), quality["outside"], "源文件超出截止日")
    equal(len(issues), quality["invalid"], "源文件剔除数")
    return test, issues


def verify_day(rows, daily, controls=None):
    """Check the whole ranking before truncating, even for k beyond the review budget."""
    size = len(rows)
    same = sum(r["a"] == r["b"] for r in rows)
    picks = {}
    for method in sorted(METHODS):
        rank, score = "rank_" + method, "score_" + method
        ordered = sorted(rows, key=lambda r, rank=rank: int(r[rank]))
        previous, last, s = math.inf, {True: 0, False: 0}, 0
        for k, r in enumerate(ordered, 1):
            if int(r[rank]) != k:
                raise ValueError(f"{method} 日排名缺失或重复")
            value = float(r[score])
            if not math.isfinite(value) or value < 0 or (method != "iqr" and value > 1):
                raise ValueError(f"{method} 分数范围")
            if method != "balanced":
                if previous < value:
                    raise ValueError(f"{method} 日排名与分数矛盾")
                previous = value
                continue
            flag = r["a"] == r["b"]
            s += flag
            if s != quota(k, same, size):
                raise ValueError("配额前缀计数")
            if int(r["rank_context"]) <= last[flag]:
                raise ValueError("配额组内相对次序")
            last[flag] = int(r["rank_context"])
            require(value == float(r["score_context"]), "配额改变了原始分数")
        picks[method] = ordered[:daily]
        if controls is not None and method in RANKERS:
            # Independent fixed-size selection. Do not interleave or recalculate a full ranking.
            target = quota(daily, same, size)
            remaining = {True: target, False: daily - target}
            chosen = []
            for r in ordered:
                group = r["a"] == r["b"]
                if remaining[group]:
                    chosen.append(r)
                    remaining[group] -= 1
                    if len(chosen) == daily:
                        break
            controls[method] = chosen
    return picks


def spatial(rows, stations):
    result = Counter(dict.fromkeys(("matched", "eligible", "gap_100", "gap_200", "gap_500"), 0))
    for r in rows:
        left = stations.get((r["a"], r["origin"]))
        right = stations.get((r["b"], r["destination"]))
        if not left or not right:
            continue
        result["matched"] += 1
        if r["a"] == r["b"]:
            continue
        result["eligible"] += 1
        lon1, lat1 = left
        lon2, lat2 = right
        # Great-circle length from chord length, using the same mean Earth radius.
        h = (
            math.sin((lat1 - lat2) / 2) ** 2
            + math.cos(lat1) * math.cos(lat2) * math.sin((lon1 - lon2) / 2) ** 2
        )
        arc = 2 * 6371008.8 * math.atan2(math.sqrt(h), math.sqrt(1 - h))
        meters = float(r["meters"])
        if meters < 0.8 * arc:
            for threshold in (100, 200, 500):
                result[f"gap_{threshold}"] += arc - meters > threshold
    return result


def compare_cells(row, expected):
    for key, value in expected.items():
        if row[key] == value:
            continue
        if key.startswith("score_") or key in (
            "seconds",
            "meters",
            "delta",
            "speed",
            "lower",
            "median",
            "upper",
            "p_time",
            "p_speed",
            "ratio",
        ):
            equal(float(row[key]), float(value), f"明细 / {key}")
        else:
            raise ValueError(f"明细 / {key}")


def check_blind(folder, report, selected, *, without_review_key=False):
    days = set(report["review"]["days"])
    pool = defaultdict(set)
    records = {}
    for method, rows in selected.items():
        if method != "elapsed":
            for r in rows:
                if r["date"] in days:
                    records[int(r["id"])] = r
                    pool[int(r["id"])].add(method)
    equal(len(pool), report["review"]["total"], "盲评去重总数")
    if without_review_key:
        # Public results contain no anonymous case identifiers or reviewer sheets.
        # The eight methods' candidate union above remains independently checkable.
        return
    key = keyed(read_json(folder / "private" / "key.json"), "case")
    sheet = keyed(read_csv(folder / "review.csv"), "case")
    equal(set(sheet), set(key), "盲评表与映射编号")
    equal(len(key), len(pool), "盲评映射大小")
    equal({x["id"] for x in key.values()}, set(pool), "盲评并集")
    levels = keyed(report["overview"]["levels"], "level")
    fields = "a b origin destination meters seconds speed delta n lower median upper".split()
    for case, item in key.items():
        record = records[item["id"]]
        equal(item["day"], record["date"], "盲评日期")
        equal(sorted(item["methods"]), sorted(pool[item["id"]]), "盲评方法集合")
        expected = {field: record[field] for field in fields}
        expected["level"] = levels[int(record["level"])]["title"]
        for field in ("start", "end"):
            expected[field] = datetime.fromisoformat(record[field]).isoformat()
        equal(set(sheet[case]), set(expected) | {"case", "judgement", "note"}, "盲评表字段")
        compare_cells(sheet[case], expected)


def check_issues(folder, quality, expected):
    issues = read_csv(folder / "quality-issues.csv")
    equal(len(issues), quality["invalid"], "剔除记录数")
    reasons = Counter()
    mapping = {}
    for r in issues:
        key = r["source"], int(r["line"])
        require(key not in mapping, "剔除记录重复")
        mapping[key] = r["reasons"]
        reasons.update(r["reasons"].split(" / "))
    equal(reasons, Counter({REASONS[k]: v for k, v in quality["reasons"].items()}), "剔除原因明细")
    equal(sum(" / " in s for s in mapping.values()), quality["overlap"], "多原因记录数")
    if expected is not None:
        equal(mapping, expected, "剔除明细与原始记录不符")


def compare_tree(actual, reference, label):
    if isinstance(reference, dict):
        equal(set(actual), set(reference), label)
        for k, v in reference.items():
            compare_tree(actual[k], v, f"{label}/{k}")
    elif isinstance(reference, list):
        equal(len(actual), len(reference), label)
        for i, v in enumerate(reference):
            compare_tree(actual[i], v, f"{label}/{i}")
    else:
        equal(actual, reference, label)


def check_control_rows(controls, matched, stations):
    daily, totals = matched
    reference = {r["id"] for r in controls["context"]}
    for ranker, rows in controls.items():
        for day, stream in groupby(rows, key=lambda r: r["date"]):
            picked = list(stream)
            clock = [r for r in picked if abs(float(r["delta"])) > 60]
            space = spatial(picked, stations)
            check_fields(
                daily[ranker, day],
                f"逐条同配额 / {day} / {ranker}",
                picks=len(picked),
                same=sum(r["a"] == r["b"] for r in picked),
                clock=len(clock),
                eligible=space["eligible"],
                gap=space["gap_200"],
                both=spatial(clock, stations)["gap_200"],
            )
        check_fields(
            totals[ranker,],
            f"逐条同配额 / {ranker}",
            routes=len({(r["a"], r["b"]) for r in rows}),
            shared_with_context=len(reference & {r["id"] for r in rows}),
            median_seconds=median(float(r["seconds"]) for r in rows),
            median_meters=median(float(r["meters"]) for r in rows),
        )


def check_local(folder, mode, reference, raw_dir=None, matched=None, *, without_review_key=False):
    """Read one day at a time and retain only selected rows for cross-day comparisons."""
    report = read_json(folder / "report.json")
    tables(folder, report)
    for key in reference.keys() - {"runtime", "analysis_seconds", "times", "load_seconds"}:
        compare_tree(report[key], reference[key], f"{mode} 与发布结果不同 / {key}")
    a, o = report["audit"], report["overview"]
    daily = report["options"]["daily"]
    if mode == "demo" or raw_dir is not None:
        source, issues = source_rows(mode, report, raw_dir)
    else:
        source, issues = None, None
    check_issues(folder, report["quality"], issues)
    stations = {
        (s["ID"], s["Nimi"]): (math.radians(float(s["x"])), math.radians(float(s["y"])))
        for s in read_csv(STATIONS)
    }
    selected, errors, hits = defaultdict(list), defaultdict(list), defaultdict(list)
    controls = defaultdict(list)
    all_spatial, clusters, levels, heat = Counter(), Counter(), Counter(), Counter()
    days = []
    last, flags, count = ("", "", 0), 0, 0
    with gzip.open(folder / "test-scores.csv.gz", "rt", encoding="utf-8-sig", newline="") as fp:
        rows = csv.DictReader(fp, strict=True)
        fields = rows.fieldnames
        require(fields and len(fields) == len(set(fields)), "逐条分数表头缺失或重复")
        for index, (day, stream) in enumerate(groupby(rows, key=lambda r: r["date"])):
            days.append(day)
            batch = list(stream)
            equal(len(batch), a["daily_total"][index], f"{day} 行数")
            equal(
                median(float(r["seconds"]) for r in batch),
                a["daily_median_seconds"][index],
                f"{day} 时长中位数",
            )
            for r in batch:
                count += 1
                start, end = datetime.fromisoformat(r["start"]), datetime.fromisoformat(r["end"])
                # Source files and the sample both preserve month and original record order.
                order = r["end"], r["source"], int(r["line"])
                if (
                    r["id"] != str(count)
                    or order <= last
                    or r["end"][:10] != day
                    or start >= end
                    or not (r["start"].endswith("+0300") and r["end"].endswith("+0300"))
                ):
                    raise ValueError(f"{day} 时间或顺序错误")
                last = order
                meters, seconds = float(r["meters"]), float(r["seconds"])
                if source is not None:
                    expected = source.pop((r["source"], int(r["line"])), None)
                    actual = row_id(
                        r["start"][:19].replace(" ", "T"),
                        r["end"][:19].replace(" ", "T"),
                        r["a"],
                        r["origin"],
                        r["b"],
                        r["destination"],
                        meters,
                        seconds,
                    )
                    equal(actual, expected, f"{day} 源记录不符、重复或越界")
                if (
                    r["same"] != str(r["a"] == r["b"])
                    or int(r["hour"]) != start.hour
                    or int(r["weekday"]) != start.weekday()
                    or meters <= 0
                    or seconds <= 0
                ):
                    raise ValueError(f"{day} 来源字段或时间衍生变量不符")
                equal(float(r["speed"]), 3.6 * meters / seconds, "均速")
                delta = (end - start).total_seconds() - seconds
                equal(float(r["delta"]), delta, "时长差")
                flags += abs(delta) > 60
                clusters[int(r["cluster"])] += 1
                levels[int(r["level"])] += 1
                heat[start.weekday(), start.hour] += 1
            share = sum(r["a"] == r["b"] for r in batch) / len(batch)
            equal(share, a["daily_same"][index], f"{day} 同站占比")
            all_spatial.update(spatial(batch, stations))
            day_controls = {} if matched is not None else None
            for method, picked in verify_day(batch, daily, day_controls).items():
                selected[method].extend(picked)
                errors[method].append(abs(sum(r["a"] == r["b"] for r in picked) - daily * share))
                hits[method].append(sum(abs(float(r["delta"])) > 60 for r in picked))
            if day_controls is not None:
                for method, picked in day_controls.items():
                    controls[method].extend(picked)
    equal(days, a["days"], "还车日序列")
    require(not source, "未纳入测试的源记录")
    check_fields(a, "测试总数", clock_flags=flags, clock_total=count)
    equal(
        heat,
        Counter({(d, h): n for d, row in enumerate(o["heat"]) for h, n in enumerate(row)}),
        "借车热力图",
    )
    equal(levels, Counter({x["level"]: x["n"] for x in o["levels"]}), "参照层次")
    equal(clusters, Counter({x["id"]: x["n"] for x in o["patterns"]}), "聚类规模")
    for group, method in (("patterns", "balanced"), ("original_patterns", "context")):
        equal(
            Counter(int(r["cluster"]) for r in selected[method]),
            Counter({x["id"]: x["picks"] for x in o[group]}),
            "模式入选",
        )
    ids = {m: {r["id"] for r in chosen} for m, chosen in selected.items()}
    if matched is not None:
        equal({r["id"] for r in controls["context"]}, ids["balanced"], "同配额分层名单")
        check_control_rows(controls, matched, stations)
    for pair in a["overlap"]:
        equal(len(ids[pair["a"]] & ids[pair["b"]]), pair["shared"], "逐条名单交集")
    locations = keyed(report["spatial"]["counts"])
    check_fields(locations["all"], "全部空间核对", **all_spatial)
    for m, chosen in selected.items():
        metric = keyed(a["metrics"])[m]
        check_fields(
            metric,
            m,
            same=sum(r["a"] == r["b"] for r in chosen),
            sparse=sum(int(r["level"]) >= 3 for r in chosen),
            median_meters=median(float(r["meters"]) for r in chosen),
            median_seconds=median(float(r["seconds"]) for r in chosen),
        )
        if m != "elapsed":
            counts = {str(t): sum(abs(float(r["delta"])) > t for r in chosen) for t in (30, 60, 300)}
            check_fields(metric, m, threshold_counts=counts, day_hits=hits[m])
        check_fields(
            keyed(report["coverage"])[m],
            m,
            routes=len({(r["a"], r["b"]) for r in chosen}),
            origins=len({r["a"] for r in chosen}),
            clusters=len({r["cluster"] for r in chosen}),
            max_diff=max(errors[m]),
            mean_diff=mean(errors[m]),
        )
        check_fields(locations[m], m, **spatial(chosen, stations))
    for row, expected in zip(read_csv(folder / "candidates.csv"), selected["balanced"], strict=True):
        equal(set(row), set(expected), "候选导出字段")
        compare_cells(row, expected)
    check_blind(folder, report, selected, without_review_key=without_review_key)
    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=MODES, help="只核验一种默认实验，省略跨月、敏感性和性能汇总")
    parser.add_argument("--results", type=Path, default=ROOT / "results", help="已发布汇总的父目录")
    parser.add_argument("--output", type=Path, help="本地离线实验的父目录，必须含 test-scores.csv.gz")
    parser.add_argument("--raw-dir", type=Path, help="原始 HSL 月度 CSV 所在目录")
    parser.add_argument(
        "--without-review-key",
        action="store_true",
        help="仅与 --output 合用。盲评只核对日期、初始状态与候选并集总数，跳过解盲映射和复核表。",
    )
    args = parser.parse_args(argv)
    if args.without_review_key:
        if args.output is None:
            parser.error("--without-review-key 需要同时提供 --output")
        print(
            "核验范围受限  盲评只核对日期、初始状态与候选并集总数。"
            "未核验匿名编号、方法映射及复核表中的证据字段。",
            flush=True,
        )
    try:
        modes = (args.mode,) if args.mode else MODES
        reports = {}
        check_sample(args.raw_dir, "september" in modes)
        print(
            "通过  48,000 行抽样结构" + ("、原始文件摘要和抽样溯源" if args.raw_dir else ""), flush=True
        )
        for mode in modes:
            folder = args.results / mode
            report = reports[mode] = read_json(folder / "report.json")
            check_report(mode, report)
            tables(folder, report)
            print(f"通过  {mode} 报告与 8 份汇总表", flush=True)
            matched = None
            if mode != "demo":
                matched = check_matched(args.results / "matched", report)
                print(f"通过  {mode} 同配额对照的日表、月表、配对差与出发小时", flush=True)
            if args.output:
                count = check_local(
                    args.output / mode,
                    mode,
                    report,
                    args.raw_dir,
                    matched,
                    without_review_key=args.without_review_key,
                )
                scope = "盲评并集总数" if args.without_review_key else "复核材料"
                print(f"通过  {mode} 本地明细 {count:,} 条，逐日排名、配额与{scope}", flush=True)
        if not args.mode:
            frozen(reports["full"], reports["september"])
            check_sensitivity(args.results / "sensitivity", reports)
            check_performance(
                args.results / "performance", reports["full"]["quality"]["splits"]["test"]["count"]
            )
            print("通过  冻结分区、预算、种子对及性能汇总")
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        ArithmeticError,
        StopIteration,
        csv.Error,
        EOFError,
    ) as exc:
        print(f"核验失败  {type(exc).__name__} {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""A single data contract for the CLI, web import and experiments."""

from __future__ import annotations

import csv
import gzip
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .sources import sha256

ALIASES = {
    "start": ["Departure", "start", "started_at", "借车时间", "出发时间", "开始时间"],
    "end": ["Return", "end", "ended_at", "还车时间", "到达时间", "结束时间"],
    "a": [
        "Departure station id",
        "start_station_id",
        "origin",
        "起点站编号",
        "借车站编号",
        "起点站",
        "起点",
    ],
    "b": [
        "Return station id",
        "end_station_id",
        "destination",
        "终点站编号",
        "还车站编号",
        "终点站",
        "终点",
    ],
    "meters": [
        "Covered distance (m)",
        "distance_m",
        "meters",
        "distance",
        "里程",
        "距离",
        "里程(米)",
        "骑行距离",
    ],
    "seconds": ["Duration (sec.)", "duration_s", "seconds", "duration", "时长", "骑行时长", "时长(秒)"],
    "origin": ["Departure station name", "start_station_name", "借车站名称", "起点站名称"],
    "destination": ["Return station name", "end_station_name", "还车站名称", "终点站名称"],
}
REQUIRED = {"start", "end", "a", "b", "meters"}
REASONS = {
    "duplicate": "重复记录",
    "bad_time": "时间无法解析",
    "time_order": "还车不晚于借车",
    "bad_station": "站号为空或过长",
    "bad_distance": "里程无效或非正",
    "bad_duration": "时长无效或非正",
}
CLOCK_LIMIT = 60  # held-out audit definition, seconds. Not an input to the detector.


@dataclass
class Input:
    path: Path
    name: str = ""
    mapping: dict[str, str] = field(default_factory=dict)
    distance_unit: str = "m"
    duration_unit: str = "s"
    timezone: str = "Europe/Helsinki"
    demo: bool = False


def _header(path: Path, encoding: str, demo: bool = False) -> list[str]:
    opener = gzip.open if demo else open
    with opener(path, mode="rt", encoding=encoding, newline="") as f:
        names = next(csv.reader(f, strict=True), [])
        if len(names) < 5 or len(names) > 128 or not all(n.strip() and len(n) <= 120 for n in names):
            raise ValueError("CSV 需使用逗号分隔、首行为列名，列数应为 5 至 128。")
        if len(set(names)) != len(names):
            raise ValueError("CSV 存在重复列名，请先改名。")
        return names


def inspect(path: Path, demo: bool = False) -> dict:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            cols = _header(path, encoding, demo)
            break
        except UnicodeDecodeError:
            if encoding == "gb18030":
                raise ValueError("仅支持 UTF-8 或 GB18030 编码的 CSV。") from None
        except csv.Error as exc:
            raise ValueError("无法读取 CSV 表头，请检查引号与分隔符。") from exc
    lookup = {c.strip().casefold(): c for c in cols}
    mapping = {
        k: next((lookup[s.casefold()] for s in values if s.casefold() in lookup), "")
        for k, values in ALIASES.items()
    }
    return {"columns": cols, "mapping": mapping, "encoding": encoding}


def _datetime(values: pd.Series, tz: str) -> pd.Series:
    # Reject mixed tz conventions rather than silently treating naive timestamps as UTC.
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        zone = ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("时区名称无效，请使用 IANA 时区名称。") from exc
    text = values.str.strip()
    # A date with no clock time is not evidence of a midnight departure.
    text = text.where(text.str.match(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}"), "")
    aware = text.str.contains(r"(?:[zZ]|[+-]\d{2}:?\d{2})$", na=False)
    if aware.any() and (~aware & text.ne("")).any():
        raise ValueError("同一时间列不能混用带偏移和无偏移的时间。")
    fmt = "ISO8601"
    if aware.any():
        return pd.to_datetime(text, format=fmt, errors="coerce", utc=True).dt.tz_convert(zone)
    wall = pd.to_datetime(text, format=fmt, errors="coerce")
    return wall.dt.tz_localize(zone, ambiguous="NaT", nonexistent="NaT")


def load_one(spec: Input, max_rows: int = 1_000_000) -> tuple[pd.DataFrame, dict, pd.DataFrame]:
    p = spec.path
    meta = inspect(p, spec.demo)
    mapping = {k: v for k, v in (spec.mapping or meta["mapping"]).items() if v}
    if not REQUIRED.issubset(mapping) or not set(mapping).issubset(ALIASES):
        raise ValueError("请指定借还时间、起终站编号与骑行里程。")
    if len(set(mapping.values())) != len(mapping) or not set(mapping.values()).issubset(
        meta["columns"]
    ):
        raise ValueError("映射列不存在或被重复使用。")
    if spec.distance_unit not in ("m", "km") or spec.duration_unit not in ("s", "min"):
        raise ValueError("里程单位需为 m/km，时长单位需为 s/min。")
    encoding = meta["encoding"]
    args = dict(
        dtype=str,
        keep_default_na=False,
        skip_blank_lines=False,
        nrows=max_rows + 1,
        compression="gzip" if spec.demo else None,
    )
    try:
        raw = pd.read_csv(p, encoding=encoding, **args)
    except UnicodeDecodeError:
        if spec.demo:
            raise
        encoding = "gb18030"
        raw = pd.read_csv(p, encoding=encoding, **args)
    if len(raw) > max_rows:
        raise ValueError(f"单个数据文件最多 {max_rows:,} 行，请按月份拆分。")
    if not isinstance(raw.index, pd.RangeIndex):
        raise ValueError("CSV 的数据列数与表头不一致。")
    if not len(raw):
        raise ValueError("CSV 只有表头，没有行程。")
    # Preserve all original columns for the exact duplicate test. Provenance fields are not observations.
    source = re.split(r"[/\\]", spec.name or p.name)[-1][:140]
    frame = pd.DataFrame(index=raw.index)
    frame["source"] = raw.pop("_source") if spec.demo else source
    frame["line"] = raw.pop("_line").astype(int) if spec.demo else np.arange(2, len(raw) + 2)
    duplicate = raw.duplicated()
    cols = raw[list(mapping.values())].rename(columns={v: k for k, v in mapping.items()})
    for name in ("start", "end"):
        frame[name] = _datetime(cols[name], spec.timezone)
    for code, label in (("a", "origin"), ("b", "destination")):
        frame[code] = cols[code].str.strip()
        names = cols.get(label, frame[code]).str.strip().str.slice(0, 120)
        frame[label] = names.where(names != "", frame[code])
    meters = pd.to_numeric(cols.meters, errors="coerce").astype(float)
    frame["meters"] = meters * (1000 if spec.distance_unit == "km" else 1)
    elapsed = (frame.end - frame.start).dt.total_seconds()
    if "seconds" in cols:
        frame["seconds"] = pd.to_numeric(cols.seconds, errors="coerce").astype(float) * (
            60 if spec.duration_unit == "min" else 1
        )
        frame["delta"] = elapsed - frame.seconds
    else:
        frame["seconds"] = elapsed
        frame["delta"] = np.nan
    flags = pd.DataFrame(
        {
            "duplicate": duplicate,
            "bad_time": frame.start.isna() | frame.end.isna(),
            "time_order": elapsed <= 0,
            "bad_station": ~(frame.a.str.len().between(1, 64) & frame.b.str.len().between(1, 64)),
            "bad_distance": ~(np.isfinite(frame.meters) & (frame.meters > 0)),
            "bad_duration": ~(np.isfinite(frame.seconds) & (frame.seconds > 0)),
        }
    )
    valid = ~flags.any(axis=1)
    bad = frame.loc[~valid, ["source", "line"]].copy()
    bad["reasons"] = [
        " / ".join(REASONS[key] for key, hit in zip(flags.columns, row, strict=True) if hit)
        for row in flags[~valid].to_numpy()
    ]
    df = frame.loc[valid].copy()
    for c in ["source", "a", "b", "origin", "destination"]:
        df[c] = df[c].astype("category")
    df["speed"] = df.meters / df.seconds * 3.6
    if not np.isfinite(df.speed).all() or (df.speed <= 0).any():
        raise ValueError("里程与时长的比值超出计算范围，请核对单位。")
    df["same"] = df.a.astype(str).eq(df.b.astype(str))
    df["hour"] = df.start.dt.hour.astype("int8")
    df["weekday"] = df.start.dt.dayofweek.astype("int8")
    df["date"] = df.end.dt.strftime("%Y-%m-%d").astype("category")
    details = {
        "file": source,
        "sha256": sha256(p),
        "raw": len(raw),
        "valid": len(df),
        "invalid": len(bad),
        "overlap": int((flags.sum(axis=1) > 1).sum()),
        "reasons": {k: int(v) for k, v in flags.sum().items()},
        "same": int(df.same.sum()),
        "exact_seconds": int((df.delta == 0).sum()),
        "duration_source": "column" if "seconds" in cols else "timestamps",
        "mapping": mapping,
        "distance_unit": spec.distance_unit,
        "duration_unit": spec.duration_unit,
        "timezone": spec.timezone,
        "encoding": encoding,
        "median_seconds": float(df.seconds.median()) if len(df) else None,
        "median_meters": float(df.meters.median()) if len(df) else None,
    }
    return df.reset_index(drop=True), details, bad.reset_index(drop=True)


@dataclass
class Dataset:
    history: pd.DataFrame
    train: pd.DataFrame
    validation: pd.DataFrame
    test: pd.DataFrame
    quality: dict
    rejected: pd.DataFrame


def _interval(df):
    return dict(count=len(df), start=df.end.min().isoformat(), end=df.end.max().isoformat())


def split_frames(
    frames: list[pd.DataFrame], reports: list[dict], rejected: list[pd.DataFrame], calendar: bool
) -> Dataset:
    df = pd.concat(frames, ignore_index=True)
    if len(df) < 80:
        raise ValueError(f"仅 {len(df)} 条通过检查，需要至少 80 条及 4 个不同的还车时刻。")
    df = df.sort_values("end", kind="stable", ignore_index=True)
    if calendar:
        if df.end.min().strftime("%Y-%m") < "2025-05":
            raise ValueError("存在早于研究窗口的还车时间。")
        boundaries = [
            int(df.end.searchsorted(pd.Timestamp(f"2025-{month:02d}-01", tz=df.end.dt.tz)))
            for month in range(6, 10)
        ]
    else:
        # All trips completing simultaneously belong to the same partition.
        counts = df.end.value_counts(sort=False).sort_index().cumsum().to_numpy()
        if len(counts) < 4:
            raise ValueError("还车时刻少于 4 个，无法按时间划分。")
        cuts = []
        for fraction, remaining in [(0.25, 3), (0.55, 2), (0.75, 1)]:
            closest = int(np.argmin(np.abs(counts - fraction * len(df))))
            cuts.append(min(len(counts) - remaining - 1, max(closest, cuts[-1] + 1 if cuts else 0)))
        boundaries = [int(counts[i]) for i in cuts] + [len(df)]
    starts = [0] + boundaries[:-1]
    skipped = 0
    if calendar and len(reports) == 5:
        # Reuse the same May/June/July splits. No August rows can enter training.
        skipped = boundaries[-1] - boundaries[-2]
        starts[-1] = boundaries[-1]
        boundaries[-1] = int(df.end.searchsorted(pd.Timestamp("2025-10-01", tz=df.end.dt.tz)))
    groups = []
    for lo, hi in zip(starts, boundaries, strict=True):
        group = df.iloc[lo:hi].reset_index(drop=True)
        if len(group) < 8:
            raise ValueError("至少一个时间分区不足 8 条，请补充覆盖不同还车时间的数据。")
        groups.append(group)
    info = {
        "files": reports,
        "raw": sum(x["raw"] for x in reports),
        "valid": len(df),
        "invalid": sum(x["invalid"] for x in reports),
        "outside": len(df) - boundaries[-1],
        "skipped": skipped,
        "splits": {
            k: _interval(g)
            for k, g in zip(["history", "train", "validation", "test"], groups, strict=True)
        },
        "scheme": "months" if calendar else "chronological",
        "reasons": {k: sum(r["reasons"][k] for r in reports) for k in REASONS},
        "overlap": sum(r["overlap"] for r in reports),
    }
    if len(reports) > 1:
        # Pin provenance before merging. HSL files partition by start month, checked by load_dataset.
        info["start_month_partition"] = True
    return Dataset(*groups, info, pd.concat(rejected, ignore_index=True))


def load_dataset(specs: list[Input], calendar: bool = False) -> Dataset:
    if len(specs) > 1 and not (calendar and len(specs) in (4, 5)):
        raise ValueError("仅官方跨月模式支持多文件。")
    frames, reports, bad = [], [], []
    for i, spec in enumerate(specs):
        df, report, issues = load_one(spec)
        if len(specs) > 1:
            if not ((df.start.dt.year == 2025) & (df.start.dt.month == 5 + i)).all():
                raise ValueError(f"{spec.path.name} 中有偏离文件月份的出发时间。")
        frames.append(df)
        reports.append(report)
        bad.append(issues)
    return split_frames(frames, reports, bad, calendar)

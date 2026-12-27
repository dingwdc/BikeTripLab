"""Small fixtures here isolate errors. No fixture contributes to research counts."""

import csv
import gzip

import pandas as pd
import pytest

from biketriplab.clean import Input, _datetime, inspect, load_dataset, load_one
from biketriplab.sources import DEMO, sha256, verify

HEADER = ["出发时间", "还车时间", "起点站", "终点站", "里程", "骑行时长"]
ROW = ["2025-07-03 08:05", "2025-07-03 08:15", "001", "002", "1.5", "10"]


def save(tmp_path, rows, header=HEADER, encoding="utf-8-sig"):
    p = tmp_path / "城市.csv"
    with p.open("w", encoding=encoding, newline="") as f:
        csv.writer(f).writerows([header, *rows])
    return p


@pytest.mark.parametrize("encoding", ["gb18030", "utf-8-sig"])
def test_units_and_identifier(tmp_path, encoding):
    p = save(tmp_path, [ROW, ROW], encoding=encoding)
    assert inspect(p)["encoding"] == encoding
    df, rep, rejected = load_one(
        Input(p, distance_unit="km", duration_unit="min", timezone="Asia/Shanghai")
    )
    assert df.a.iloc[0] == "001" and df.origin.iloc[0] == "001"
    assert df.meters.tolist() == [1500]
    assert df.speed.tolist() == [9] and df.delta.iloc[0] == 0
    assert df.start.iloc[0].isoformat() == "2025-07-03T08:05:00+08:00"
    assert rep["raw"] == 2 and rep["invalid"] == rep["reasons"]["duplicate"] == 1
    assert rejected.iloc[0].line == 3 and rejected.iloc[0].reasons == "重复记录"


def test_multifailure_is_counted_once(tmp_path):
    p = save(tmp_path, [ROW, [ROW[1], ROW[0], "", "b", "-1", "0"], ["2025-07-03", *ROW[1:]]])
    df, rep, rejected = load_one(Input(p))
    assert (len(df), len(rejected), rep["overlap"]) == (1, 2, 1)
    assert rep["reasons"] == dict(
        duplicate=0, bad_time=1, time_order=1, bad_station=1, bad_distance=1, bad_duration=1
    )
    assert rejected.line.tolist() == [3, 4]


def test_external_mapping_without_duration(tmp_path):
    p = save(tmp_path, [ROW[:-1]], ["t0", "t1", "from", "to", "km"])
    mapping = dict(start="t0", end="t1", a="from", b="to", meters="km")
    df, rep, _ = load_one(Input(p, mapping=mapping, distance_unit="km"))
    assert df.seconds.tolist() == [600] and df.delta.isna().all()
    assert rep["duration_source"] == "timestamps"
    with pytest.raises(ValueError, match="重复"):
        load_one(Input(p, mapping=mapping | dict(a="to")))
    with pytest.raises(ValueError, match="借还"):
        load_one(Input(p))


def test_dst_offsets_do_not_invent_time():
    wall = _datetime(pd.Series(["2025-03-30T03:30", "2025-10-26T03:30"]), "Europe/Helsinki")
    assert wall.isna().all()
    explicit = _datetime(
        pd.Series(["2025-10-26T03:30+03:00", "2025-10-26T03:30+02:00"]), "Europe/Helsinki"
    )
    assert (explicit.iloc[1] - explicit.iloc[0]).total_seconds() == 3600
    assert _datetime(pd.Series(["2025-12-31T19:00:00Z"]), "Asia/Shanghai").iloc[0].day == 1
    with pytest.raises(ValueError, match="混用"):
        _datetime(pd.Series(["2025-10-26T03:30+03:00", "2025-10-26T03:30"]), "Europe/Helsinki")
    with pytest.raises(ValueError, match="时区"):
        _datetime(pd.Series([ROW[0]]), "NoCity/NoZone")


def test_bad_headers_limits_and_hash(tmp_path):
    with pytest.raises(ValueError, match="重复"):
        inspect(save(tmp_path, [ROW], HEADER[:-1] + [HEADER[0]]))
    with pytest.raises(ValueError, match="最多"):
        load_one(Input(save(tmp_path, [ROW, ROW])), max_rows=1)
    with pytest.raises(ValueError, match="没有行程"):
        load_one(Input(save(tmp_path, [])))
    with pytest.raises(ValueError, match="至少 80"):
        load_dataset([Input(save(tmp_path, [ROW]))])
    p = save(tmp_path, [ROW])
    spec = {"sha256": sha256(p), "size": p.stat().st_size}
    verify(p, spec)
    with pytest.raises(ValueError, match="校验失败"):
        verify(p, dict(spec, sha256="0" * 64))


def test_time_splits_keep_ties_together(tmp_path):
    rows = []
    for i in range(140):
        end = pd.Timestamp("2025-08-01") + pd.Timedelta(minutes=i // 7)
        rows.append([str(end - pd.Timedelta(minutes=3)), str(end), str(i), "02", 300, 180])
    data = load_dataset([Input(save(tmp_path, rows[::-1]))])
    sets = [data.history, data.train, data.validation, data.test]
    assert sum(map(len, sets)) == 140
    assert all(a.end.max() < b.end.min() for a, b in zip(sets, sets[1:], strict=False))
    with pytest.raises(ValueError, match="4 个"):
        load_dataset([Input(save(tmp_path, [ROW[:2] + [str(i)] + ROW[3:] for i in range(120)]))])


def test_bundled_sample_provenance():
    with gzip.open(DEMO, "rt", encoding="utf-8", newline="") as f:
        pairs = [(r["_source"], int(r["_line"])) for r in csv.DictReader(f)]
    assert len(pairs) == len(set(pairs)) == 48000 and min(line for src, line in pairs) >= 2
    assert pd.Series([s for s, _ in pairs]).value_counts().to_dict() == {
        f"2025-0{m}.csv": 12000 for m in range(5, 9)
    }
    data = load_dataset([Input(DEMO, demo=True)], calendar=True)
    assert data.quality["valid"] == 47029
    assert data.quality["outside"] == 4
    assert [len(s) for s in (data.history, data.train, data.validation, data.test)] == [
        11792,
        11783,
        11720,
        11730,
    ]
    assert data.validation.end.max() < data.test.end.min()

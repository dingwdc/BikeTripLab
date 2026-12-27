"""Small test-only exports with known weekdays, ranking boundaries and durations."""

import csv
import gzip
import json
from datetime import datetime, timedelta

import pytest

from scripts.inspect_patterns import inspect_month, main


def export(folder, monday="2025-08-04", *, score_change=None, pattern_change=None):
    folder.mkdir()
    midnight = datetime.fromisoformat(monday + "T00:00:00+03:00")
    # Row 1 departs on Sunday, potentially in the previous month. It returns on Monday.
    # Rows 2–5 straddle strict duration cutoffs. Rank 51 is outside the daily list.
    times = {
        1: (-241, 14520),
        2: (16 * 60, 3600),
        3: (19 * 60 + 59, 3601),
        4: (15 * 60, 14400),
        5: (10 * 60, 14401),
        6: (20 * 60, 60),
        51: (16 * 60, 14401),
        52: (16 * 60, 60),
        53: (17 * 60, 60),
    }
    scores = []
    for rank in range(1, 54):
        minute, seconds = times.get(rank, (7 * 60, 60))
        start = midnight + timedelta(minutes=minute)
        scores.append(
            dict(
                start=start.isoformat(),
                end=(start + timedelta(seconds=seconds)).isoformat(),
                date=monday,
                a="001",
                b="001" if rank == 1 else "1",
                same=rank == 1,
                hour=start.hour,
                weekday=start.weekday(),
                seconds=seconds,
                cluster=7 if rank <= 51 else 2,
                rank_balanced=rank,
            )
        )
    # The names deliberately describe neither the times nor station IDs in this fixture.
    patterns = [
        dict(
            id=7,
            name="短时同站借还",
            n=51,
            picks=50,
            per1000=50000 / 51,
            peak=7,
            same=1 / 51,
            weekend=1 / 51,
        ),
        dict(id=2, name="周末凌晨短程", n=2, picks=0, per1000=0, peak=16, same=0, weekend=0),
    ]
    scores[0].update(score_change or {})
    patterns[0].update(pattern_change or {})
    with gzip.open(folder / "test-scores.csv.gz", "wt", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(scores[0]))
        writer.writeheader()
        writer.writerows(reversed(scores))
    with (folder / "patterns.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(patterns[0]))
        writer.writeheader()
        writer.writerows(patterns)


def test_recounts_each_cluster_and_cross_month_departures(tmp_path, capsys):
    export(tmp_path / "full")
    export(tmp_path / "september", "2025-09-01")
    main(["--output", str(tmp_path), "--json"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["daily_limit"] == 50
    assert set(doc["months"]) == {"2025-08", "2025-09"}
    for month in doc["months"].values():
        assert month["all"]["n"] == 53
        assert month["selected"]["n"] == 50
        group, empty = month["clusters"]
        total, selected = group["all"], group["selected"]
        assert group["per1000"] == pytest.approx(1000 * 50 / 51)
        assert (total["n"], total["different"], total["weekday_16_19"]) == (51, 50, 3)
        assert (selected["n"], selected["different"], selected["weekday_16_19"]) == (50, 49, 2)
        assert selected["weekdays"] == [49, 0, 0, 0, 0, 0, 1]
        assert selected["weekend"] == selected["weekend_blocks"]["傍晚"] == 1
        assert selected["weekday_blocks"]["傍晚"] == 2
        assert selected["blocks"]["傍晚"] == 3
        assert selected["weekday_class"] == "周中" and selected["peak_block"] == "清晨"
        assert (total["different_gt_3600"], total["different_gt_14400"]) == (4, 2)
        assert (selected["different_gt_3600"], selected["different_gt_14400"]) == (3, 1)
        assert empty["all"]["peak_hour"] == 16
        assert empty["selected"]["n"] == 0
        assert empty["selected"]["peak_hour"] is empty["selected"]["weekday_class"] is None

    main(["--output", str(tmp_path)])
    table = capsys.readouterr().out
    assert table.count("|7|短时同站借还|入选|50|—|1|49|1|2|周中|清晨|7|3|1|") == 2
    assert table.count("|合计|全月|全体|53|") == 2


@pytest.mark.parametrize("column", ["n", "picks", "per1000", "peak", "same", "weekend"])
def test_detects_inconsistent_pattern_aggregates(tmp_path, column):
    export(tmp_path / "full", pattern_change={column: 0})
    with pytest.raises(ValueError, match=rf"patterns\.csv 簇 7 的 {column} "):
        inspect_month(tmp_path / "full", "2025-08")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"weekday": 0}, "星期"),
        ({"hour": 0}, "小时"),
        ({"date": "2025-09-02"}, "还车日"),
        ({"same": False}, "同站标志"),
        ({"cluster": 9}, "簇号"),
        ({"rank_balanced": 2}, "排名重复"),
        ({"rank_balanced": 54}, "排名不连续"),
    ],
)
def test_rejects_invalid_rows_without_partial_json(tmp_path, capsys, change, message):
    export(tmp_path / "full")
    export(tmp_path / "september", "2025-09-01", score_change=change)
    with pytest.raises(SystemExit) as error:
        main(["--output", str(tmp_path), "--json"])
    output = capsys.readouterr()
    assert error.value.code == 2 and not output.out
    assert message in output.err

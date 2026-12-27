"""Integrity checks must work offline, including when the input is subtly wrong."""

import pytest

from scripts import verify_results as verify


def published(mode="demo"):
    return verify.read_json(verify.ROOT / "results" / mode / "report.json")


def test_published_tables_sensitivity_and_performance():
    assert verify.main([]) == 0


@pytest.mark.parametrize(
    ("table", "column", "label"),
    [
        ("daily", "same", "同配额"),
        ("totals", "gap", "月合计"),
        ("paired", "wins", "配对差"),
        ("departure_hours", "trips", "出发时段"),
    ],
)
def test_cross_check_detects_changed_matched_table(monkeypatch, table, column, label):
    read = verify.read_csv

    def changed(path):
        rows = read(path)
        if path.stem == table:
            rows[0][column] = str(int(rows[0][column]) + 1)
        return rows

    monkeypatch.setattr(verify, "read_csv", changed)
    with pytest.raises(ValueError, match=label):
        verify.check_matched(verify.ROOT / "results" / "matched", published("full"))


def test_matched_parameter_drift(monkeypatch):
    report = published("full")
    read = verify.read_json
    monkeypatch.setattr(verify, "read_json", lambda path: read(path) | {"replicates": 500})
    with pytest.raises(ValueError, match="replicates"):
        verify.check_matched(verify.ROOT / "results" / "matched", report)


def test_demo_recount_from_original_cells():
    report = published()
    test_rows, issues = verify.source_rows("demo", report, None)
    assert len(test_rows) == 11730
    assert len(issues) == 971
    # This source station name has a leading space. Normalization preserves its unusual ID.
    assert test_rows["2025-08.csv", 462551] == verify.row_id(
        "2025-08-01T10:24:20",
        "2025-08-01T11:12:30",
        "*40",
        "Puotila",
        "161",
        "Eteläesplanadi",
        11955,
        2886,
    )


def test_calendar_leakage_and_drift():
    aug, sep = published("full"), published("september")
    sep["quality"]["splits"]["validation"]["end"] = "2025-08-01T00:00:00+03:00"
    with pytest.raises(ValueError, match="validation 时间隔离"):
        verify.check_report("september", sep)
    sep = published("september")
    sep["quality"]["skipped"] -= 1
    with pytest.raises(ValueError, match="跳过整个八月"):
        verify.frozen(aug, sep)


def test_elapsed_does_not_validate_itself():
    report = published()
    verify.keyed(report["audit"]["metrics"])["elapsed"]["flagged"] = 1
    with pytest.raises(ValueError, match="时间戳重训豁免"):
        verify.check_report("demo", report)


def test_reference_is_compared_before_csv_is_accepted():
    report = published()
    report["overview"]["patterns"][0]["name"] += "?"
    with pytest.raises(ValueError, match="patterns.csv"):
        verify.tables(verify.ROOT / "results" / "demo", report)


def test_duplicate_review_case_is_rejected():
    with pytest.raises(ValueError, match="case 重复"):
        verify.keyed([{"case": "R0001"}, {"case": "R0001"}], "case")


def test_review_key_is_required_unless_explicitly_omitted(tmp_path):
    report = {"review": {"days": ["2025-08-13"], "total": 2}}
    selected = {
        "context": [{"date": "2025-08-13", "id": "1"}],
        "base": [
            {"date": "2025-08-13", "id": "1"},
            {"date": "2025-08-13", "id": "2"},
            {"date": "2025-08-14", "id": "3"},
        ],
        "elapsed": [{"date": "2025-08-13", "id": "4"}],
    }
    with pytest.raises(FileNotFoundError):
        verify.check_blind(tmp_path, report, selected)
    verify.check_blind(tmp_path, report, selected, without_review_key=True)
    report["review"]["total"] += 1
    with pytest.raises(ValueError, match="盲评去重总数"):
        verify.check_blind(tmp_path, report, selected, without_review_key=True)


def test_public_results_require_explicit_output(capsys):
    with pytest.raises(SystemExit) as exit_info:
        verify.main(["--without-review-key"])
    assert exit_info.value.code == 2
    assert "需要同时提供 --output" in capsys.readouterr().err


def test_public_results_explain_limited_scope(monkeypatch, capsys):
    def check(*args, without_review_key):
        assert without_review_key
        return 11730

    monkeypatch.setattr(verify, "check_local", check)
    assert verify.main(["--without-review-key", "--mode", "demo", "--output", "output"]) == 0
    out = capsys.readouterr().out
    assert "核验范围受限" in out and "未核验匿名编号" in out
    assert "盲评并集总数" in out and "配额与复核材料" not in out


def day():
    # A permutation fixture for the verifier, unrelated to any research observations.
    rows = []
    for i, destination in enumerate(("A", "A", "B", "B"), 1):
        row = {"a": "A", "b": destination}
        for method in verify.METHODS:
            row[f"rank_{method}"] = str(i)
            row[f"score_{method}"] = str(1 - i / 10)
        row["rank_balanced"] = str((1, 3, 2, 4)[i - 1])
        rows.append(row)
    return rows


def test_interleaving_rounds_half_up_without_reordering_the_model():
    rows = day()
    picks = verify.verify_day(rows, 2)
    assert picks["balanced"] == [rows[0], rows[2]]
    assert picks["context"] == rows[:2]


def test_matched_comparison_selects_by_each_rankers_own_scores():
    rows = day()
    for i, r in enumerate(rows):
        r["rank_base"] = str(4 - i)
        r["score_base"] = str(i / 10)
    controls = {}
    verify.verify_day(rows, 2, controls)
    assert set(controls) == verify.RANKERS
    assert controls["context"] == [rows[0], rows[2]]
    assert controls["base"] == [rows[3], rows[1]]


@pytest.mark.parametrize(
    ("field", "i", "j", "message"),
    [
        ("rank_balanced", 0, 2, "配额前缀"),
        ("rank_balanced", 0, 1, "组内相对次序"),
        ("score_balanced", 2, 3, "改变了原始分数"),
        ("score_base", 2, 3, "日排名与分数矛盾"),
    ],
)
def test_swaps_detected_even_below_daily_cutoff(field, i, j, message):
    rows = day()
    rows[i][field], rows[j][field] = rows[j][field], rows[i][field]
    with pytest.raises(ValueError, match=message):
        verify.verify_day(rows, 1)


def test_rank_needs_to_be_a_permutation():
    rows = day()
    rows[-1]["rank_random"] = "3"
    with pytest.raises(ValueError, match="缺失或重复"):
        verify.verify_day(rows, 2)


def test_invalid_result_returns_nonzero(monkeypatch, capsys):
    reference = published()
    reference["coverage"][-1]["same"] += 1
    load = verify.read_json
    monkeypatch.setattr(
        verify, "read_json", lambda p: reference if p.name == "report.json" else load(p)
    )
    assert verify.main(["--mode", "demo"]) == 1
    assert "核验失败" in capsys.readouterr().err

import json

import pytest

from biketriplab.export import import_blind, safe_cell, tally

POOL = [
    {"case": "R0001", "methods": ["iqr", "context"], "day": "2025-08-13"},
    {"case": "R0002", "methods": ["iqr"], "day": "2025-08-17"},
]


def test_tally_only_reveals_after_last_review():
    assert tally(POOL, {"R0001": "review"})["metrics"] == []
    group = tally(POOL, {"R0001": "review", "R0002": "unclear"})
    assert group["complete"] and group["answered"] == 2
    assert {g["method"]: g["support"] for g in group["metrics"]} == {"iqr": 0.5, "context": 1}
    with pytest.raises(ValueError):
        tally(POOL, {"UNKNOWN": "review"})
    with pytest.raises(ValueError):
        tally(POOL, {"R0001": "other"})


def test_csv_missing_note_and_repeat(tmp_path):
    file = tmp_path / "file.csv"
    key = tmp_path / "key.json"
    key.write_text(json.dumps(POOL), encoding="utf-8")
    header = "case,judgement,note\n"
    first = "R0001,值得复核,测试理由\n"
    file.write_text(header + first + first, encoding="utf-8")
    with pytest.raises(ValueError, match="重复"):
        import_blind(key, file)
    file.write_text(header + "R0002,证据不足,\n", encoding="utf-8-sig")
    with pytest.raises(ValueError, match="理由"):
        import_blind(key, file)
    file.write_text(header + first + "R0002,可合理解释,测试理由\n", encoding="utf-8")
    assert import_blind(key, file)["complete"]


@pytest.mark.parametrize("cell", ["=1", " +2", "-1", "\tvalue", "\rtest", " @text", "＝test"])
def test_csv_text_neutralization(cell):
    assert safe_cell(cell) == "'" + cell
    assert safe_cell(-2) == -2 and safe_cell("001") == "001"

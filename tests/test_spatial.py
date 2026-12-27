import numpy as np
import pandas as pd
import pytest

from biketriplab.spatial import great_circle, positions, spatial_report, station_table


def test_coordinate_integrity_and_distance():
    table = station_table()
    assert len(table) == 457 and table.loc["001", "Nimi"] == "Kaivopuisto"
    assert great_circle(25, 60, 25, 60) == 0
    assert great_circle(0, 0, 1, 0) == pytest.approx(111195, abs=1)
    assert great_circle(0, 0, 1, 0) == great_circle(1, 0, 0, 0)


def test_name_and_identifier_are_both_required():
    table = station_table()
    df = pd.DataFrame(
        dict(
            a=["001", "1", "001", "001"],
            b=["041", "041", "041", "001"],
            origin=["Kaivopuisto", "Kaivopuisto", "changed", "Kaivopuisto"],
            destination=["Ympyrätalo", "Ympyrätalo", "Ympyrätalo", "Kaivopuisto"],
            meters=[100, 100, 100, 100],
            same=[False, False, False, True],
        )
    )
    _, _, d = positions(df, table)
    assert d[0] > 1000 and np.isnan(d[1:3]).all() and d[3] == 0
    result = spatial_report(df, {"balanced": np.arange(1, 5)}, 2)
    assert result["eligible"] == 1 and result["matched"] == 2
    assert result["counts"][1]["gap_200"] == 1
    assert len(result["links"]) == 1 and result["links"][0][:4] == ["001", "041", 1, 1]
    assert sum(n[4] for n in result["nodes"]) == 4

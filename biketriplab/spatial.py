"""External station-coordinate audit, performed strictly after scoring official trips.

The station item was last modified in April 2021. Even a perfect identifier
and name match does not exclude relocation or changes of odometer semantics.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .sources import RES, verify

STATIONS = RES / "hsl-stations.csv"
STATION_META = {
    "provider": "Helsinki Region Transport (HSL)",
    "item": "726277c507ef4914b0aec3cbcfcbfafc",
    "item_modified": "2021-04-23",
    "retrieved": "2026-12-27",
    "url": "https://opendata.arcgis.com/datasets/726277c507ef4914b0aec3cbcfcbfafc_0.csv",
    "catalog": "https://avoindata.suomi.fi/data/api/3/action/package_show?id=hsl-n-kaupunkipyoraasemat",
    "license": "https://creativecommons.org/licenses/by/4.0/",
    "size": 75944,
    "sha256": "3ce4f8db140d1132fb73a08da33b12f7e6740d231b4515792ca858df3ea48e1f",
}
RAD_M = 6_371_008.8


def great_circle(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    h = np.sin((lat1 - lat2) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon1 - lon2) / 2) ** 2
    return 2 * RAD_M * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


def station_table():
    verify(STATIONS, STATION_META)
    return pd.read_csv(STATIONS, dtype={"ID": str}, keep_default_na=False).set_index(
        "ID", verify_integrity=True
    )


def positions(df, table):
    # IDs must match exactly, including leading zeroes. A reused ID alone is insufficient.
    def match(c, label):
        codes = df[c].astype(str)
        names = codes.map(table.Nimi)
        return table.index.get_indexer(codes), names.eq(df[label].astype(str)).to_numpy()

    a, left = match("a", "origin")
    b, right = match("b", "destination")
    valid = (a >= 0) & (b >= 0) & left & right
    x = table.x.to_numpy()
    y = table.y.to_numpy()
    distance = np.full(len(df), np.nan)
    i, j = a[valid], b[valid]
    distance[valid] = great_circle(x[i], y[i], x[j], y[j])
    return a, b, distance


def spatial_report(df, ranks, daily):
    table = station_table()
    a, b, straight = positions(df, table)
    matched = np.isfinite(straight)
    eligible = matched & ~df.same.to_numpy()
    gap = straight - df.meters.to_numpy()
    fractional = df.meters.to_numpy() < 0.8 * straight
    counts = []
    for method, rank in {"all": np.ones(len(df), dtype=int), **ranks}.items():
        picked = rank <= daily
        valid = picked & eligible
        counts.append(
            dict(
                method=method,
                n=int(picked.sum()),
                matched=int((picked & matched).sum()),
                eligible=int(valid.sum()),
                **{f"gap_{x}": int((valid & fractional & (gap > x)).sum()) for x in (100, 200, 500)},
            )
        )
    # Map node area reflects endpoint count for matched journeys.
    volume = np.bincount(np.concatenate([a[matched], b[matched]]), minlength=len(table))
    nodes = [
        [code, row.Nimi, round(float(row.x), 6), round(float(row.y), 6), int(volume[i])]
        for i, (code, row) in enumerate(table.iterrows())
        if volume[i] > 0
    ]
    subset = np.flatnonzero(eligible)
    flow = pd.DataFrame(
        {
            "i": a[subset],
            "j": b[subset],
            "d": straight[subset],
            "candidate": ranks["balanced"][subset] <= daily,
        }
    )
    edges = (
        flow.groupby(["i", "j"])
        .agg(n=("d", "size"), picks=("candidate", "sum"), meters=("d", "first"))
        .reset_index()
        .sort_values(["n", "i", "j"], ascending=[False, True, True])
    )
    links = [
        [
            table.index[int(row.i)],
            table.index[int(row.j)],
            int(row.n),
            int(row.picks),
            round(row.meters),
        ]
        for row in edges.head(40).itertuples()
    ]
    return dict(
        source=STATION_META,
        nodes=nodes,
        links=links,
        counts=counts,
        matched=int(matched.sum()),
        eligible=int(eligible.sum()),
        stations=len(table),
        route_count=len(edges),
    )

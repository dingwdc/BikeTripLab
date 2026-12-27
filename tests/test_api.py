"""Exercise the HTTP contract end to end, only in a private temporary folder."""

import csv
import io
import json
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from biketriplab.api import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app = create_app(home=tmp_path, auto_demo=False, web=None)
    with TestClient(app) as web:
        yield web


def complete(client, run_id):
    path = "/api/runs/" + run_id
    deadline = time.monotonic() + 70
    while time.monotonic() < deadline:
        info = client.get(path).json()
        if info["state"] in ("ready", "failed"):
            return info
        assert info["state"] in ("running", "queued")
        time.sleep(0.1)
    raise TimeoutError("Local analysis did not finish")


def template(client):
    return client.get("/api/template.csv").content


def upload(client, buf, name="文件.csv"):
    r = client.post("/api/uploads", files={"file": (name, buf, "text/csv")})
    assert r.status_code == 200, r.text
    obj = r.json()
    return dict(
        kind="upload",
        mapping=obj["mapping"],
        upload=obj["id"],
        timezone="Europe/Helsinki",
        daily=2,
        clusters=3,
        trees=16,
    )


def test_health_bounds_and_origin(client):
    assert client.get("/api/health").json()["database"] == "sqlite"
    assert client.get("/api/health").headers["cache-control"] == "no-store"
    assert client.get("/api/health", headers={"host": "other.invalid"}).status_code == 403
    assert (
        client.post("/api/runs", json={}, headers={"origin": "https://other.invalid"}).status_code
        == 403
    )
    assert client.get("/api/runs/dummy").status_code == 404
    for args in (
        {"kind": "upload"},
        {"daily": -1},
        {"clusters": 2},
        {"kind": "custom"},
        {"unknown": "name"},
    ):
        assert client.post("/api/runs", json=args).status_code == 422
    for name, buf in (("a.txt", b"no"), ("a.csv", b"\0binary"), ("a.csv", b"a,b,c\n")):
        assert client.post("/api/uploads", files={"file": (name, buf)}).status_code == 422
    assert client.get("/api/runs").json() == []


def test_upload_derived_and_repeat(client):
    blob = template(client)
    assert len(list(csv.DictReader(io.StringIO(blob.decode("utf-8-sig"))))) == 400
    spec = upload(client, blob)
    spec["mapping"]["seconds"] = ""
    repeat = upload(client, blob, name="alternate.csv")
    assert repeat["upload"] == spec["upload"]
    first = client.post("/api/runs", json=spec).json()
    assert first["created"]
    second = client.post("/api/runs", json=spec).json()
    assert not second["created"] and first["id"] == second["id"]
    path = "/api/runs/" + first["id"]
    info = complete(client, first["id"])
    assert info["state"] == "ready", info["message"]
    report = info["report"]
    assert report["audit"]["clock_total"] == 0 and report["audit"]["clock_flags"] is None
    assert "spatial" not in report
    assert all(m["rate"] is None and m["method"] != "elapsed" for m in report["audit"]["metrics"])
    assert all(row["delta"] is None for row in client.get(path + "/trips").json()["items"])
    assert client.get(path + "/review").json()["item"]["delta"] is None
    assert client.get(path + "/trips?method=other").status_code == 422
    assert client.get(path + "/trips?size=1000").status_code == 422
    assert client.get(path + "/trips?q=%25").json()["total"] == 0
    assert (
        client.get(path + "/trips?only=false").json()["total"]
        == report["quality"]["splits"]["test"]["count"]
    )
    assert client.get(path + "/trips?only=false&size=2").json()["items"][0]["rank_balanced"] == 1
    assert client.get(path + "/report.zip").status_code == 200


def test_interrupted_or_invalid_import_can_be_retried(client):
    blob = b"\r\n".join(template(client).splitlines()[:5])
    spec = upload(client, blob)
    item = client.post("/api/runs", json=spec).json()
    info = complete(client, item["id"])
    assert info["state"] == "failed" and "80" in info["message"]
    for route in ("trips", "review", "report.zip", "issues.csv", "trips.csv"):
        assert client.get(f"/api/runs/{item['id']}/{route}").status_code == 409
    retry = client.post("/api/runs", json=spec).json()
    assert retry["id"] == item["id"] and retry["created"]


def test_demo_regression_and_blind_review(client):
    created = client.post("/api/runs", json={"kind": "demo"}).json()
    path = "/api/runs/" + created["id"]
    info = complete(client, created["id"])
    assert info["state"] == "ready", info["message"]
    r = info["report"]
    assert r["quality"]["splits"]["test"]["count"] == 11730
    assert r["minimum"] == 20 and r["cluster_grid"]["k"] == 4
    assert sum(r["audit"]["daily_total"]) == 11730
    assert len(r["audit"]["daily_same"]) == len(r["audit"]["daily_median_seconds"]) == 31
    assert sum(p["n"] for p in r["overview"]["patterns"]) == 11730
    assert sum(p["picks"] for p in r["overview"]["patterns"]) == 1550
    assert next(c["max_diff"] for c in r["coverage"] if c["method"] == "balanced") <= 0.5000001
    assert {m["method"]: m["flagged"] for m in r["audit"]["metrics"]}["elapsed"] is None
    assert client.get(path + "/trips").json()["total"] == 1550
    assert client.get(path + "/trips?date=2025-08-13").json()["total"] == 50
    assert client.get(path + "/trips?date=2025-09-13").json()["total"] == 0
    header = client.get(path + "/trips.csv?date=2025-09-13").content.decode("utf-8-sig").splitlines()
    assert len(header) == 1 and "rank_balanced" in header[0]
    assert (
        client.get(path + "/trips?same=false&only=false").json()["total"]
        == 11730 - r["overview"]["same"]
    )
    assert client.get(path + "/trips?same=true&only=false").json()["total"] == r["overview"]["same"]
    text = client.get(path + "/trips.csv?date=2025-08-13&size=2").content.decode("utf-8-sig")
    assert len(list(csv.DictReader(io.StringIO(text)))) == 50
    issues = client.get(path + "/issues.csv").content.decode("utf-8-sig")
    assert len(list(csv.DictReader(io.StringIO(issues)))) == 971
    blind = client.get(path + "/review").json()
    assert blind["summary"]["answered"] == 0 and not blind["summary"]["metrics"]
    assert not ({"id", "methods", "source", "rank_base", "score_context"} & set(blind["item"]))
    case = blind["item"]["case"]
    assert (
        client.put(path + "/review/" + case, json={"judgement": "review", "note": "  "}).status_code
        == 422
    )
    assert (
        client.put(path + "/review/" + case, json={"judgement": "unclear", "note": "=test"}).json()[
            "answered"
        ]
        == 1
    )
    assert client.get(path + "/review").json()["item"]["case"] != case
    assert client.get(path + "/review?case=" + case).json()["item"]["note"] == "=test"
    sheet = client.get(path + "/review.csv").content.decode("utf-8-sig")
    assert "score_" not in sheet and "rank_" not in sheet and "'=test" in sheet
    with zipfile.ZipFile(io.BytesIO(client.get(path + "/report.zip").content)) as z:
        assert {"patterns.csv", "coverage.csv", "methods.csv", "report.json", "README.txt"}.issubset(
            z.namelist()
        )
        assert not any("key" in path for path in z.namelist())
        report = json.loads(z.read("report.json"))
        assert report["review"]["answered"] == 1 and not report["review"]["metrics"]
        assert "City Bike Finland" in z.read("README.txt").decode()

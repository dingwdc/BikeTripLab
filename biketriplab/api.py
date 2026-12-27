"""Same-origin local Web API. Use a single server process to own the analysis queue."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse
from uuid import uuid4

import sqlalchemy as sa
from fastapi import FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import __version__
from . import storage as db
from .analysis import Options
from .clean import ALIASES, REQUIRED, inspect
from .context import LEVELS
from .export import BLIND_FIELDS, CHOICES, csv_text, dump_json, safe_cell
from .service import Service
from .sources import DEMO, sha256

WEB = Path(__file__).resolve().parent.parent / "frontend" / "dist"
MAX_BYTES = 96 * 1024**2
Short = Annotated[str, Field(max_length=120)]
Method = Literal["balanced", "base", "context", "iqr"]


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["demo", "full", "september", "upload"] = "demo"
    upload: str | None = Field(None, pattern="^[a-f0-9]{32}$")
    mapping: dict[str, Short] = {}
    distance_unit: Literal["m", "km"] = "m"
    duration_unit: Literal["s", "min"] = "s"
    timezone: str = Field("Asia/Shanghai", min_length=1, max_length=64)
    daily: int = Field(50, ge=1, le=200)
    trees: int = Field(128, ge=16, le=300)
    minimum: Literal[0, 10, 20, 30] = 0
    width: Literal[2, 3, 4, 6, 8, 12] = 4
    clusters: Literal[0, 3, 4, 5, 6, 7, 8] = 0
    seed: int = Field(2027, ge=0, le=2147483644)
    extended: bool = True

    @model_validator(mode="after")
    def check_fields(self):
        if self.kind == "upload":
            cols = {k: v for k, v in self.mapping.items() if v}
            if not self.upload or not REQUIRED.issubset(cols) or not set(cols).issubset(ALIASES):
                raise ValueError("请上传文件并选择五项必需字段。")
            if len(set(cols.values())) != len(cols):
                raise ValueError("不同字段不能使用同一列。")
        return self


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Method = "balanced"
    date: str = Field("", pattern="^([0-9]{4}-[0-9]{2}-[0-9]{2})?$")
    cluster: int | None = Field(None, ge=0, le=7)
    q: Short = ""
    level: int | None = Field(None, ge=0, le=4)
    reason: Short = ""
    same: bool | None = None
    hour: int | None = Field(None, ge=0, le=23)
    weekday: int | None = Field(None, ge=0, le=6)
    origin: Short = ""
    destination: Short = ""
    only: bool = True
    page: int = Field(1, ge=1, le=1_000_000)
    size: int = Field(12, ge=1, le=100)


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    judgement: Literal["review", "explain", "unclear"]
    note: str = Field(min_length=1, max_length=400)


def attach(name: str):
    return {"Content-Disposition": f'attachment; filename="{name}"'}


def _csv(rows, fields):
    """Stream result pages without loading an entire month into RAM."""
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    yield "\ufeff"
    writer.writerow(fields)
    for row in rows:
        writer.writerow([safe_cell(row[key]) for key in fields])
        if stream.tell() > 65536:
            yield stream.getvalue()
            stream.seek(0)
            stream.truncate()
    if stream.tell():
        yield stream.getvalue()


def review_record(row):
    answer = dict(row)
    answer["level_name"] = LEVELS[answer["level"]]
    return answer


def review_query(run_id):
    t, r = db.trips, db.reviews
    return (
        sa.select(
            r.c.case,
            r.c.judgement,
            r.c.note,
            *(
                t.c[k]
                for k in [
                    "start",
                    "end",
                    "a",
                    "b",
                    "origin",
                    "destination",
                    "meters",
                    "seconds",
                    "speed",
                    "delta",
                    "level",
                    "n",
                    "lower",
                    "median",
                    "upper",
                    "same",
                ]
            ),
        )
        .select_from(r.join(t, sa.and_(r.c.run_id == t.c.run_id, r.c.trip_id == t.c.id)))
        .where(r.c.run_id == run_id)
        .order_by(r.c.case)
    )


def create_app(home=None, url=None, auto_demo=True, web=WEB):
    @asynccontextmanager
    async def lifespan(app):
        service = Service(home, url)
        app.state.service = service
        db.mark_interrupted(service.engine)
        if auto_demo:
            with service.engine.connect() as c:
                ready = c.scalar(
                    sa.select(sa.func.count()).select_from(db.runs).where(db.runs.c.state == "ready")
                )
            if not ready:
                service.create("demo")
        try:
            yield
        finally:
            service.close()

    app = FastAPI(
        title="BikeTripLab", version=__version__, lifespan=lifespan, redoc_url=None, docs_url=None
    )

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # Reject cross-site form submissions and DNS rebinding. Docker maps to loopback.
        host = request.url.hostname
        if host not in {"127.0.0.1", "localhost", "::1", "testserver"}:
            return JSONResponse(status_code=403, content={"detail": "该服务仅允许本机访问。"})
        if request.method not in ("GET", "OPTIONS", "HEAD"):
            origin = request.headers.get("origin")
            if origin and urlparse(origin).netloc.lower() != request.headers.get("host", "").lower():
                return JSONResponse(status_code=403, content={"detail": "请求来源不匹配。"})
            try:
                length = int(request.headers.get("content-length", "0"))
            except ValueError:
                length = MAX_BYTES + 200000
            if length > MAX_BYTES + 131072:
                return JSONResponse(
                    status_code=413, content={"detail": "请求过大，CSV 上限为 96 MiB。"}
                )
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def get(run_id, require=True):
        with app.state.service.engine.connect() as c:
            info = db.run_info(c, run_id)
        if info is None:
            raise HTTPException(404, "未找到分析批次。")
        if require and info["state"] != "ready":
            raise HTTPException(409, "该批次尚未完成。")
        return dict(info)

    @app.get("/api/health")
    def health():
        engine = app.state.service.engine
        with engine.connect() as c:
            c.execute(sa.text("SELECT 1"))
        return {"status": "ok", "version": __version__, "database": engine.dialect.name}

    @app.get("/api/runs")
    def list_runs():
        with app.state.service.engine.connect() as c:
            data = (
                c.execute(
                    sa.select(
                        *(
                            db.runs.c[k]
                            for k in (
                                "id",
                                "name",
                                "kind",
                                "created",
                                "state",
                                "message",
                                "progress",
                                "config",
                            )
                        )
                    ).order_by(db.runs.c.created.desc())
                )
                .mappings()
                .all()
            )
            return list(map(dict, data))

    @app.post("/api/uploads")
    def upload(file: UploadFile):
        service = app.state.service
        name = re.split(r"[\\/]", file.filename or "")[-1]
        if not name.lower().endswith(".csv") or len(name) > 140 or any(ord(x) < 32 for x in name):
            raise HTTPException(422, "请选择名称不超过 140 个字符的 CSV 文件。")
        uid = uuid4().hex
        path = service.uploads / (uid + ".csv")
        total = 0
        try:
            with path.open("xb") as out:
                while chunk := file.file.read(512 * 1024):
                    if b"\0" in chunk:
                        raise HTTPException(422, "请使用文本 CSV 文件，支持 UTF-8 或 GB18030。")
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise HTTPException(413, "单个 CSV 不得超过 96 MiB。")
                    out.write(chunk)
            meta = inspect(path)
            digest = sha256(path)
            with service.engine.begin() as c:
                existing = (
                    c.execute(sa.select(db.uploads).where(db.uploads.c.digest == digest))
                    .mappings()
                    .first()
                )
                if existing and (service.uploads / (existing["id"] + ".csv")).exists():
                    path.unlink(missing_ok=True)
                    uid = existing["id"]
                    name = existing["filename"]
                else:
                    c.execute(
                        db.uploads.insert().values(
                            id=uid, filename=name, digest=digest, size=total, created=db.now()
                        )
                    )
            return dict(id=uid, name=name, size=total, sha256=digest, **meta)
        except ValueError as e:
            path.unlink(missing_ok=True)
            raise HTTPException(422, str(e)) from e
        except Exception:
            path.unlink(missing_ok=True)
            raise
        finally:
            file.file.close()

    @app.get("/api/template.csv")
    def template():
        import gzip

        with gzip.open(DEMO, "rt", encoding="utf-8", newline="") as fp:
            reader = csv.DictReader(fp)
            fields = [name for name in reader.fieldnames if not name.startswith("_")]
            rows = [r for _, r in zip(range(400), reader, strict=False)]
        return Response(
            csv_text(rows, fields), media_type="text/csv", headers=attach("hsl-example-400.csv")
        )

    @app.post("/api/runs")
    def submit(job: Job):
        values = job.model_dump()
        custom = {
            key: values.pop(key)
            for key in ("upload", "mapping", "distance_unit", "duration_unit", "timezone")
        }
        values.pop("kind")
        try:
            run_id, created = app.state.service.create(
                job.kind, Options(**values), custom if job.kind == "upload" else {}
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return dict(id=run_id, created=created)

    @app.get("/api/runs/{run_id}")
    def status(run_id: str):
        info = get(run_id, False)
        if info["state"] == "ready":
            with app.state.service.engine.connect() as c:
                info["report"]["review"] = db.review_summary(c, run_id)
        return info

    def selection(run_id, filters, report):
        params = filters.model_dump(exclude={"only", "page", "size"})
        limit = report["options"]["daily"] if filters.only else None
        return db.list_query(run_id, day_limit=limit, **params)

    @app.get("/api/runs/{run_id}/trips")
    def search(run_id: str, filters: Annotated[Filters, Query()]):
        report = get(run_id)["report"]
        query = selection(run_id, filters, report)
        # Each completed batch is immutable. Avoid scanning the full index on every page.
        n = None
        if not any(
            v is not None and v != ""
            for v in filters.model_dump(exclude={"only", "method", "page", "size", "date"}).values()
        ):
            audit = report["audit"]
            totals = audit["daily_total"]
            if filters.date:
                totals = [n for d, n in zip(audit["days"], totals, strict=True) if d == filters.date]
            n = sum(min(v, report["options"]["daily"]) if filters.only else v for v in totals)
        with app.state.service.engine.connect() as c:
            if n is None:
                n = c.scalar(
                    query.order_by(None).with_only_columns(sa.func.count(), maintain_column_froms=True)
                )
            data = (
                c.execute(query.limit(filters.size).offset((filters.page - 1) * filters.size))
                .mappings()
                .all()
            )
        return {"total": n, "items": list(map(dict, data))}

    @app.get("/api/runs/{run_id}/trips.csv")
    def download(run_id: str, filters: Annotated[Filters, Query()]):
        q = selection(run_id, filters, get(run_id)["report"])

        def stream():
            with app.state.service.engine.connect() as c:
                yield from _csv(
                    c.execution_options(yield_per=1000).execute(q).mappings(), db.trips.c.keys()
                )

        return StreamingResponse(
            stream(), media_type="text/csv", headers=attach(f"trips-{run_id[:8]}.csv")
        )

    @app.get("/api/runs/{run_id}/issues.csv")
    def quality_issues(run_id: str):
        get(run_id)

        def stream():
            with app.state.service.engine.connect() as c:
                q = (
                    sa.select(db.issues.c.source, db.issues.c.line, db.issues.c.reasons)
                    .where(db.issues.c.run_id == run_id)
                    .order_by(db.issues.c.source, db.issues.c.line)
                )
                yield from _csv(
                    c.execution_options(yield_per=1000).execute(q).mappings(),
                    ["source", "line", "reasons"],
                )

        return StreamingResponse(stream(), media_type="text/csv", headers=attach("quality-issues.csv"))

    @app.get("/api/runs/{run_id}/review")
    def review(run_id: str, case: str = Query("", max_length=12)):
        get(run_id)
        with app.state.service.engine.connect() as c:
            q = review_query(run_id)
            summary = db.review_summary(c, run_id)
            if case:
                q = q.where(db.reviews.c.case == case)
            elif not summary["complete"]:
                q = q.where(db.reviews.c.judgement.is_(None))
            item = c.execute(q.limit(1)).mappings().one_or_none()
            if item is None:
                raise HTTPException(404, "无此复核编号。")
            return dict(summary=summary, item=review_record(item))

    @app.put("/api/runs/{run_id}/review/{case}")
    def answer(run_id: str, case: str, body: Answer):
        get(run_id)
        if not body.note.strip():
            raise HTTPException(422, "请写明判断依据。")
        table = db.reviews
        with app.state.service.engine.begin() as c:
            row = c.execute(
                table.update()
                .where(table.c.run_id == run_id, table.c.case == case)
                .values(judgement=body.judgement, note=body.note.strip(), updated=db.now())
            )
            if not row.rowcount:
                raise HTTPException(404, "无此复核编号。")
            return db.review_summary(c, run_id)

    @app.get("/api/runs/{run_id}/review.csv")
    def review_export(run_id: str):
        get(run_id)
        with app.state.service.engine.connect() as c:
            rows = c.execute(review_query(run_id)).mappings()
            data = csv_text(
                (
                    dict(row, level=LEVELS[row["level"]], judgement=CHOICES.get(row["judgement"], ""))
                    for row in rows
                ),
                BLIND_FIELDS,
            )
        return Response(data, media_type="text/csv", headers=attach("review.csv"))

    @app.get("/api/runs/{run_id}/report.zip")
    def report(run_id: str):
        r = status(run_id)
        if r["state"] != "ready":
            raise HTTPException(409, "该批次尚未完成。")
        rep = r["report"]
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("report.json", dump_json(rep))
            z.writestr(
                "methods.csv",
                csv_text(
                    [
                        {k: v for k, v in row.items() if k not in ["day_hits", "threshold_counts"]}
                        for row in rep["audit"]["metrics"]
                    ]
                ),
            )
            z.writestr("coverage.csv", csv_text(rep["coverage"]))
            if "spatial" in rep:
                z.writestr("spatial.csv", csv_text(rep["spatial"]["counts"]))
            z.writestr(
                "patterns.csv",
                csv_text(
                    [{k: v for k, v in p.items() if k != "hours"} for p in rep["overview"]["patterns"]]
                ),
            )
            z.writestr(
                "sources.csv",
                csv_text(
                    [
                        {k: v for k, v in v.items() if k not in ["mapping", "reasons"]} | v["reasons"]
                        for v in rep["quality"]["files"]
                    ]
                ),
            )
            z.writestr(
                "README.txt",
                "BikeTripLab 统计报告\n所选名单仅供复核，时长差异不是违规标签。\n"
                + (
                    "© City Bike Finland (trips) and HSL (stations), retrieved 2026-12-27. https://www.hsl.fi/en/hsl/open-data\n"
                    "CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ . Filtered, aggregated and ranked.\n"
                    if r["kind"] != "upload"
                    else "本地导入数据，分享前请核对授权。\n"
                ),
            )
        return Response(
            stream.getvalue(),
            media_type="application/zip",
            headers=attach(f"biketriplab-{run_id[:8]}.zip"),
        )

    if web and (Path(web) / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web, html=True), name="front")
    return app


app = create_app()

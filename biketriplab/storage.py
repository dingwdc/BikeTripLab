"""Local SQL storage. A run becomes visible only after all its rows have committed."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime

import numpy as np
import sqlalchemy as sa
from sqlalchemy import Column as C
from sqlalchemy import ForeignKey, Index, Integer, String, Text

from .analysis import Experiment
from .export import enrich, tally

metadata = sa.MetaData()
runs = sa.Table(
    "runs",
    metadata,
    C("id", String(32), primary_key=True),
    C("fingerprint", String(64), unique=True, nullable=False),
    C("name", String(150), nullable=False),
    C("kind", String(16), nullable=False),
    C("state", String(16), nullable=False),
    C("progress", Integer, nullable=False),
    C("message", String(512), nullable=False),
    C("created", String(40), nullable=False),
    C("report", sa.JSON(none_as_null=True)),
    C("config", sa.JSON, nullable=False),
    mysql_charset="utf8mb4",
)
uploads = sa.Table(
    "uploads",
    metadata,
    C("id", String(32), primary_key=True),
    C("filename", String(150), nullable=False),
    C("digest", String(64), nullable=False),
    C("size", Integer, nullable=False),
    C("created", String(40), nullable=False),
    mysql_charset="utf8mb4",
)


def owner():
    return C("run_id", String(32), ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)


def number(name, required=True):
    return C(name, sa.Double(), nullable=not required)


trips = sa.Table(
    "trips",
    metadata,
    owner(),
    C("id", Integer, primary_key=True, autoincrement=False),
    C("source", String(150)),
    C("line", Integer),
    C("date", String(10), nullable=False),
    C("start", String(40)),
    C("end", String(40)),
    C("a", String(64)),
    C("b", String(64)),
    C("origin", String(120)),
    C("destination", String(120)),
    number("meters"),
    number("seconds"),
    number("speed"),
    number("delta", False),
    C("same", sa.Boolean),
    C("hour", Integer),
    C("weekday", Integer),
    C("cluster", Integer),
    C("level", Integer),
    C("n", Integer),
    number("lower", False),
    number("upper", False),
    number("median", False),
    number("p_time"),
    number("p_speed"),
    number("ratio"),
    C("reason", String(48)),
    number("score_iqr"),
    number("score_base"),
    number("score_context"),
    C("rank_iqr", Integer),
    C("rank_base", Integer),
    C("rank_context", Integer),
    C("rank_balanced", Integer),
    Index("ix_day_priority", "run_id", "date", "rank_balanced"),
    Index("ix_priority", "run_id", "rank_balanced", "date"),
    Index("ix_pattern", "run_id", "cluster", "rank_balanced"),
    Index("ix_from_to", "run_id", "a", "b"),
    Index("ix_context", "run_id", "rank_context", "date"),
    Index("ix_base", "run_id", "rank_base", "date"),
    Index("ix_iqr", "run_id", "rank_iqr", "date"),
    mysql_charset="utf8mb4",
)
issues = sa.Table(
    "issues",
    metadata,
    owner(),
    C("source", String(150), primary_key=True),
    C("line", Integer, primary_key=True, autoincrement=False),
    C("reasons", String(175), nullable=False),
    mysql_charset="utf8mb4",
)
reviews = sa.Table(
    "reviews",
    metadata,
    owner(),
    C("case", String(12), primary_key=True),
    C("trip_id", Integer, nullable=False),
    C("day", String(10), nullable=False),
    C("methods", sa.JSON, nullable=False),
    C("judgement", String(16)),
    C("note", Text),
    C("updated", String(40)),
    sa.ForeignKeyConstraint(["run_id", "trip_id"], ["trips.run_id", "trips.id"], ondelete="CASCADE"),
    mysql_charset="utf8mb4",
)
DISPLAY_METHODS = ("balanced", "context", "base", "iqr")


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def connect(url: str):
    opts = dict(
        pool_pre_ping=True,
        json_serializer=lambda value: json.dumps(
            value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ),
    )
    if url.startswith("sqlite"):
        opts["connect_args"] = {"check_same_thread": False, "timeout": 60}
        if ":memory:" in url:
            opts["poolclass"] = sa.pool.StaticPool
    engine = sa.create_engine(url, **opts)
    if engine.dialect.name == "sqlite":

        @sa.event.listens_for(engine, "connect")
        def tune(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=60000")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")

    return engine


def create_schema(engine):
    metadata.create_all(engine)


def mark_interrupted(engine):
    with engine.begin() as c:
        c.execute(
            runs.update()
            .where(runs.c.state.in_(["queued", "running"]))
            .values(state="failed", message="上一次任务因服务中断未完成，可重新运行。")
        )


def update(engine, run_id, **values):
    with engine.begin() as c:
        c.execute(runs.update().where(runs.c.id == run_id).values(**values))


def _blocks(data, n=2000):
    for start in range(0, len(data), n):
        yield data.iloc[start : start + n]


def trip_blocks(ex: Experiment, run_id: str) -> Iterator[list[dict]]:
    frame = ex.test.copy(deep=False)
    frame["id"] = np.arange(len(frame)) + 1
    frame["run_id"] = run_id
    for key in ("start", "end"):
        frame[key] = frame[key].dt.strftime("%Y-%m-%d %H:%M:%S%z")
    for name in DISPLAY_METHODS:
        frame["rank_" + name] = ex.ranks[name]
        if name != "balanced":
            frame["score_" + name] = ex.scores[name]
    for block in _blocks(frame):
        # SQL NULL distinguishes unavailable evidence from a numerical zero.
        yield block.astype(object).where(block.notna(), None).to_dict("records")


def store_result(engine, run_id: str, ex: Experiment):
    pool = enrich(ex)
    # Batch commits bound redo logs, RAM, and SQLite write lock duration.
    # A failed run stays inaccessible until cleanup or the next retry.
    with engine.begin() as c:
        for table in (reviews, issues, trips):
            c.execute(table.delete().where(table.c.run_id == run_id))
    n = 0
    for block in trip_blocks(ex, run_id):
        with engine.begin() as c:
            c.execute(trips.insert(), block)
            n += len(block)
            if n % 40000 == 0:
                c.execute(
                    runs.update()
                    .where(runs.c.id == run_id)
                    .values(progress=88 + int(9 * n / len(ex.test)))
                )
    with engine.begin() as c:
        for part in _blocks(ex.rejected):
            c.execute(issues.insert(), [dict(rec, run_id=run_id) for rec in part.to_dict("records")])
        c.execute(
            reviews.insert(),
            [
                dict(run_id=run_id, case=p["case"], trip_id=p["id"], methods=p["methods"], day=p["day"])
                for p in pool
            ],
        )
        c.execute(
            runs.update()
            .where(runs.c.id == run_id)
            .values(state="ready", report=ex.report, progress=100, message="分析完成")
        )


def run_info(c, run_id):
    return c.execute(sa.select(runs).where(runs.c.id == run_id)).mappings().one_or_none()


def review_summary(c, run_id):
    pool = c.execute(sa.select(reviews).where(reviews.c.run_id == run_id)).mappings().all()
    return tally(pool, {p["case"]: p["judgement"] or "" for p in pool})


def list_query(
    run_id,
    method="balanced",
    date="",
    cluster=None,
    q="",
    level=None,
    reason="",
    same=None,
    hour=None,
    weekday=None,
    day_limit=None,
    origin="",
    destination="",
):
    if method not in DISPLAY_METHODS:
        raise ValueError("不支持的排序方式。")
    rank = trips.c["rank_" + method]
    cond = [trips.c.run_id == run_id]
    if date:
        cond.append(trips.c.date == date)
    if origin:
        cond.append(trips.c.a == origin)
    if destination:
        cond.append(trips.c.b == destination)
    if reason:
        cond.append(trips.c.reason == reason)
    if q.strip():
        cond.append(
            sa.or_(
                *(
                    col.contains(q.strip(), autoescape=True)
                    for col in [trips.c.a, trips.c.b, trips.c.origin, trips.c.destination]
                )
            )
        )
    for column, value in [
        (trips.c.cluster, cluster),
        (trips.c.level, level),
        (trips.c.same, same),
        (trips.c.hour, hour),
        (trips.c.weekday, weekday),
    ]:
        if value is not None:
            cond.append(column == value)
    if day_limit is not None:
        cond.append(rank <= day_limit)
    return sa.select(trips).where(*cond).order_by(rank, trips.c.date, trips.c.id)

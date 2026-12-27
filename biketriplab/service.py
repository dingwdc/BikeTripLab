"""Single-process task queue, stable job identity and file ownership."""

import hashlib
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from threading import Lock
from time import perf_counter
from uuid import uuid4

import sqlalchemy as sa

from . import __version__
from . import storage as db
from .analysis import Options, run
from .clean import Input, load_dataset
from .sources import DEMO, MANIFEST, public_files, sha256


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class Service:
    def __init__(self, folder=None, url=None):
        self.folder = Path(folder or os.getenv("BIKETRIP_HOME", "runtime")).resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.uploads = self.folder / "uploads"
        self.uploads.mkdir(exist_ok=True)
        url = (
            url or os.getenv("DATABASE_URL") or "sqlite:///" + (self.folder / "lab.sqlite3").as_posix()
        )
        self.engine = db.connect(url)
        db.create_schema(self.engine)
        self.workers = ThreadPoolExecutor(max_workers=1, thread_name_prefix="biketriplab")
        self.lock = Lock()

    def close(self):
        self.workers.shutdown(wait=True)
        self.engine.dispose()

    def create(self, kind, options=None, custom=None, wait=False):
        options = options or Options()
        custom = custom or {}
        if kind == "demo":
            digest, name = sha256(DEMO), "赫尔辛基 · 公开样本"
        elif kind in ("full", "september"):
            digest, name = (
                canonical(MANIFEST),
                "HSL · " + ("8 月全量实验" if kind == "full" else "9 月独立复验"),
            )
        elif kind == "upload":
            with self.engine.connect() as c:
                upload = (
                    c.execute(sa.select(db.uploads).where(db.uploads.c.id == custom.get("upload")))
                    .mappings()
                    .one_or_none()
                )
                if upload is None:
                    raise ValueError("找不到上传文件，请重新导入。")
            digest, name = upload["digest"], upload["filename"]
        else:
            raise ValueError("无效的数据源。")
        config = dict(
            options=asdict(options), custom={k: v for k, v in custom.items() if k != "upload"}
        )
        key = hashlib.sha256(canonical([__version__, kind, digest, config]).encode()).hexdigest()
        with self.lock, self.engine.begin() as c:
            existing = c.execute(
                sa.select(db.runs.c.id, db.runs.c.state).where(db.runs.c.fingerprint == key)
            ).first()
            if existing and existing.state != "failed":
                return existing.id, False
            active = c.scalar(
                sa.select(sa.func.count())
                .select_from(db.runs)
                .where(db.runs.c.state.in_(["running", "queued"]))
            )
            if active >= 4:
                raise ValueError("队列已满，请等待已提交的任务完成。")
            row = dict(
                name=name,
                state="queued",
                message="等待计算",
                progress=0,
                created=db.now(),
                kind=kind,
                config=config,
                fingerprint=key,
            )
            if existing:
                run_id = existing.id
                c.execute(db.runs.update().where(db.runs.c.id == run_id).values(**row))
            else:
                run_id = uuid4().hex
                c.execute(db.runs.insert().values(**row, id=run_id))
        args = (run_id, kind, options, custom, name, digest)
        if wait:
            self._execute(*args, raise_errors=True)
        else:
            self.workers.submit(self._execute, *args)
        return run_id, True

    def _execute(self, run_id, kind, options, custom, name, digest, raise_errors=False):
        def progress(p, msg):
            db.update(self.engine, run_id, state="running", progress=p, message=msg)

        try:
            progress(3, "读取行程与校验来源")
            if kind == "demo":
                sources = [Input(DEMO, demo=True)]
            elif kind in ("full", "september"):
                progress(5, "下载并核验官方文件，首次运行需要联网")
                folder = Path(os.getenv("BIKETRIP_DATA", self.folder / "data"))
                sources = [Input(f) for f in public_files(folder, True, kind == "september")]
            else:
                source = self.uploads / (custom["upload"] + ".csv")
                if sha256(source) != digest:
                    raise ValueError("上传文件发生变化，请重新导入。")
                sources = [
                    Input(source, name=name, **{k: v for k, v in custom.items() if k != "upload"})
                ]
            progress(10, "校验字段并按还车时间分区")
            start = perf_counter()
            dataset = load_dataset(sources, calendar=kind != "upload")
            elapsed = perf_counter() - start
            result = run(dataset, options, progress)
            result.report["load_seconds"] = elapsed
            progress(88, "写入行程与盲评队列")
            db.store_result(self.engine, run_id, result)
        except Exception as exc:
            if isinstance(exc, (ValueError, UnicodeError)):
                msg = str(exc)[:320] or "文件内容或分析参数无效。"
            elif isinstance(exc, OSError):
                msg = "文件或网络读取失败，请检查网络、磁盘和官方数据路径。"
            else:
                msg = "计算或保存失败，请查看本地服务日志。"
            logging.getLogger(__name__).error("Analysis %s failed (%s)", run_id, type(exc).__name__)
            db.update(self.engine, run_id, state="failed", message=msg)
            if raise_errors:
                raise

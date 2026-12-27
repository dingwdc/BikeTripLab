"""Pinned public data and deterministic, real-record demo extraction."""

import csv
import gzip
import hashlib
import json
import random
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

RES = Path(__file__).parent / "resources"
MANIFEST = json.loads((RES / "sources.json").read_text(encoding="utf-8"))
DEMO = RES / "hsl-demo.csv.gz"


def sha256(path: Path) -> str:
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def verify(path: Path, spec: dict):
    if path.stat().st_size != spec["size"] or sha256(path) != spec["sha256"]:
        raise ValueError(f"{path.name} 校验失败，源文件可能已更新。请核对来源和版本。")


def public_files(folder: Path, fetch: bool = False, holdout: bool = False) -> list[Path]:
    files = []
    selection = MANIFEST["files"] | (MANIFEST["holdout"] if holdout else {})
    for month, spec in selection.items():
        path = folder / f"{month}.csv"
        if fetch and not path.exists():
            folder.mkdir(exist_ok=True, parents=True)
            url = f"https://dev.hsl.fi/citybikes/od-trips-{month[:4]}/{path.name}"
            for attempt in range(3):
                with tempfile.NamedTemporaryFile(dir=folder, delete=False) as fp:
                    temp = Path(fp.name)
                try:
                    with urlopen(url, timeout=90) as resp, temp.open("wb") as out:
                        if not resp.geturl().startswith("https://"):
                            raise ValueError("数据文件没有使用 HTTPS")
                        while chunk := resp.read(1024 * 256):
                            out.write(chunk)
                            if out.tell() > spec["size"]:
                                raise ValueError(f"{month} 文件大小与清单不同")
                    verify(temp, spec)
                    temp.replace(path)
                    break
                except OSError:
                    if attempt == 2:
                        raise
                    time.sleep(2**attempt)
                finally:
                    temp.unlink(missing_ok=True)
        if not path.is_file():
            raise FileNotFoundError(f"缺少 {path.name}，请先执行 fetch")
        verify(path, spec)
        files.append(path)
    return files


def build_demo(folder: Path, target: Path = DEMO, per_month: int = 12000):
    """Extract equal-size independent random samples without replacement.

    Preserve the original record number (header is 1) and source file. Keep every
    sampled record, even ones later rejected by quality checks. No generated trips.
    """
    import io

    with (
        target.open("wb") as binary,
        gzip.GzipFile(filename="", fileobj=binary, mode="wb", mtime=0) as z,
    ):
        with io.TextIOWrapper(z, encoding="utf-8", newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            for i, src in enumerate(public_files(folder)):
                with src.open(encoding="utf-8-sig", newline="") as f:
                    reader = csv.reader(f)
                    header = next(reader)
                    count = sum(1 for _ in reader)
                if not i:
                    writer.writerow([*header, "_source", "_line"])
                selected = set(random.Random(2027 + i).sample(range(2, count + 2), per_month))
                with src.open(encoding="utf-8-sig", newline="") as f:
                    for line, row in enumerate(csv.reader(f), 1):
                        if line in selected:
                            if len(row) != len(header):
                                raise ValueError(f"CSV field count mismatch: {src.name}, {line}")
                            writer.writerow([*row, src.name, line])

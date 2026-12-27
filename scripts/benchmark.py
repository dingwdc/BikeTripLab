"""Measure real imports in separate processes, or a running local read-only API."""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter
from urllib.parse import urlparse

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def machine():
    from biketriplab.export import metadata

    cpu = platform.processor()
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as h:
            cpu = winreg.QueryValueEx(h, "ProcessorNameString")[0].strip()
    return dict(
        platform=platform.system(),
        os_version=platform.version(),
        cpu=cpu,
        cores=psutil.cpu_count(logical=False),
        threads=psutil.cpu_count(),
        memory_gib=round(psutil.virtual_memory().total / 2**30, 1),
        software=metadata(),
    )


def peak_rss():
    if sys.platform == "win32":
        return psutil.Process().memory_info().peak_wset / 2**20
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        2**20 if sys.platform == "darwin" else 1024
    )


def worker(path):
    from biketriplab.analysis import Options, run
    from biketriplab.clean import Input, load_dataset
    from biketriplab.export import enrich

    a = perf_counter()
    ds = load_dataset([Input(path)])
    b = perf_counter()
    result = run(ds, Options())
    enrich(result)
    c = perf_counter()
    print(
        json.dumps(
            dict(
                raw=ds.quality["raw"],
                valid=ds.quality["valid"],
                test=len(ds.test),
                load_s=b - a,
                analyze_s=c - b,
                total_s=c - a,
                peak_mib=peak_rss(),
            )
        )
    )


def bench_csv(args):
    from biketriplab.sources import MANIFEST, verify

    src = args.data / "2025-06.csv"
    verify(src, MANIFEST["files"]["2025-06"])
    sizes = (20000, 100000, 387257)
    env = dict(
        os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", PYTHONUTF8="1"
    )
    records = []
    with tempfile.TemporaryDirectory() as tmp:
        for size in sizes:
            if size == sizes[-1]:
                part = src
            else:
                part = Path(tmp) / f"first-{size}.csv"
                with (
                    src.open(encoding="utf-8-sig", newline="") as f,
                    part.open("w", encoding="utf-8", newline="") as out,
                ):
                    reader = csv.reader(f)
                    writer = csv.writer(out)
                    for _ in range(size + 1):
                        writer.writerow(next(reader))
            runs = []
            for number in range(args.repeats):
                res = subprocess.run(
                    [sys.executable, str(Path(__file__).resolve()), "--worker", str(part)],
                    check=True,
                    env=env,
                    stdout=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                )
                row = json.loads(res.stdout)
                if row["raw"] != size:
                    raise RuntimeError("Unexpected file size")
                runs.append(row)
                print(number + 1, row, flush=True)
            records.append(
                {"n": size, "runs": runs, "median": {k: median(r[k] for r in runs) for k in runs[0]}}
            )
    return dict(
        experiment="First N records from the verified HSL June 2025 file. Chronological split per import. "
        "Default model parameters and enrich. Serial, fresh process, one thread per numeric library. "
        "Wall time excludes interpreter/import startup, database persistence, download, CSV slicing and export. "
        "Peak working set is lifetime process peak including interpreter and imports (MiB).",
        repeats=args.repeats,
        machine=machine(),
        results=records,
    )


def bench_api(args):
    import httpx
    import numpy as np

    loc = urlparse(args.base)
    if loc.scheme != "http" or loc.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Benchmark only a local BikeTripLab server")
    results = []
    with httpx.Client(base_url=args.base.rstrip("/") + "/api/", timeout=30, trust_env=False) as cl:

        def read(path):
            t = perf_counter()
            res = cl.get(path)
            elapsed = (perf_counter() - t) * 1000
            res.raise_for_status()
            return elapsed, res

        health = read("health")[1].json()
        runs = read("runs")[1].json()
        record = next(
            r
            for r in runs
            if r["kind"] == args.kind
            and r["state"] == "ready"
            and r["config"]["options"]["daily"] == 50
        )
        key = "runs/" + record["id"]
        report = read(key)[1].json()["report"]
        day = report["audit"]["days"][0]
        for query in (
            "",
            "/trips",
            "/trips?date=" + day,
            "/trips?only=false&page=2",
            "/review",
            "/report.zip",
        ):
            path = key + query
            for _ in range(5):
                read(path)
            times = []
            for _ in range(args.requests):
                ms, resp = read(path)
                times.append(ms)
            row = dict(
                endpoint=query or "report",
                n=len(times),
                bytes=len(resp.content),
                p50_ms=float(np.percentile(times, 50)),
                p95_ms=float(np.percentile(times, 95)),
                max_ms=max(times),
                samples_ms=times,
            )
            print(query or "report", row["p50_ms"], row["p95_ms"], flush=True)
            results.append(row)
    return dict(
        experiment="HTTP over loopback. One serial persistent connection. Five warmups per endpoint. "
        "Elapsed time through complete body receipt, excluding application-level JSON parsing.",
        machine=machine(),
        database=health["database"],
        source=args.kind,
        test_size=report["quality"]["splits"]["test"]["count"],
        results=results,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("runtime/data"))
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--base", help="Measure HTTP GETs against a running localhost service instead")
    parser.add_argument("--requests", type=int, default=50)
    parser.add_argument("--kind", choices=("full", "demo", "september"), default="full")
    parser.add_argument("--output", type=Path, default=Path("output/benchmark.json"))
    args = parser.parse_args()
    if args.worker:
        worker(args.worker)
        return
    if args.repeats < 1 or args.requests < 1:
        parser.error("positive repeat counts required")
    body = bench_api(args) if args.base else bench_csv(args)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

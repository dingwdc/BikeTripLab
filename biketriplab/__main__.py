"""Run 'python -m biketriplab --help' for CLI options."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

from dotenv import load_dotenv

from . import __version__


def main(argv=None):
    load_dotenv(Path.cwd() / ".env")
    parser = argparse.ArgumentParser(
        prog="biketriplab", description="Bike trip analysis and blind review"
    )
    parser.add_argument("--version", action="version", version=__version__)
    cmds = parser.add_subparsers(dest="command", required=True)
    serve = cmds.add_parser("serve", help="启动本机 Web 服务")
    serve.add_argument("--port", type=int, default=8721)
    serve.add_argument("--host", choices=["127.0.0.1", "0.0.0.0"], default="127.0.0.1")
    serve.add_argument("--no-demo", action="store_true")
    fetch = cmds.add_parser("fetch", help="下载并校验公开文件")
    build = cmds.add_parser("sample", help="重建 48000 行真实演示抽样")
    build.add_argument("--output", type=Path, default=Path("output/hsl-demo.csv.gz"))
    analyse = cmds.add_parser("analyze", help="离线生成实验报告、分数和盲评表")
    seed = cmds.add_parser("seed", help="计算并导入 Web 数据库，请在服务未运行时使用")
    for p in (analyse, seed):
        p.add_argument("--source", choices=["demo", "full", "september"], default="demo")
        p.add_argument("--daily", type=int, default=50)
        p.add_argument("--trees", type=int, default=128)
        p.add_argument("--minimum", type=int, default=0)
        p.add_argument("--clusters", type=int, default=0)
        p.add_argument("--width", type=int, default=4)
        p.add_argument("--seed", type=int, default=2027)
        p.add_argument("--quick", action="store_true", help="不计算消融和时长口径实验")
    for p in (fetch, build, analyse, seed):
        p.add_argument("--data", type=Path, default=Path(os.getenv("BIKETRIP_DATA", "runtime/data")))
    fetch.add_argument("--september", action="store_true")
    analyse.add_argument("--csv", type=Path)
    analyse.add_argument("--mapping", type=Path, help="自定义列名映射，JSON 文件")
    analyse.add_argument("--distance", choices=["m", "km"], default="m")
    analyse.add_argument("--duration", choices=["s", "min"], default="s")
    analyse.add_argument("--timezone", default="Asia/Shanghai")
    analyse.add_argument("--out", type=Path, default=None)
    analyse.add_argument("--summary-only", action="store_true", help="省略全量分数压缩包")
    review = cmds.add_parser("tally", help="汇总真实人工复核表")
    review.add_argument("--key", type=Path, required=True)
    review.add_argument("--ratings", type=Path, required=True)
    review.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.command == "serve":
        import uvicorn

        from .api import WEB, create_app

        if not (WEB / "index.html").is_file():
            print("尚无前端产物。请进入 frontend 执行 npm ci 和 npm run build。")
        uvicorn.run(
            create_app(auto_demo=not args.no_demo),
            host=args.host,
            port=args.port,
            access_log=False,
            proxy_headers=False,
            log_level="info",
        )
        return
    from .sources import DEMO, build_demo, public_files

    if args.command == "fetch":
        print(*public_files(args.data, True, args.september), sep="\n")
        return
    if args.command == "sample":
        args.output.parent.mkdir(parents=True, exist_ok=True)
        build_demo(args.data, args.output)
        print(args.output)
        return
    from .export import dump_json, export_run, import_blind

    if args.command == "tally":
        body = dump_json(import_blind(args.key, args.ratings))
        if args.out:
            args.out.write_text(body, encoding="utf-8")
        else:
            print(body)
        return
    from .analysis import Options, run
    from .clean import Input, load_dataset

    opt = Options(
        seed=args.seed,
        daily=args.daily,
        trees=args.trees,
        width=args.width,
        minimum=args.minimum,
        clusters=args.clusters,
        extended=not args.quick,
    )
    if args.command == "seed":
        from .service import Service
        from .storage import mark_interrupted

        os.environ["BIKETRIP_DATA"] = str(args.data)
        svc = Service()
        try:
            mark_interrupted(svc.engine)
            print(svc.create(args.source, opt, wait=True))
        finally:
            svc.close()
        return
    out = args.out or Path("output") / ("custom" if args.csv else args.source)
    if (out / "review.csv").exists():
        raise SystemExit(f"{out} 已有复核表。为防覆盖，请使用 --out 指定新的目录。")
    if args.csv:
        mapping = json.loads(args.mapping.read_text(encoding="utf-8-sig")) if args.mapping else {}
        inputs = [
            Input(
                args.csv,
                mapping=mapping,
                distance_unit=args.distance,
                duration_unit=args.duration,
                timezone=args.timezone,
            )
        ]
    elif args.source == "demo":
        inputs = [Input(DEMO, demo=True)]
    else:
        inputs = [Input(p) for p in public_files(args.data, False, args.source == "september")]
    t = perf_counter()
    data = load_dataset(inputs, calendar=not args.csv)
    load_time = perf_counter() - t
    experiment = run(data, opt, lambda percent, msg: print(f"{percent:3}% {msg}", flush=True))
    experiment.report["load_seconds"] = load_time
    export_run(experiment, out, not args.summary_only)
    print(f"100% {out.resolve()} · {len(data.test):,} 条测试记录")


if __name__ == "__main__":
    main()

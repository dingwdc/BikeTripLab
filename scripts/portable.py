"""Windows distribution entry point. The embedded interpreter uses an isolated ._pth."""

import argparse
import io
import json
import os
import socket
import sys
import threading
import time
import webbrowser
import zipfile
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parent


def run():
    import msvcrt

    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--check", action="store_true", help="Verify demo analysis and export, then exit"
    )
    parser.add_argument("--port", type=int, default=8721)
    args = parser.parse_args()
    os.chdir(ROOT)
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["OMP_NUM_THREADS"] = "1"
    home = ROOT / "runtime"
    home.mkdir(exist_ok=True)
    os.environ["BIKETRIP_DATA"] = str(home / "data")
    guard_file = home / "server.lock"
    opener = build_opener(ProxyHandler({}))
    with guard_file.open("a+b") as guard:
        guard.seek(0)
        try:
            msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            if args.check:
                print("无法取得目录锁，自检未执行。请先关闭此目录的服务或将程序解压至新的可写目录。")
                return 2
            print("此目录的服务已经启动，请使用原终端显示的地址。")
            portfile = home / "port.txt"
            if portfile.exists() and not args.no_browser and not args.check:
                port = int(portfile.read_text(encoding="ascii"))
                if 1 <= port <= 65535:
                    webbrowser.open(f"http://127.0.0.1:{port}/")
            return 0
        print("正在加载本地分析程序，请保留这个窗口。", flush=True)
        import uvicorn

        from biketriplab.api import WEB, create_app

        if not (WEB / "index.html").is_file():
            raise RuntimeError("请将整个压缩包解压后再启动。")
        # The portable copy always owns its own DB, ignoring external environment settings.
        app = create_app(home, "sqlite:///" + (home / "lab.sqlite3").as_posix())
        server = uvicorn.Server(
            uvicorn.Config(
                app, host="127.0.0.1", access_log=False, proxy_headers=False, log_level="warning"
            )
        )
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.bind(("127.0.0.1", args.port))
            except OSError:
                sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            base = f"http://127.0.0.1:{port}"
            (home / "port.txt").write_text(str(port), encoding="ascii")
            print(
                f"在浏览器打开 {base}/\n退出请在本窗口按 Ctrl+C。首次启动自动计算公开样本。", flush=True
            )
            verified = threading.Event()

            def get(url):
                with opener.open(base + url, timeout=10) as resp:
                    return resp.read()

            def check():
                try:
                    for _ in range(600):
                        if server.started or server.should_exit:
                            break
                        time.sleep(0.1)
                    if not server.started:
                        return
                    assert json.loads(get("/api/health"))["database"] == "sqlite"
                    if not args.check:
                        if not args.no_browser:
                            webbrowser.open(base + "/")
                        return
                    assert b"BikeTripLab" in get("/")
                    for _ in range(600):
                        runs = json.loads(get("/api/runs"))
                        job = next((j for j in runs if j["kind"] == "demo"), None)
                        if job and job["state"] in ("ready", "failed"):
                            break
                        time.sleep(0.5)
                    assert job and job["state"] == "ready", job
                    path = "/api/runs/" + job["id"]
                    r = json.loads(get(path))["report"]
                    assert r["quality"]["valid"] == 47029
                    assert r["spatial"]["eligible"] == 10557
                    assert json.loads(get(path + "/trips?only=false"))["total"] == 11730
                    with zipfile.ZipFile(io.BytesIO(get(path + "/report.zip"))) as z:
                        assert z.testzip() is None and "spatial.csv" in z.namelist()
                    print("本机验收通过。样本清洗、分区、查询和压缩报告均已验证。", flush=True)
                    verified.set()
                finally:
                    if args.check:
                        server.should_exit = True

            probe = threading.Thread(target=check, daemon=True)
            probe.start()
            try:
                server.run(sockets=[sock])
            except KeyboardInterrupt:
                pass
            if args.check:
                probe.join(timeout=8)
                return 0 if verified.is_set() else 1
    return 0


if __name__ == "__main__":
    sys.exit(run())

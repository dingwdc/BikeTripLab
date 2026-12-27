"""Start a disposable loopback server for the browser suite, never a user's DB."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from biketriplab.api import WEB, create_app  # noqa: E402

if __name__ == "__main__":
    if not (WEB / "index.html").exists():
        raise SystemExit("Build the frontend with npm run build first.")
    with TemporaryDirectory(prefix="biketrip-e2e-") as tmp:
        db = Path(tmp, "test.sqlite3").as_posix()
        uvicorn.run(
            create_app(tmp, "sqlite:///" + db),
            host="127.0.0.1",
            port=18721,
            proxy_headers=False,
            access_log=False,
        )

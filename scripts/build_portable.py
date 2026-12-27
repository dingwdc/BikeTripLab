"""Assemble a relocatable Windows x64 distribution from verified Python + pinned wheels."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EMBED_SHA256 = "f6cca216a359be84797cabb54149ce5e062afb16cc7567eb7fc51cacb2d86b65"
PYTHON_URL = "https://www.python.org/ftp/python/3.13.7/python-3.13.7-embed-amd64.zip"


def copy(src, dst):
    dst.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(src, dst)


def web_notices():
    front = ROOT / "frontend"
    modules = json.loads((front / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    parts = [
        "BikeTripLab | Third-party notices for the local web application",
        "Dependency set based on the npm production lockfile. Some compiler packages are build-time only.",
    ]
    for name, attrs in sorted(modules.items()):
        if not name or attrs.get("dev"):
            continue
        base = front / name
        texts = [
            f
            for f in base.iterdir()
            if f.is_file()
            and f.name.lower().startswith(
                ("license", "copying", "notice", "copyright", "thirdpartynotice")
            )
        ]
        if (base / "licenses").is_dir():
            texts.extend(f for f in (base / "licenses").rglob("*") if f.is_file())
        pkg = name.removeprefix("node_modules/")
        if not texts:
            raise RuntimeError(f"Missing license for {pkg}")
        parts.append("-" * 58 + "\n" + pkg + " " + attrs["version"] + " | " + attrs.get("license", ""))
        parts.extend(f.read_text(encoding="utf-8-sig", errors="replace").strip() for f in sorted(texts))
    return "\n\n".join(parts) + "\n"


def install_site(site):
    info = []
    for req in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        if not req or req.startswith("#"):
            continue
        name, version = req.split(";")[0].strip().split("==")
        d = distribution(name)
        if d.version != version:
            raise RuntimeError(f"Wrong environment for {name}")
        info.append(f"{d.name} {d.version}")
        for f in d.files or ():
            if "__pycache__" in f.parts or ".." in f.parts or f.is_absolute():
                continue
            if any(p in {"tests", "test"} for p in f.parts[:-1]) and ".dist-info" not in str(f):
                continue
            if f.name == "direct_url.json" or f.suffix in (".pyc", ".whl", ".pdb"):
                continue
            source = Path(d.locate_file(f))
            if source.is_file():
                copy(source, site / f)
    return "\n".join(info)


def assemble(embed, stage):
    if sys.platform != "win32" or sys.version_info[:2] != (3, 13) or sys.maxsize < 2**32:
        raise SystemExit("Build in a Windows x64 CPython 3.13 environment.")
    if hashlib.sha256(embed.read_bytes()).hexdigest() != EMBED_SHA256:
        raise ValueError("Digest mismatch. Use the official " + PYTHON_URL)
    if not (ROOT / "frontend/dist/index.html").exists():
        raise SystemExit("Build the frontend before packaging.")
    notices = web_notices()
    stage.mkdir(exist_ok=False, parents=True)
    python = stage / "python"
    with zipfile.ZipFile(embed) as z:
        z.extractall(python)
    (python / "python313._pth").write_text(
        "python313.zip\n.\nLib/site-packages\n..\n", encoding="ascii"
    )
    info = install_site(python / "Lib/site-packages")
    (stage / "THIRD_PARTY.txt").write_text(
        notices + "\nPython packages (licenses included in dist-info folders)\n" + info + "\n",
        encoding="utf-8",
    )
    for path in (ROOT / "biketriplab").glob("*.py"):
        copy(path, stage / "biketriplab" / path.name)
    for name in ("hsl-demo.csv.gz", "hsl-stations.csv", "sources.json"):
        copy(ROOT / "biketriplab/resources" / name, stage / "biketriplab/resources" / name)
    shutil.copytree(ROOT / "frontend/dist", stage / "frontend/dist")
    for src, dst in (
        ("scripts/portable.py", "launch.py"),
        ("LICENSE", "LICENSE"),
        ("docs/DATA.md", "DATA.md"),
        ("scripts/portable-guide.txt", "使用说明.txt"),
    ):
        copy(ROOT / src, stage / dst)
    data = (ROOT / "scripts/start.cmd").read_text(encoding="utf-8")
    for name in ("启动系统.cmd", "Start.cmd"):
        (stage / name).write_text(data, encoding="utf-8", newline="\r\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embed", type=Path, help=PYTHON_URL)
    parser.add_argument("--dir", type=Path, default=Path("dist/BikeTripLab"))
    parser.add_argument("--notices", action="store_true", help="Only refresh the web license notices")
    args = parser.parse_args()
    if args.notices:
        (ROOT / "docs/THIRD_PARTY.txt").write_text(web_notices(), encoding="utf-8")
        return
    if not args.embed:
        parser.error("Provide --embed or --notices")
    assemble(args.embed, args.dir)
    dest = args.dir.parent / (args.dir.name + "-windows-x64.zip")
    if dest.exists():
        raise FileExistsError(dest)
    with zipfile.ZipFile(dest, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(args.dir.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(args.dir.parent).as_posix())
    print(dest)


if __name__ == "__main__":
    main()

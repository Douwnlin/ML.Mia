"""
Build the Windows installer on Linux.

    apt install nsis gcc-mingw-w64-x86-64 zstd librsvg2-bin
    pip install packaging pillow          # and Node.js, for writing name and icon into the program file
    python desktop/windows/build.py work-folder     # writes work-folder/MIA-Setup.exe

Python itself comes from conda-forge, libraries from PyPI. Versions follow the machine that runs this,
because the saved models must be opened by the scikit-learn version that wrote them.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.metadata as meta
import json
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

from packaging.requirements import Requirement

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CHANNEL = "https://conda.anaconda.org/conda-forge/win-64/"
ELECTRON = "45.8.2"
CONDA = {
    "python": "3.13",
    "openssl": "3.",
    "libsqlite": "3.",
    "bzip2": "1.",
    "liblzma": "5.",
    "libffi": "3.7",
    "libexpat": "2.",
    "libzlib": "1.",
    "libmpdec": "4.",
    "vc14_runtime": "",
    "vcomp14": "",
}
TOP = ["ccxt", "fastapi", "uvicorn", "pandas", "scikit-learn", "requests", "python-dotenv", "tzdata"]
# ccxt lists these for its asynchronous version and for signing orders; MIA only reads public prices.
SKIP = {"uvloop", "winloop", "aiohttp", "aiohttp-fast-zlib", "aiosignal", "yarl", "zlib-ng", "coincurve"}
NEWEST = {"certifi", "tzdata"}  # security and time-zone data: always the current release
SKIP |= {"aiohappyeyeballs", "frozenlist", "multidict", "propcache"}
WINDOWS = {
    "sys_platform": "win32",
    "platform_system": "Windows",
    "os_name": "nt",
    "platform_machine": "AMD64",
    "python_version": "3.13",
    "python_full_version": "3.13.0",
    "implementation_name": "cpython",
    "platform_python_implementation": "CPython",
    "extra": "",
}
OWN = ("core", "pipeline", "data", "execution", "desktop", "ml")


def run(*cmd: object, **kw: object) -> None:
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def fetch(url: str, to: Path, sha: str | None = None) -> Path:
    if not to.exists():
        with urllib.request.urlopen(url, timeout=300) as r, open(to, "wb") as f:
            shutil.copyfileobj(r, f)
    if sha and hashlib.sha256(to.read_bytes()).hexdigest() != sha:
        to.unlink()
        raise SystemExit(f"{to.name}: checksum does not match")
    return to


def conda_python(work: Path, out: Path, licenses: Path) -> None:
    index = json.loads(fetch(CHANNEL + "current_repodata.json", work / "repodata.json").read_text())
    every = {**index["packages"], **index["packages.conda"]}
    for name, version in CONDA.items():
        found = [
            (v.get("timestamp", 0), k)
            for k, v in every.items()
            if v["name"] == name and v["version"].startswith(version) and not re.search(r"cp\d+t\.", k)
        ]
        file = max(found)[1]
        pkg = fetch(CHANNEL + file, work / file, every[file]["sha256"])
        tmp = work / "x" / name
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        if file.endswith(".conda"):
            with zipfile.ZipFile(pkg) as z:
                z.extractall(tmp / "zip")
            for part in (tmp / "zip").glob("*.tar.zst"):
                run("tar", "--zstd", "-xf", part, "-C", tmp)
            shutil.rmtree(tmp / "zip")
        else:
            with tarfile.open(pkg) as t:
                t.extractall(tmp, filter="data")
        print("python part:", file)
        for lic in (tmp / "info").rglob("*"):
            if lic.is_file() and "license" in str(lic).lower():
                (licenses / name).mkdir(parents=True, exist_ok=True)
                shutil.copy(lic, licenses / name / lic.name)
        for src in tmp.iterdir():
            if src.name in ("info", "Scripts", "include", "libs", "Tools", "share", "man"):
                continue
            if src.name == "Library":
                for dll in (src / "bin").glob("*.dll"):
                    shutil.copy(dll, out)
            elif src.is_dir():
                shutil.copytree(src, out / src.name, dirs_exist_ok=True)
            else:
                shutil.copy(src, out)
    for junk in ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "pydoc_data"):
        shutil.rmtree(out / "Lib" / junk, ignore_errors=True)
    for f in [*out.glob("*.pdb"), *(out / "DLLs").glob("_tkinter*"), *(out / "DLLs").glob("t*86*.dll")]:
        f.unlink()


def libraries(work: Path, site: Path) -> None:
    todo, pins = list(TOP), {}
    while todo:
        name = todo.pop().lower().replace("_", "-")
        if name in pins or name in SKIP:
            continue
        try:
            pins[name] = meta.version(name)
            needs = meta.requires(name) or []
        except meta.PackageNotFoundError:
            pins[name], needs = None, []
        for r in map(Requirement, needs):
            if r.marker is None or r.marker.evaluate(WINDOWS):
                todo.append(r.name)
    wheels = work / "wheels"
    wheels.mkdir(exist_ok=True)
    spec = [f"{n}=={v}" if v and n not in NEWEST else n for n, v in sorted(pins.items())]
    run(
        sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:", "--platform", "win_amd64",
        "--python-version", "3.13", "--implementation", "cp", "-d", wheels, *spec,
    )  # fmt: skip
    print("libraries:", ", ".join(spec))
    for w in wheels.glob("*.whl"):
        with zipfile.ZipFile(w) as z:
            z.extractall(site)
    for data in site.glob("*.data"):
        for part in ("purelib", "platlib"):
            if (data / part).exists():
                shutil.copytree(data / part, site, dirs_exist_ok=True)
        shutil.rmtree(data)
    for tests in [p for p in site.rglob("tests") if p.is_dir()]:
        shutil.rmtree(tests, ignore_errors=True)
    for part in ("async_support", "pro", "static_dependencies/lark"):
        if part != "static_dependencies/lark":
            shutil.rmtree(site / "ccxt" / part, ignore_errors=True)
    for f in [*site.rglob("*.pyi"), *site.rglob("*.lib")]:
        f.unlink()


def electron(work: Path, out: Path, version: str) -> None:
    """Electron's official Windows build as MIA.exe, with MIA's name and icon inside the program file."""
    source = f"https://github.com/electron/electron/releases/download/v{ELECTRON}/"
    name = f"electron-v{ELECTRON}-win32-x64.zip"
    sums = fetch(source + "SHASUMS256.txt", work / f"electron-{ELECTRON}.txt").read_text()
    sha = re.search(rf"([0-9a-f]{{64}}) \*?{re.escape(name)}", sums).group(1)
    with zipfile.ZipFile(fetch(source + name, work / name, sha)) as z:
        z.extractall(out)
    for f in (out / "locales").glob("*.pak"):
        if f.stem not in ("en-US", "en-GB", "de"):
            f.unlink()
    (out / "resources" / "default_app.asar").unlink()
    shutil.move(out / "LICENSE", out / "licenses" / "electron.txt")
    shutil.move(out / "LICENSES.chromium.html", out / "licenses" / "chromium.html")
    shutil.copy(work / "mia.ico", out / "mia.ico")
    shell = out / "resources" / "app"
    shell.mkdir()
    for f in ("start.js", "package.json"):
        shutil.copy(ROOT / "desktop/shell" / f, shell / f)
    run("npm", "install", "--silent", "--no-save", "--prefix", work / "node", "resedit@3.1.1")
    shutil.copy(HERE / "brand.mjs", work / "node" / "brand.mjs")
    run("node", work / "node" / "brand.mjs", out / "electron.exe", out / "MIA.exe", work / "mia.ico", version)
    (out / "electron.exe").unlink()


def needed_code() -> set[str]:
    """Every Python file the app can import, followed from the desktop folder. The old short-term trader is not among them."""
    todo = [p for p in (ROOT / "desktop").rglob("*.py") if "windows" not in p.parts and "release" not in p.parts]
    found: set[str] = set()
    while todo:
        file = todo.pop()
        name = file.relative_to(ROOT).as_posix()
        if name in found:
            continue
        found.add(name)
        todo += [d / "__init__.py" for d in file.parents if d != ROOT and ROOT in d.parents and (d / "__init__.py").exists()]
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
            elif isinstance(node, ast.ImportFrom):
                raise RuntimeError(f"{name}: relative imports are not followed")
            else:
                continue
            for n in names:
                path = ROOT / n.replace(".", "/")
                todo += [f for f in (path.with_suffix(".py"), path / "__init__.py") if f.exists()]
    return found


def copy_app(app: Path, version: str) -> None:
    """MIA's own files: what the installer puts beside Python and what an update brings."""
    sys.path.insert(0, str(ROOT))
    from desktop.boot import NATIVE

    code = needed_code()
    tracked = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", *OWN], cwd=ROOT, check=True, capture_output=True, text=True)
    kinds = (".py", ".pkl", ".json", ".css", ".js", ".html", ".svg", ".woff2", ".txt")
    for name in tracked.stdout.split():
        if name.endswith(kinds) and not name.startswith(("desktop/windows/", "desktop/release/")) and (name in code or not name.endswith(".py")):
            (app / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, app / name)
    (app / "version.json").write_text(json.dumps({"version": version, "native": NATIVE}))


def main() -> int:
    work = Path(sys.argv[1]).resolve()
    work.mkdir(parents=True, exist_ok=True)
    version = re.search(r'VERSION = "([\d.]+)"', (ROOT / "desktop/server.py").read_text()).group(1)
    out = work / "MIA"
    shutil.rmtree(out, ignore_errors=True)
    py, app, licenses = out / "python", out / "app", out / "licenses"
    for d in (py, app, licenses):
        d.mkdir(parents=True)
    conda_python(work, py, licenses)
    libraries(work, py / "Lib" / "site-packages")

    copy_app(app, version)
    shutil.copy(ROOT / "desktop/boot.py", app / "mia_start.py")

    from PIL import Image

    run("rsvg-convert", "-w", 256, "-h", 256, ROOT / "desktop/ui/icon.svg", "-o", work / "icon.png")
    Image.open(work / "icon.png").save(work / "mia.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    electron(work, out, version)
    run("x86_64-w64-mingw32-gcc", "-O2", "-s", "-municode", "-mwindows", "-static", HERE / "closer.c", "-o", work / "closer.exe", cwd=work)
    if "--no-installer" not in sys.argv:
        run("makensis", "-V2", f"-DSRC={out}", f"-DOUT={work / 'MIA-Setup.exe'}", f"-DICON={work / 'mia.ico'}", f"-DVER={version}", f"-DCLOSER={work / 'closer.exe'}", HERE / "installer.nsi")
        print(work / "MIA-Setup.exe", round((work / "MIA-Setup.exe").stat().st_size / 1e6), "MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

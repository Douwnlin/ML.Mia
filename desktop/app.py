"""
MIA desktop app: engine, local server and window in one program.

The main process runs the SIM account. The LIVE account runs in a child process with its own folder, so
the two can never share a balance, a position or a setting.

    python -m desktop.app              # opens its own window
    python -m desktop.app --no-window  # server only; prints the address
"""

from __future__ import annotations

import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
PROGRAM = Path(sys.argv[0]).resolve()  # before the working folder changes
ROOT = Path(__file__).resolve().parents[1]


def data_dir() -> Path:
    if os.getenv("MIA_DATA"):
        base = Path(os.environ["MIA_DATA"])
    elif sys.platform == "win32":
        base = Path(os.environ["LOCALAPPDATA"]) / "MIA"
    else:
        base = Path.home() / ".local" / "share" / "mia"
    base.mkdir(parents=True, exist_ok=True)
    return base


def running_copy(base: Path) -> str | None:
    """Address of a MIA that is already open, so a second click shows it instead of trading twice."""
    try:
        port = int(json.loads((base / "running.json").read_text())["port"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=2) as r:
            return f"http://127.0.0.1:{port}/" if json.load(r).get("app") == "mia" else None
    except Exception:
        return None


def _browser() -> str | None:
    """Edge or Chrome, used as a plain window without address bar."""
    places = [os.getenv(x) for x in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for tail in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for p in places:
            if p and (Path(p) / tail).exists():
                return str(Path(p) / tail)
    return None


def open_window(url: str, base: Path) -> subprocess.Popen | None:
    exe = _browser()
    if not exe:
        webbrowser.open(url)
        return None
    return subprocess.Popen(
        [
            exe,
            f"--app={url}",
            f"--user-data-dir={base / 'window'}",
            "--window-size=1220,860",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-mode",
            "--disable-extensions",
            "--disable-sync",
        ]
    )


def window_in_use(base: Path) -> bool:
    """Edge and Chrome hold this file for as long as any window of MIA's own browser profile is open."""
    file = base / "window" / "lockfile"
    try:
        file.unlink()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return False


QUIT_ALL = 7  # exit code of the LIVE process when the user chose Quit there


class LiveProcess:
    """Starts, finds and ends the LIVE account's process."""

    def __init__(self, base: Path, home_url: str):
        self.base, self.home_url = base / "live", home_url
        self.process: subprocess.Popen | None = None
        self.lock = threading.Lock()

    def ready(self) -> bool:
        return (self.base / "ready").exists()

    def url(self) -> str | None:
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                self.base.mkdir(exist_ok=True)
                (self.base / "running.json").unlink(missing_ok=True)
                env = {**os.environ, "MIA_DATA": str(self.base), "MIA_HOME_URL": self.home_url}
                for n in ("ALPACA_API_KEY", "ALPACA_API_SECRET"):
                    env.pop(n, None)
                # The child ends by itself when this pipe closes, even if this process is killed.
                log = self.base / "mia.log"
                if log.exists() and log.stat().st_size > 5_000_000:
                    log.replace(self.base / "mia.old.log")
                with open(log, "ab") as out:
                    self.process = subprocess.Popen(
                        [sys.executable, "-u", "-s", "-E", str(PROGRAM), "--live-account"],
                        stdin=subprocess.PIPE,
                        stdout=out,
                        stderr=out,
                        env=env,
                    )
            for _ in range(300):
                url = running_copy(self.base)
                if url or self.process.poll() is not None:
                    return url
                time.sleep(0.1)
        return None

    def close(self) -> None:
        if self.process is None or self.process.poll() is not None:
            return
        try:
            self.process.stdin.close()
            self.process.wait(15)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()


def _serve(app, sock: socket.socket, base: Path):
    import uvicorn

    web = uvicorn.Server(uvicorn.Config(app, log_level="warning", log_config=None))
    threading.Thread(target=web.run, kwargs={"sockets": [sock]}, name="mia-web", daemon=True).start()
    (base / "running.json").write_text(json.dumps({"port": sock.getsockname()[1], "pid": os.getpid()}))
    for _ in range(100):
        if running_copy(base):
            break
        time.sleep(0.1)
    return web


def only_one(base: Path, wait: float = 20) -> object | None:
    """An operating-system lock, so two programs can never trade the same LIVE account at once."""
    file = open(base / "lock", "a+b")
    for _ in range(int(wait * 5) + 1):
        try:
            if sys.platform == "win32":
                import msvcrt

                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return file
        except OSError:
            time.sleep(0.2)
    file.close()
    return None


def run_live_account(base: Path) -> int:
    """Child process: the LIVE account only."""
    from desktop import live_account, server
    from pipeline.live_runner import run_live_loop

    lock = only_one(base)
    if lock is None:
        print("Another MIA is already trading the LIVE account", flush=True)
        return 1
    live_account.prepare()
    done, asked = threading.Event(), []

    def quit_all() -> None:
        asked.append(1)
        done.set()

    def parent_gone() -> None:
        try:
            while os.read(0, 1024):
                pass
        except OSError:
            pass
        done.set()

    threading.Thread(target=parent_gone, daemon=True).start()
    engine = threading.Thread(
        target=server.keep_running, args=(lambda: run_live_loop(live_account.connect),), name="mia-live", daemon=True
    )
    engine.start()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    home = os.environ.get("MIA_HOME_URL")
    web = _serve(server.create_app(engine=engine, on_quit=quit_all, live=True, other=lambda: home), sock, base)
    done.wait()
    (base / "running.json").unlink(missing_ok=True)
    web.should_exit = True
    time.sleep(0.3)
    lock.close()
    return QUIT_ALL if asked else 0


def main() -> int:
    show = "--no-window" not in sys.argv
    base = data_dir()
    os.chdir(base)
    sys.path.insert(0, str(ROOT))
    if sys.stdout is None or sys.stderr is None:  # started without a console
        log = base / "mia.log"
        if log.exists() and log.stat().st_size > 5_000_000:
            log.replace(base / "mia.old.log")
        sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)
    if "--live-account" in sys.argv:
        return run_live_account(base)

    # Two quick clicks start two programs. Only the one with the lock may trade; the other waits until
    # the first is ready and shows its window.
    lock = None
    for _ in range(180):
        lock = only_one(base, 0)
        if lock:
            break
        other = running_copy(base)
        if other:
            if show:
                open_window(other, base)
            return 0
        time.sleep(1)
    if lock is None:
        raise RuntimeError("Another copy of MIA is running but does not answer. Restart the computer.")

    (base / "close").unlink(missing_ok=True)
    from desktop import secrets_store, server

    secrets_store.apply()
    server.prepare_account()
    engine = server.start_engine()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
    live = LiveProcess(base, url)
    done = threading.Event()
    web = _serve(server.create_app(engine=engine, on_quit=done.set, other=live.url), sock, base)
    try:
        window = open_window(url, base) if show else print(url, flush=True)
        if live.ready():
            live.url()  # real positions need care from the first minute, whichever account is on screen
        opened, handed_over = time.time(), False
        while not done.wait(1.0):
            code = live.process.poll() if live.process else None
            if code == QUIT_ALL:
                break
            if code is not None and live.ready():
                print(f"LIVE account ended with code {code}; starting it again", flush=True)
                time.sleep(5)
                live.url()
            if (base / "close").exists():  # the installer asks MIA to close
                if window is not None and window.poll() is None:
                    window.terminate()
                break
            # Closing the window closes MIA. A window process that ends at once may have handed over to a
            # browser process that was still open; then the profile stays in use until that one ends.
            if window is not None and window.poll() is not None:
                if time.time() - opened > 5 and not handed_over:
                    break
                if not handed_over:
                    time.sleep(2)
                handed_over = True
                if not window_in_use(base):
                    break
    finally:
        live.close()
        (base / "running.json").unlink(missing_ok=True)
        (base / "close").unlink(missing_ok=True)
        web.should_exit = True
        time.sleep(0.3)
        lock.close()
    return 0


def start() -> int:
    """`main`, but a failed start tells the user instead of closing silently."""
    try:
        return main()
    except Exception:
        traceback.print_exc()
        if sys.platform == "win32":
            text = f"MIA could not start.\n\nThe reason is at the end of this file:\n{Path('mia.log').resolve()}"
            ctypes.windll.user32.MessageBoxW(None, text, "MIA", 0x10)
        return 1


if __name__ == "__main__":
    raise SystemExit(start())

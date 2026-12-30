"""
MIA's engine: trading loop and local server. The window around it is desktop/shell (Electron).

The main process runs the SIM account. The LIVE account runs in a child process with its own folder, so
the two can never share a balance, a position or a setting.

    python -m desktop.app   # without a window; prints the address
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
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


def listen(port: int = 0) -> socket.socket:
    """The same port again after an update, so the open window finds MIA where it was."""
    for _ in range(50 if port else 1):
        sock = socket.socket()
        if sys.platform != "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return sock
        except OSError:
            sock.close()
            time.sleep(0.2)
    return listen()


RESTART = 8  # exit code after unpacking an update: the window starts the newest copy
QUIT_ALL = 7  # exit code of the LIVE process when the user chose Quit there


class LiveProcess:
    """Starts, finds and ends the LIVE account's process."""

    def __init__(self, base: Path, home_url: str):
        self.base, self.home_url = base / "live", home_url
        self.process: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.port, self.token = 0, secrets.token_urlsafe(24)

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def ready(self) -> bool:
        return (self.base / "ready").exists()

    def url(self) -> str | None:
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                self.base.mkdir(exist_ok=True)
                (self.base / "running.json").unlink(missing_ok=True)
                env = {**os.environ, "MIA_DATA": str(self.base), "MIA_HOME_URL": self.home_url}
                env |= {"MIA_PORT": str(self.port), "MIA_TOKEN": self.token}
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
                    self.port = int(url.rsplit(":", 1)[1].strip("/")) if url else 0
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


def when_input_closes(then) -> None:
    """The program that started this one holds the other end of the pipe. It closes even after a crash."""

    def wait() -> None:
        try:
            while os.read(0, 1024):
                pass
        except OSError:
            pass
        then()

    threading.Thread(target=wait, daemon=True).start()


def _resume(file: Path) -> dict:
    """Left by the version that ran until a moment ago: same address and key, so the open page carries on."""
    try:
        return json.loads(file.read_text()) if time.time() - file.stat().st_mtime < 600 else {}
    except (OSError, ValueError):
        return {}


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

    when_input_closes(done.set)
    engine = threading.Thread(
        target=server.keep_running, args=(lambda: run_live_loop(live_account.connect),), name="mia-live", daemon=True
    )
    engine.start()
    sock = listen(int(os.environ.get("MIA_PORT") or 0))
    home, token = os.environ.get("MIA_HOME_URL"), os.environ.get("MIA_TOKEN")
    web = _serve(server.create_app(token, engine=engine, on_quit=quit_all, live=True, other=lambda: home), sock, base)
    done.wait()
    _finish(engine)
    (base / "running.json").unlink(missing_ok=True)
    web.should_exit = True
    time.sleep(0.3)
    lock.close()
    return QUIT_ALL if asked else 0


_asked = 0.0


def keep_awake(settings) -> None:
    """If the user wants it: tells Windows every 30 seconds that the computer is in use. The screen may still turn off."""
    global _asked
    if sys.platform != "win32" or time.time() - _asked < 30:
        return
    _asked = time.time()
    if settings().get("stay_awake"):
        import ctypes

        ctypes.windll.kernel32.SetThreadExecutionState(0x00000001)


def _finish(engine: threading.Thread) -> None:
    """Lets the trading loop finish the round it is in, so it does not stop between two steps of a trade."""
    from core import learning, self_check, wake

    wake.stop()
    engine.join(10)
    learning.stop()
    self_check.stop()


def main() -> int:
    hosted = bool(os.getenv("MIA_HOSTED"))
    base = data_dir()
    os.chdir(base)
    sys.path.insert(0, str(ROOT))
    if "--replay" in sys.argv:
        from desktop import replay

        return replay.main(sys.argv[sys.argv.index("--replay") + 1 :])
    if "--live-account" in sys.argv:
        return run_live_account(base)

    # Only one program may trade an account. After a crash the old engine needs a moment to finish.
    lock = None
    for _ in range(90):
        lock = only_one(base, 0)
        if lock:
            break
        if not hosted and running_copy(base):
            print("MIA is already open", flush=True)
            return 0
        time.sleep(1)
    if lock is None:
        raise RuntimeError("Another copy of MIA is running but does not end. Restart the computer.")

    (base / "close").unlink(missing_ok=True)
    from core import backup

    restored = backup.repair()
    if restored:
        print(f"MIA's database was damaged; went back to the copy of {restored}", flush=True)
    from desktop import secrets_store, server
    from desktop.replay import Replay
    from desktop.updater import Updater

    done = threading.Event()
    if hosted:
        when_input_closes(done.set)
    old = _resume(base / "resume.json") if hosted else {}
    updater = Updater(server.VERSION, base)
    secrets_store.apply()
    server.prepare_account()
    engine = server.start_engine()
    sock = listen(old.get("port", 0))
    port, token = sock.getsockname()[1], old.get("token") or secrets.token_urlsafe(24)
    url = f"http://127.0.0.1:{port}/"
    live = LiveProcess(base, url)
    if old.get("live"):
        live.port, live.token = old["live"]
    replay = Replay([sys.executable, "-s", "-E", str(PROGRAM)])
    app = server.create_app(token, engine=engine, on_quit=done.set, other=live.url, updater=updater, replay=replay)
    web = _serve(app, sock, base)
    updater.started_well()
    (base / "resume.json").unlink(missing_ok=True)
    threading.Thread(target=updater.run, name="mia-updates", daemon=True).start()
    if not hosted:
        print(url, flush=True)
    if hosted:
        first = threading.Timer(60, replay.first_run)
        first.daemon = True
        first.start()
    restart = False
    try:
        if live.ready() or old.get("live"):
            live.url()  # real positions need care from the first minute, whichever account is on screen
        while not done.wait(1.0):
            keep_awake(server.app_settings)
            if updater.ready.is_set():
                restart = True
                break
            code = live.process.poll() if live.process else None
            if code == QUIT_ALL:
                break
            if code is not None and live.ready():
                print(f"LIVE account ended with code {code}; starting it again", flush=True)
                time.sleep(5)
                live.url()
            if (base / "close").exists():  # the installer asks MIA to close
                break
    finally:
        resume = {"port": port, "token": token, "live": [live.port, live.token] if live.running() else None}
        replay.stop()
        live.close()
        _finish(engine)
        (base / "running.json").unlink(missing_ok=True)
        (base / "close").unlink(missing_ok=True)
        web.should_exit = web.force_exit = True
        time.sleep(0.3)
        sock.close()
        lock.close()
    if restart:
        (base / "resume.json").write_text(json.dumps(resume))
        return RESTART
    return 0


def start() -> int:
    try:
        return main()
    except Exception:
        traceback.print_exc()  # the window shows where this log is
        return 1


if __name__ == "__main__":
    raise SystemExit(start())

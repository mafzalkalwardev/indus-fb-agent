"""Run the local dashboard on an available loopback port."""
import os
import secrets
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from dotenv import load_dotenv
from werkzeug.serving import make_server

from dashboard import make_app
from operations import backup, lock
from http.client import HTTPConnection
import time
from store import Store


def daily(path):
    db = Store(path)
    try:
        backup(db)
        db.set("backup_error", None)
    except Exception:
        db.set("backup_error", "Backup failed. Check disk space and folder access.")
    try:
        day = db.local().date().isoformat()
        if db.get("cleanup_day") != day:
            db.cleanup(Path(path).parent / "shots")
            db.set("cleanup_day", day)
            db.set("cleanup_error", None)
    except Exception:
        db.set("cleanup_error", "Retention cleanup failed. Check folder access.")
    finally:
        db.conn.close()


def maintain(path, done):
    while not done.wait(300):
        daily(path)


def main():
    os.chdir(Path(__file__).resolve().parent)
    load_dotenv(".env")
    path = Path("state/agent.sqlite")
    path.parent.mkdir(exist_ok=True)
    record = path.with_name("dashboard.port")
    try:
        with lock("dashboard"):
            record.unlink(missing_ok=True)
            try:
                serve(path, record)
            finally:
                record.unlink(missing_ok=True)
    except RuntimeError as exc:
        if str(exc) != "dashboard already in use":
            raise
        for _ in range(50):
            url = existing(record)
            if url:
                print("Dashboard already running.", url)
                if "--test" not in sys.argv:
                    webbrowser.open(url)
                return
            time.sleep(0.1)
        raise RuntimeError("Dashboard is starting or unresponsive. Check its window.") from None


def existing(record):
    from http.client import HTTPException
    try:
        port, marker = record.read_text("ascii").split()
        if not 0 < int(port) <= 65535:
            return None
        conn = HTTPConnection("127.0.0.1", int(port), timeout=0.5)
        try:
            conn.request("GET", "/")
            response = conn.getresponse()
            if response.status == 200 and response.getheader("X-Indus-Instance") == marker:
                return f"http://127.0.0.1:{int(port)}/"
        finally:
            conn.close()
    except (OSError, ValueError, HTTPException):
        return None


def serve(path, record):
    key = path.with_name("dashboard.token")
    if not key.exists():
        key.write_text(secrets.token_urlsafe(36), encoding="ascii")
    token = key.read_text("ascii").strip()
    if len(token) < 32:
        raise ValueError("Invalid dashboard key")
    app = make_app(path, token)
    marker = secrets.token_hex(16)

    @app.after_request
    def identify(response):
        response.headers["X-Indus-Instance"] = marker
        return response

    server = make_server("127.0.0.1", 0, app, threaded=True)
    url = f"http://127.0.0.1:{server.server_port}/"
    done = threading.Event()
    daily(path)
    threading.Thread(target=maintain, args=(path, done), daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=5) as response:
            if response.status != 200:
                raise RuntimeError("Dashboard did not respond")
        record.write_text(f"{server.server_port} {marker}", encoding="ascii")
        print("Dashboard verified. Keep this window open.", url)
        print("Unlock using state/dashboard.token")
        if "--test" not in sys.argv:
            webbrowser.open(url)
            done.wait()
    except KeyboardInterrupt:
        pass
    finally:
        done.set()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()

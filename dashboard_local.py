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
from operations import backup
from store import Store


def daily(path):
    db = Store(path)
    try:
        backup(db)
        db.set("backup_error", None)
    except Exception:
        db.set("backup_error", "Backup failed. Check disk space and folder access.")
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
    key = path.with_name("dashboard.token")
    if not key.exists():
        key.write_text(secrets.token_urlsafe(36), encoding="ascii")
    token = key.read_text("ascii").strip()
    if len(token) < 32:
        raise ValueError("Invalid dashboard key")
    server = make_server("127.0.0.1", 0, make_app(path, token), threaded=True)
    url = f"http://127.0.0.1:{server.server_port}/"
    done = threading.Event()
    daily(path)
    threading.Thread(target=maintain, args=(path, done), daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=5) as response:
            if response.status != 200:
                raise RuntimeError("Dashboard did not respond")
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

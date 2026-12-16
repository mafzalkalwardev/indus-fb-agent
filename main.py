"""Windows launch entry point. No browser opens for offline commands."""

import argparse
import importlib.util
import json
import os
import shutil
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv

from agent import Agent
from browser import BASE, Browser, check
from channels import Telegram
from governor import blocked
from language import Model
from operations import (
    EDITABLE,
    backup,
    change_phase,
    checklist,
    enforce,
    import_labels,
    lock,
    logging_setup,
    missing,
    validate_config,
)
from operations import evaluate as run_evaluation
from store import Store, config
from worker import Worker

KEYS = ("LLM_URL", "LLM_MODEL", "LLM_KEY", "OWNER_ID", "TELEGRAM_TOKEN")


def evaluate(a, file, real=False):
    import_labels(a.db, Path(file).read_text(encoding="utf-8-sig"))
    report = run_evaluation(a.db, a.model, real)
    print(json.dumps(report["metrics"], indent=2))
    print("Gate passed" if report["passed"] else "Gate not met")
    return report["passed"]


def chrome_installed():
    return bool(
        shutil.which("chrome")
        or any(
            (Path(os.getenv(k, "")) / "Google/Chrome/Application/chrome.exe").is_file()
            for k in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)")
        )
    )


@contextmanager
def browser_session(db):
    from playwright.sync_api import sync_playwright

    with lock("worker"), sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(Path("state/chrome").resolve()),
            channel="chrome",
            headless=False,
            args=["--disable-save-password-bubble"],
        )
        try:
            if len(ctx.pages) > 1:
                b = Browser(ctx.pages[0], db)
                try:
                    shot = b.shot()
                except Exception:
                    shot = "unavailable"
                db.stop("Unexpected tabs • " + shot)
                raise RuntimeError("unexpected extra tabs")
            yield Browser(ctx.pages[0] if ctx.pages else ctx.new_page(), db)
        finally:
            ctx.close()


def doctor(a):
    db = a.db
    fail = []
    db.set("doctor", False)

    def test(label, good):
        print(("OK   " if good else "FAIL ") + label)
        if not good:
            fail.append(label)

    test("Python 3.12+", sys.version_info >= (3, 12))
    test("Playwright", importlib.util.find_spec("playwright") is not None)
    test("Chrome channel", chrome_installed())
    for k in KEYS:
        test(k + " set", bool(os.getenv(k)))
    for k in ["SHEET_ID", "GOOGLE_APPLICATION_CREDENTIALS"]:
        print(k, "set" if os.getenv(k) else "optional, absent")
    if os.getenv("SHEET_ID"):
        try:
            test(
                "Sheets credentials file",
                importlib.util.find_spec("google.oauth2.service_account") is not None
                and Path(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]).is_file(),
            )
        except Exception:
            test("optional Sheets dependencies", False)
    for k in EDITABLE:
        try:
            validate_config(k, config(k))
            test(k + ".yaml", True)
        except Exception:
            test(k + ".yaml", False)
    test(
        "Baseline limits and schema",
        bool(
            validate_config("limits", config("baseline"))
            and validate_config("company", config("schema"))
        ),
    )
    test(
        "No active stop or pause", not db.get("stop") and db.get("pause", 0) <= db.now()
    )
    test("Manual login recorded", db.get("login"))
    group = db.one("select * from groups where status='joined' order by last_visit,id")
    test("Registered group", bool(group))
    if fail:
        return 1
    enforce(db, db.l, True)
    try:
        t = Telegram(a)
        result = t.call(
            "sendMessage",
            chat_id=t.owner,
            text="Indus doctor • Telegram delivery check. No Facebook action submitted.",
        )
        if result["chat"]["id"] != t.owner:
            raise ValueError()
        db.set("channel_ok", True)
        db.set("telegram_at", db.now())
        test("Telegram sent", True)
    except Exception:
        test("Telegram delivery", False)
    try:
        value = a.model.ask(
            "Respond with JSON containing the single boolean key ok set to true.",
            "health",
        )
        test("Model response", value.get("ok") is True)
    except Exception:
        test("Model response", False)
    if fail:
        return 1
    with browser_session(db) as b:
        reason = blocked(db, "diagnostic", group)
        if reason:
            print("Doctor deferred by governor •", reason)
            return 1
        db.log("one read-only diagnostic", group["id"], "visit", "start")
        try:
            rows = b.feed(group, diagnostic=True)
            if not b.p.locator(
                '[role="navigation"],[aria-label="Account"],[aria-label="Cuenta"]'
            ).count():
                raise ValueError()
            test("Saved session appears logged in", True)
            found = sum(
                r.get(k) is not None and r.get(k) != ""
                for r in rows
                for k in ("url", "author_name", "text", "posted_at", "comments")
            )
            print(
                "Selector fields",
                found,
                "/",
                len(rows) * 5,
                "across",
                len(rows),
                "posts",
            )
            if not rows or found != len(rows) * 5:
                raise ValueError()
            db.run("update groups set last_visit=? where id=?", db.now(), group["id"])
            db.log("Read-only diagnostic", group["id"], "doctor", "ok")
        except Exception:
            try:
                shot = b.shot()
            except Exception:
                shot = "unavailable"
            db.stop("Doctor • session or selectors failed • " + shot)
            try:
                t.call(
                    "sendMessage",
                    chat_id=t.owner,
                    text="Indus doctor stopped. Inspect Facebook and selectors manually before resuming.",
                )
            except Exception:
                pass
            print(
                "FAIL session or selectors look broken. Inspect state/shots. Explicit resume required."
            )
            return 1
    db.set("doctor", True)
    print(
        "Read-only diagnostics passed. Real classification accuracy remains unverified."
    )
    return 0


def run(a):
    from dashboard import serve

    db = a.db
    with lock("service"):
        server = serve(background=True)
        try:
            while True:
                if not db.get("phase", 0):
                    db.set("heartbeat", 0)
                    backup(db)
                    time.sleep(5)
                    continue
                if any(not os.getenv(k) for k in KEYS):
                    raise ValueError("missing credentials")
                t = Telegram(a)
                if db.get("stop") or db.get("pause", 0) > db.now():
                    try:
                        t.poll()
                    except Exception:
                        db.log(
                            "Telegram unavailable", None, "channel", "error", "error"
                        )
                    time.sleep(5)
                    continue
                enforce(db, config("limits"), True)
                with browser_session(db) as b:
                    try:
                        Worker(a, b, t).loop()
                    finally:
                        db.set("heartbeat", 0)
        finally:
            server.shutdown()


def main():
    os.chdir(Path(__file__).resolve().parent)
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Indus • local outreach agent")
    p.add_argument(
        "cmd",
        nargs="?",
        default="demo",
        choices="demo dry-run dashboard login doctor status run stop pause resume phase advance eval evaluate backup group groups leads queue delete-lead setup".split(),
    )
    p.add_argument("value", nargs="?")
    p.add_argument("--demo", action="store_true")
    p.add_argument("--confirm", action="store_true")
    p.add_argument("--auto-replies", action="store_true")
    args = p.parse_args()
    cmd = args.cmd
    if cmd == "dry-run":
        from demo import monitor

        monitor()
        return 0
    if cmd in ("demo", "dry-run"):
        from demo import run as simulate

        simulate()
        return 0
    if args.demo and cmd != "dashboard":
        p.error("--demo is available only for dashboard")
    if not args.demo:
        load_dotenv(".env")
        for old, new in [
            ("LLM_KEY", "GROQ_API_KEY"),
            ("TELEGRAM_TOKEN", "TELEGRAM_BOT_TOKEN"),
            ("OWNER_ID", "TELEGRAM_CHAT_ID"),
        ]:
            if not os.getenv(old) and os.getenv(new):
                os.environ[old] = os.environ[new]
    logging_setup()
    if cmd == "dashboard":
        from dashboard import serve

        serve(args.demo)
        return 0
    db = Store("state/agent.sqlite")
    a = Agent(db, Model(db), config("company"))
    if cmd in ("status", "pause", "stop", "resume"):
        print(a.command(cmd + " " + (args.value or "")))
        if cmd == "status":
            print("Incomplete fields:", ", ".join(missing(a.profile)) or "none")
            for name, value, ok in checklist(db):
                print("[x]" if ok else "[ ]", name, value)
        return 0
    if cmd == "backup":
        print(backup(db, True))
        return 0
    if cmd == "doctor":
        return doctor(a)
    if cmd == "run":
        return run(a)
    if cmd == "login":
        with browser_session(db) as b:
            b.p.goto(BASE, wait_until="domcontentloaded")
            input(
                "Log in manually in Chrome. Decline password saving. Press Enter here after login. "
            )
            check(b.p)
            db.set("login", True)
            db.set("doctor", False)
        return 0
    if cmd == "setup":
        if not args.confirm:
            p.error("Use --confirm for a Telegram test")
        t = Telegram(a)
        t.call("sendMessage", chat_id=t.owner, text="Indus • Telegram connection test")
        db.set("channel_ok", True)
        return 0
    if cmd == "group":
        from dashboard import add_group

        if not args.confirm:
            p.error("Confirm prior membership with --confirm")
        add_group(db, args.value)
        return 0
    if cmd in ("groups", "leads", "queue"):
        for r in db.all(
            {
                "queue": "select * from actions where status in ('pending','approved','failed')",
                "leads": "select l.*,p.url from leads l join posts p on l.post_id=p.id",
                "groups": "select id,name,url,score,status,promo_policy,reason,last_visit from groups",
            }[cmd]
        ):
            print(r)
        return 0
    if cmd == "delete-lead":
        if not args.confirm:
            p.error("Requires --confirm")
        db.run("delete from leads where id=?", int(args.value))
        db.set("sync", 0)
        return 0
    if cmd in ("eval", "evaluate"):
        if (
            not args.confirm
            and input(
                "Use real owner-labeled data and send texts to configured provider? Type YES: "
            )
            != "YES"
        ):
            return 1
        with lock("evaluation"):
            return 0 if evaluate(a, args.value, True) else 1
    if cmd in ("phase", "advance"):
        n = int(args.value)
        up = n > db.get("phase", 0)
        if up:
            failed = [name for name, value, ok in checklist(db) if not ok]
            if failed:
                print("Phase blocked •", ", ".join(failed))
                return 1
        typed = input(f"Confirm all PRD criteria. Type {n} to advance: ") if up else ""
        opt = args.auto_replies or (
            n == 4 and input("Type AUTO to opt in to automatic replies: ") == "AUTO"
        )
        change_phase(db, n, typed, opt)
        print("Phase", n)
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
    except RuntimeError as exc:
        sys.exit(
            str(exc)
            if "already in use" in str(exc)
            else "Startup failed. Check Chrome and the profile."
        )
    except Exception as exc:
        sys.exit(
            "Stopped • "
            + type(exc).__name__
            + " • check configuration, phase requirements, provider access and profile lock."
        )

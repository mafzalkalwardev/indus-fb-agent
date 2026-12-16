import argparse
import csv
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from agent import Agent
from browser import BASE, Browser, canonical
from channels import Telegram
from governor import DAY
from language import CATEGORIES, Model, complete, version
from store import Store, config
from worker import Worker, gate


def evaluate(a, file):
    db = a.db
    db.set("eval", None)
    with open(file, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows or any(
        r["category"] not in CATEGORIES
        or r["language"] not in ["en", "es"]
        or not r["text"].strip()
        for r in rows
    ):
        raise ValueError("labels")
    if len({r["text"].strip().casefold() for r in rows}) != len(rows):
        raise ValueError("duplicate examples")
    for row in rows:
        row["positive"] = row["category"] == "driver_needs_load"
        c = a.model.classify(row["text"])
        row["pred"] = (
            c["category"] == "driver_needs_load"
            and c["confidence"] >= 0.8
            and c["language"] in ("en", "es")
        )
    ok = True
    for lang in ["en", "es", "all"]:
        subset = [r for r in rows if lang == "all" or r["language"] == lang]
        tp = sum(r["positive"] and r["pred"] for r in subset)
        precision = tp / max(1, sum(r["pred"] for r in subset))
        recall = tp / max(1, sum(r["positive"] for r in subset))
        print(f"{lang} n={len(subset)} precision={precision:.2%} recall={recall:.2%}")
        ok &= (
            precision >= 0.9
            if lang == "all"
            else len(subset) >= 100
            and tp > 0
            and any(not r["positive"] for r in subset)
        )
    if ok:
        db.set("eval", version())
    return ok


def limits(db):
    l = db.l
    old = db.get("limits", config("baseline"))

    def relaxed(old, l):
        return (
            any(l["caps"][k] > v for k, v in old["caps"].items())
            or any(
                l[k] < old[k]
                for k in [
                    "start",
                    "comment_minutes",
                    "post_minutes",
                    "author_days",
                    "promo_days",
                    "join_score",
                ]
            )
            or any(
                l[k] > old[k]
                for k in ["end", "per_group", "max_comments", "fresh_hours"]
            )
            or l["dwell"][0] < old["dwell"][0]
        )

    if relaxed(old, l):
        from datetime import timedelta

        if any(
            not db.get("coverage" + (db.local().date() - timedelta(days=d)).isoformat())
            for d in range(1, 15)
        ) or db.count("events", "action='stop' and ts>=?", db.now() - 14 * DAY):
            raise SystemExit("Need 14 clean monitored days to relax limits")
    if (
        not 0 <= l["start"] < l["end"] <= 24
        or min(
            *l["caps"].values(),
            l["per_group"],
            l["comment_minutes"],
            l["post_minutes"],
            l["promo_days"],
            l["author_days"],
            *l["dwell"],
        )
        <= 0
    ):
        raise SystemExit("Invalid limits")
    db.set("limits", l)


def main():
    os.chdir(Path(__file__).resolve().parent)
    sys.stdout.reconfigure(encoding="utf8")
    p = argparse.ArgumentParser(description="Indus outreach • offline by default")
    p.add_argument(
        "cmd",
        nargs="?",
        default="demo",
        choices=[
            "demo",
            "dry-run",
            "status",
            "setup",
            "login",
            "group",
            "evaluate",
            "advance",
            "run",
            "queue",
            "leads",
            "groups",
            "delete-lead",
        ],
    )
    p.add_argument("value", nargs="?")
    p.add_argument("--confirm", action="store_true")
    p.add_argument("--auto-replies", action="store_true")
    args = p.parse_args()
    cmd = args.cmd
    if cmd in ["demo", "dry-run"]:
        from demo import run

        return run()
    Path("state").mkdir(exist_ok=True)
    load_dotenv(".env")
    db = Store("state/agent.sqlite")
    profile = config("company")
    a = Agent(db, Model(db), profile)
    missing = [
        k
        for k in ["OWNER_ID", "TELEGRAM_TOKEN", "LLM_URL", "LLM_KEY", "LLM_MODEL"]
        if not os.getenv(k)
    ]
    if cmd == "status":
        print(db.status())
        print(
            "Company complete:",
            complete(profile),
            "| missing settings:",
            ", ".join(missing) or "none",
            "| evaluation:",
            db.get("eval") == version(),
        )
        for g in db.all("select name,last_visit from groups where status='joined'"):
            print(
                g["name"],
                str(round((db.now() - g["last_visit"]) / 60)) + " minutes ago"
                if g["last_visit"]
                else "(never visited)",
            )
        return
    if cmd in ("leads", "groups", "queue"):
        for r in db.all(
            {
                "queue": "select * from actions where status in ('pending','approved','failed')",
                "leads": "select l.*,p.url from leads l join posts p on l.post_id=p.id",
                "groups": "select id,name,url,score,status,promo_policy,reason from groups",
            }[cmd]
        ):
            print(r)
        return
    if cmd == "delete-lead" and args.confirm:
        db.run("delete from leads where id=?", int(args.value))
        db.set("sync", 0)
        return
    if cmd == "group":
        url = canonical(args.value)
        if not args.confirm:
            raise SystemExit("Use --confirm for a group you already joined")
        db.run(
            "insert or ignore into groups(name,url,status,joined_at) values(?,?,'joined',?)",
            url.split("/")[-1],
            url,
            db.now(),
        )
        return
    if cmd == "evaluate":
        if not args.confirm:
            raise SystemExit(
                "Use --confirm to send labeled text to the configured model"
            )
        return 0 if evaluate(a, args.value) else 1
    if cmd == "setup":
        if not args.confirm:
            raise SystemExit("Use --confirm to send a Telegram test to OWNER_ID")
        t = Telegram(a)
        t.call(
            "sendMessage",
            chat_id=t.owner,
            text="Indus connected. Reply status within 2 minutes.",
        )
        import time

        db.set("channel_ok", False)
        for _ in range(60):
            t.poll()
            if db.get("channel_ok"):
                print("Telegram verified")
                return
            time.sleep(2)
        raise SystemExit("No owner reply")
    if cmd == "advance":
        n = int(args.value)
        if not args.confirm or (n == 4 and not args.auto_replies):
            raise SystemExit(
                "Confirm the PRD criteria with --confirm and add --auto-replies for phase 4"
            )
        if (
            missing
            or not complete(profile)
            or not db.get("login")
            or not db.count("groups", "status='joined'")
            or not Path("eval/labels.csv").exists()
        ):
            raise SystemExit(
                "Finish configuration, login, group registration and start eval/labels.csv"
            )
        with open("eval/labels.csv", encoding="utf-8-sig", newline="") as f:
            if not any(
                r.get("text", "").strip()
                and r.get("category") in CATEGORIES
                and r.get("language") in ["en", "es"]
                for r in csv.DictReader(f)
            ):
                raise SystemExit("Start the owner labels with at least one valid row")
        why = gate(db, n)
        if why:
            raise SystemExit(why)
        db.set("phase_start", db.now())
        db.set("opt_in", n == 4)
        db.set("phase", n)
        db.log("owner advanced to " + str(n))
        return
    if cmd not in ("login", "run"):
        raise SystemExit("Requires --confirm")
    if cmd == "run":
        if not db.get("phase") or missing or not complete(profile):
            raise SystemExit("Phase 0 or missing settings")
        limits(db)
        if db.get("phase") >= 2 and db.get("eval") != version():
            raise SystemExit("Evaluation missing for current model and prompt")
    if os.name == "nt":
        import msvcrt

        lock = open("state/worker.lock", "a+b")
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            str(Path("state/chrome").resolve()),
            channel="chrome",
            headless=False,
            args=["--disable-save-password-bubble"],
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            if cmd == "login":
                page.goto(BASE)
                input(
                    "Sign in manually, decline password saving and press Enter here when ready. "
                )
                from browser import check

                check(page)
                db.set("login", True)
                return
            Worker(a, Browser(page, db), Telegram(a)).loop()
        finally:
            context.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        sys.exit(
            "Stopped • " + type(e).__name__ + " • verify settings and connectivity"
        )

import json
import random
import time
from datetime import timedelta

from browser import Danger, Layout, Questions, check
from channels import mirror
from governor import DAY, blocked
from language import fingerprint, safe, version
from operations import backup, enforce, missing
from store import config


def gate(db, n):
    if n != db.get("phase", 0) + 1 or n not in range(1, 5):
        return "advance one phase at a time"
    if not db.get("channel_ok") or db.get("stop"):
        return "resolve stop and verify Telegram status first"
    if n == 1:
        return
    if db.get("eval") != version():
        return "need passing owner evaluation"
    if n == 2:
        days = 7
        for day in range(1, days + 1):
            date = (db.local().date() - timedelta(days=day)).isoformat()
            if db.get("coverage" + date, 0) < 10:
                return "need seven full days of 10+ monitored groups"
        if not db.get("lead_alert"):
            return "no lead alert confirmed"
    if n == 3:
        rows = db.all(
            "select * from actions where type='comment' and approved_by='owner' and created>=?",
            db.get("phase_start"),
        )
        if (
            len(rows) < 50
            or sum(
                a["draft"] == a["final_text"] and a["status"] in ["approved", "sent"]
                for a in rows
            )
            < 0.7 * len(rows)
            or sum(a["status"] == "sent" for a in rows) < 20
            or not db.count(
                "events", "action='response' and ts>=?", db.get("phase_start")
            )
        ):
            return "need 50 reviews, 70% unedited approvals, 20 sends and response"
    if n == 4:
        if (
            db.now() - db.get("phase_start") < 14 * DAY
            or db.count("groups", "status='joined'") < 20
            or not db.get("tested")
        ):
            return "need 14 days, 20 groups and stop test"
        if any(
            not db.get("coverage" + (db.local().date() - timedelta(days=d)).isoformat())
            for d in range(1, 15)
        ):
            return "need 14 monitored days"
    if db.count(
        "events",
        "action='stop' and message!='manual' and ts>=?",
        db.now() - (14 if n == 4 else 7) * DAY if n != 3 else db.get("phase_start"),
    ):
        return "unclean interval"


def recover(db):
    if db.count("actions", "status='sending'"):
        db.run("update actions set status='failed' where status='sending'")
        db.stop("interrupted send • reconcile manually")


class Worker:
    def __init__(self, a, b, t):
        self.a = a
        self.b = b
        self.t = t
        self.db = a.db

    def send(self, item):
        db = self.db
        a = self.a
        b = self.b
        g = a.group(item["group_id"])
        kind = item["type"]
        gid = g["id"]
        p = db.one("select * from posts where id=?", item["post_id"])
        c = json.loads(p["classification_json"]) if p else None
        if blocked(db, kind, g, p, c):
            return False
        if db.get("phase", 0) < 3 and kind != "comment":
            return False
        if missing(a.profile):
            raise Danger("incomplete profile")
        if fingerprint(a.profile) != item["profile"] or (
            kind != "join" and not safe(item["final_text"], a.profile)
        ):
            raise Danger("changed profile or draft")
        if item["approved_by"] != "owner" and not (
            kind == "comment"
            and db.get("phase") == 4
            and db.get("opt_in")
            and c["confidence"] >= max(0.9, db.l["auto_confidence"])
        ):
            raise Danger("missing approval")
        previous_language = g["language"]
        g = a.inspect(b.about(g["url"]))
        if kind in ("join", "post") and previous_language != g["language"]:
            raise Danger("group language changed")
        if kind == "join" and g["language"] not in ("en", "es"):
            raise Danger("unknown group language")
        if blocked(db, kind, g, p, c):
            return False
        box = b.prepare(item, g, p)
        self.t.poll()
        db.cleanup()
        if blocked(db, kind, a.group(gid), p, c) or not db.count(
            "actions", "id=? and status='approved'", item["id"]
        ):
            return False
        if db.path != ":memory:" and (
            config("limits") != db.l
            or fingerprint(config("company")) != item["profile"]
        ):
            return False
        if (
            db.run(
                "update actions set status='sending' where id=? and status='approved'",
                item["id"],
            ).rowcount
            != 1
        ):
            return False
        db.log("attempt", gid, kind, "start")
        try:
            shot = b.submit(item, g, box)
        except Exception:
            db.run("update actions set status='failed' where id=?", item["id"])
            raise
        db.run("begin immediate")
        try:
            db.run(
                "update actions set status='sent',sent_at=?,screenshot_path=?,final_text=? where id=?",
                db.now(),
                shot,
                item.get("submitted_text", item["final_text"]),
                item["id"],
            )
            if p:
                db.run("update leads set status='replied' where post_id=?", p["id"])
                db.run(
                    "insert or replace into authors_contacted values(?,?,?)",
                    item["actor"],
                    db.now(),
                    "replied",
                )
            if kind == "join":
                db.run("update groups set status='pending' where id=?", gid)
                db.alert(
                    f"Check membership manually. Use joined {gid} or declined {gid} when confirmed."
                )
            db.log("confirmed • " + str(shot), gid, kind, "ok")
            db.alert(f"Sent {kind} #{item['id']} in group {gid}")
            db.run("commit")
        except Exception:
            db.run("rollback")
            raise
        return True

    def tick(self):
        db = self.db
        b = self.b
        a = self.a
        n = db.now()
        if (
            db.get("stop")
            or n < db.get("pause", 0)
            or not db.get("phase")
            or not db.l["start"] <= db.local().hour < db.l["end"]
        ):
            return
        if db.get("phase") >= 2 and db.get("eval") != version():
            raise Danger("classifier changed • evaluate again")
        if (
            n
            - max(
                db.get("cycle", db.get("phase_start", n)),
                db.midnight() + db.l["start"] * 3600,
            )
            > 7200
            and n - db.get("stale", 0) > 7200
        ):
            db.alert("No full cycle in 2 hours")
            db.set("stale", n)
        if n < db.get("next", 0):
            return
        db.set("next", n + random.randint(20, 50))
        if db.get("phase", 0) >= 2 and db.path != ":memory:" and not db.get("report"):
            raise Danger("Current bilingual evaluation required")
        a.drafts()
        for item in db.all(
            "select * from actions where status='approved' order by expires"
        ):
            if self.send(item):
                db.set("next", db.now() + random.randint(20, 50))
                return
        if not blocked(db, "search") and n - db.get("searched", 0) > 5 * 3600:
            q = config("queries")
            i = db.get("query", 0)
            db.log("discovery", None, "search", "start")
            urls = b.search(q[i % len(q)])
            db.set("query", i + 1)
            db.set("searched", n)
            db.set(
                "candidates",
                [u for u in urls if not db.count("groups", "url=?", u)][:5],
            )
            return
        if db.get("phase") >= 3 and db.get("candidates"):
            urls = db.get("candidates")
            a.inspect(b.about(urls[0]))
            db.set("candidates", urls[1:])
            return
        groups = db.all(
            """select g.*,(select count(*) from leads l join posts p on l.post_id=p.id where p.group_id=g.id and l.created_at>?) yield_count from groups g where status='joined'""",
            n - 7 * DAY,
        )
        if not groups:
            return
        groups = [g for g in groups if not blocked(db, "visit", g)]
        if not groups:
            return
        g = max(
            groups,
            key=lambda x: {"high": 1.5, "normal": 1, "low": 0.75}[
                db.get("priority" + str(x["id"]), "normal")
            ]
            * (n - x["last_visit"])
            * (1 + min(x["yield_count"], 10) / 10),
        )
        if blocked(db, "visit", g) or n < db.get("visit_due", 0):
            return
        gid = g["id"]
        if db.get("phase", 0) >= 2 and (
            not g["rules_checked_at"] or n - g["rules_checked_at"] > 14 * DAY
        ):
            a.inspect(b.about(g["url"]), True)
            return
        db.log("feed", gid, "visit", "start")
        for p in b.feed(g):
            if db.get("stop") or db.get("pause", 0) > db.now() or not db.get("phase"):
                return
            a.ingest(g, p)
        db.run("update groups set last_visit=? where id=?", n, gid)
        db.set("facebook_at", db.now())
        db.log("feed", gid, "visit", "ok")
        if not db.count(
            "groups", "status='joined' and last_visit<=?", db.get("cycle", 0)
        ):
            db.set("cycle", db.now())
        db.set(
            "coverage" + db.local().date().isoformat(),
            db.count("groups", "status='joined' and last_visit>=?", db.midnight()),
        )
        db.set("failures", 0)
        remaining = max(
            1,
            db.l["caps"]["visit"]
            - db.count(
                "events", "action='visit' and outcome='start' and ts>=?", db.midnight()
            ),
        )
        # Spread the daily allowance across active hours, including today's first round.
        spacing = (db.l["end"] * 3600 - (n - db.midnight())) / (remaining + 1)
        db.set("visit_due", n + max(0, spacing) * random.uniform(0.94, 1.04))
        db.set("next", db.now() + random.randint(*db.l["dwell"]))

    def loop(self):
        db = self.db
        recover(db)
        while True:
            if not db.get("phase") or db.get("stop") or db.get("pause", 0) > db.now():
                return
            try:
                db.set("heartbeat", db.now())
                db.cleanup()
                backup(db)
                if db.get("day") != str(db.local().date()):
                    db.set("day", str(db.local().date()))
                    db.alert(
                        "Health • "
                        + db.status()
                        + " • previous "
                        + str(
                            db.one(
                                "select * from daily where day<? order by day desc",
                                db.get("day"),
                            )
                        )
                    )
                self.t.poll()
            except Exception as e:
                db.log(type(e).__name__, None, "channel", "error")
                time.sleep(30)
                continue
            try:
                if (
                    not db.get("stop")
                    and db.get("pause", 0) <= db.now()
                    and self.b.p.url != "about:blank"
                ):
                    check(self.b.p)
                if not db.get("stop"):
                    enforce(db, config("limits"), True)
                    self.a.profile = config("company")
                    if db.get("phase", 0) >= 2 and missing(self.a.profile):
                        raise Danger("Incomplete company profile")
                    self.tick()
            except Exception as e:
                try:
                    shot = self.b.shot()
                except Exception:
                    shot = "unavailable"
                why = (
                    (
                        str(e)[:200]
                        if isinstance(e, (Danger, Questions, Layout))
                        else type(e).__name__
                    )
                    + " • "
                    + shot
                )
                db.log(why, None, "worker", "failed", "error")
                if db.count("actions", "status='sending'"):
                    recover(db)
                else:
                    db.stop(why)
            if (
                not db.get("stop")
                and db.get("pause", 0) <= db.now()
                and db.get("sync_retry", 0) < db.now()
            ):
                try:
                    db.summary()
                    mirror(db)
                except Exception:
                    db.alert("Sheet sync failed • retry in 15 min")
                    db.set("sync_retry", db.now() + 900)
            time.sleep(5)

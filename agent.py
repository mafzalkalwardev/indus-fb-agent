import json

from governor import DAY, blocked, eligible, key
from language import DRAFT, complete, fingerprint, options, safe, similar
from store import config


def score(info, r):
    return (
        30 * r["driver_audience"]
        + min(25, max(0, info["activity"]) * 2.5)
        + 10 * (2000 <= info["members"] <= 200000)
        + 10 * (r["language"] in ("en", "es"))
        + {"allowed": 20, "restricted": 10}.get(r["policy"], 0)
        + 5 * r["moderated"]
    )


class Agent:
    def __init__(self, db, model, profile):
        self.db = db
        self.model = model
        self.profile = profile

    def group(self, i):
        return self.db.one("select * from groups where id=?", i)

    def inspect(self, info, joined=False):
        db = self.db
        r = self.model.rules(info["rules"])
        s = score(info, r)
        old = db.one("select * from groups where url=?", info["url"])
        status = old.get(
            "status", "candidate" if s >= db.l["join_score"] else "rejected"
        )
        if joined and status not in ["left", "banned_promo", "rejected", "disabled"]:
            status = "joined"
        if status in ("candidate", "queued") and s < db.l["join_score"]:
            status = "rejected"
        db.run(
            """insert or replace into groups(id,name,url,language,members,privacy,activity,score,status,promo_policy,rules_text,rules_checked_at,joined_at,comments,reason,last_visit) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            old.get("id"),
            info["name"],
            info["url"],
            r["language"],
            info["members"],
            info["privacy"],
            info["activity"],
            s,
            status,
            r["policy"],
            info["rules"],
            db.now(),
            old.get("joined_at") or (db.now() if status == "joined" else None),
            r["comments"],
            "below score threshold" if status == "rejected" else "",
            old.get("last_visit", 0),
        )
        g = db.one("select * from groups where url=?", info["url"])
        if not old and status == "candidate":
            db.alert(
                f"Candidate {g['id']} • {s}/100 • {g['name']} {g['url']} • use join {g['id']}"
            )
        return g

    def ingest(self, g, p, *, local_only=False):
        db = self.db
        if db.count("posts", "url=?", p["url"]):
            return
        c = self.model.classify(p["text"])
        why = eligible(db, p, c)
        db.run("begin immediate")
        try:
            pid = db.run(
                "insert into posts(group_id,url,author_name,text,language,posted_at,seen_at,classification_json,comments,decision) values(?,?,?,?,?,?,?,?,?,?)",
                g["id"],
                p["url"],
                p["author_name"],
                p["text"],
                c["language"],
                p["posted_at"],
                db.now(),
                json.dumps(c),
                p["comments"],
                why,
            ).lastrowid
            if why == "qualified":
                lid = db.run(
                    "insert into leads(post_id,author_name,category,equipment,origin,destination,created_at) values(?,?,?,?,?,?,?)",
                    pid,
                    p["author_name"],
                    c["category"],
                    c["equipment"],
                    c["origin"],
                    c["destination"],
                    db.now(),
                ).lastrowid
                if not local_only:
                    db.alert(
                        f"Lead {lid} • {g['name']} • {p['author_name']} • {c['language']} {c['confidence']}\n{p['url']}\n{p['text'][:550]}\n{c['category']} • {c['reason'][:160]}"
                    )
            elif why == "review" and not local_only:
                db.alert(f"Review only • {p['url']}\n{p['text'][:400]}")
            db.run("commit")
        except Exception:
            db.run("rollback")
            raise
        return why

    def drafts(self):
        if self.db.get("phase", 0) < 2:
            return
        for p in self.db.all(
            """select p.* from posts p join leads l on l.post_id=p.id where l.status='new' and not exists(select 1 from actions where post_id=p.id) and p.posted_at>?""",
            self.db.now() - self.db.l["fresh_hours"] * 3600,
        ):
            self.queue("comment", self.group(p["group_id"]), p)

    def queue(self, kind, g, p=None):
        db = self.db
        gid = g["id"]
        n = db.now()
        c = json.loads(p["classification_json"]) if p else None
        if kind == "join":
            if (
                db.get("phase", 0) < 3
                or db.get("stop")
                or db.now() < db.get("pause", 0)
                or g["language"] not in ("en", "es")
                or g["status"] != "candidate"
                or g["score"] < db.l["join_score"]
            ):
                return "ineligible"
            db.run("update groups set status='queued' where id=?", gid)
            bank = (
                db.get("demo_answers", {"en": {}, "es": {}})
                if db.get("demo")
                else config("answers")
            )[g["language"]]
            draft = json.dumps(bank, ensure_ascii=False, sort_keys=True, indent=2)
            if (
                len(draft) > 2000
                or not complete(self.profile)
                or any(not safe(v, self.profile) for v in bank.values())
            ):
                db.run("update groups set status='candidate' where id=?", gid)
                return "Check answer bank and profile"
        else:
            why = blocked(db, kind, g, p, c)
            if why:
                return why
            choices = options(self.profile, c["language"] if c else g["language"], c)
            if p:
                recent = db.all(
                    "select draft,final_text from actions where type='comment' and group_id=? and created>?",
                    gid,
                    n - DAY,
                )
                choices = [
                    x
                    for x in choices
                    if not any(similar(x, t) for a in recent for t in a.values())
                ]
            else:
                if db.count(
                    "actions",
                    "type='post' and group_id=? and status in ('approved','pending')",
                    gid,
                ):
                    return "already queued"
                last = db.one(
                    "select final_text from actions where type='post' and group_id=? and status='sent' order by sent_at desc",
                    gid,
                )
                choices = [x for x in choices if x != last.get("final_text")]
            if not choices:
                if p and not db.get("review" + str(p["id"])):
                    db.alert("Manual review • no safe unique draft " + p["url"])
                    db.set("review" + str(p["id"]), True)
                return "no safe draft"
            draft = (
                choices[
                    self.model.ask(DRAFT, {"post": p["text"], "options": choices})[
                        "index"
                    ]
                ]
                if p
                else choices[0]
            )
        auto = (
            p
            and db.get("phase") == 4
            and db.get("opt_in")
            and c["confidence"] >= max(0.9, db.l["auto_confidence"])
        )
        i = db.run(
            "insert into actions(type,group_id,post_id,draft,final_text,status,approved_by,created,expires,actor,profile) values(?,?,?,?,?,?,?,?,?,?,?)",
            kind,
            gid,
            p["id"] if p else None,
            draft,
            draft,
            "approved" if auto else "pending",
            "auto" if auto else None,
            n,
            n + (10800 if p else DAY),
            key(p["author_name"]) if p else None,
            fingerprint(self.profile),
        ).lastrowid
        ref = p["url"] + "\n" + p["text"][:450] if p else g["url"]
        db.alert(
            f"{kind} #{i} • {g['name']}\n{ref}\n\n{draft}\n"
            + (
                "Auto-approved"
                if auto
                else f"approve {i} / edit {i} TEXT / skip {i} / block-group {gid}"
            )
        )
        return f"Queued {i}"

    def command(self, text, source="telegram"):
        db = self.db
        db.cleanup()
        cmd, *args = text.strip().split(maxsplit=2)
        cmd = cmd.lower().lstrip("/")
        if cmd == "status":
            return db.status()
        if cmd == "stop":
            db.stop("manual")
            if db.get("stop") == "manual":
                db.set("tested", True)
            return "Stopped"
        if cmd == "resume":
            db.set("stop", None)
            db.set("pause", 0)
            db.set("failures", 0)
            db.log("owner resume", None, "control", "resume")
            return "Resumed"
        if cmd == "pause":
            h = float(args[0])
            if not 0 < h <= 8760:
                return "Invalid hours"
            db.set("pause", db.now() + 3600 * h)
            db.log("owner pause", None, "control", "pause")
            return "Paused"
        i = int(args[0])
        g = self.group(i)
        if cmd in ["join", "promo"] and g:
            return self.queue("join" if cmd == "join" else "post", g)
        if (
            cmd == "resolve-join"
            and g.get("status") == "queued"
            and db.count("actions", "type='join' and status='failed' and group_id=?", i)
        ):
            db.run("update groups set status='pending' where id=?", i)
            db.log("manual join follow-up", i)
            return "Confirm outcome with joined or declined"
        if cmd == "block-group" and g:
            db.run("update groups set status='left' where id=?", i)
            db.run(
                "update actions set status='skipped' where group_id=? and status in ('approved','pending')",
                i,
            )
            db.log(text, i)
            return "Blocked. Leave group manually in Facebook."
        if cmd in ("joined", "declined") and g.get("status") == "pending":
            db.run(
                "update groups set status=?,joined_at=?,reason=? where id=?",
                "joined" if cmd == "joined" else "rejected",
                db.now() if cmd == "joined" else None,
                cmd,
                i,
            )
            streak = db.get("streak", 0) + 1 if cmd == "declined" else 0
            if streak >= 3:
                db.set("join_pause", db.now() + 7 * DAY)
                streak = 0
            db.set("streak", streak)
            db.log(text, i)
            return "Recorded"
        if cmd == "lead":
            state, *notes = args[1].split(maxsplit=1)
            l = db.one("select * from leads where id=?", i)
            if (
                not l
                or state not in "new replied in_conversation signed lost spam".split()
            ):
                return "Invalid lead or state"
            db.run(
                "update leads set status=?,notes=? where id=?",
                state,
                notes[0] if notes else l["notes"],
                i,
            )
            if state in ["lost", "spam", "replied", "in_conversation", "signed"]:
                actor = key(l["author_name"])
                db.run(
                    "update actions set status='skipped' where actor=? and status in ('approved','pending')",
                    actor,
                )
                db.run(
                    "insert or replace into authors_contacted values(?,?,?)",
                    actor,
                    db.now(),
                    "lost"
                    if state in ("lost", "spam")
                    or db.count(
                        "authors_contacted", "author_key=? and outcome='lost'", actor
                    )
                    else state,
                )
            db.log(
                f"lead {i} {state}",
                None,
                "response"
                if state == "in_conversation" and l["status"] != state
                else "lead",
            )
            return "Recorded"
        a = db.one("select * from actions where id=? and status='pending'", i)
        if not a or cmd not in ("approve", "edit", "skip"):
            return "Unknown command or no pending item"
        draft = a["draft"]
        if cmd == "edit":
            draft = args[1]
            if a["type"] == "join":
                try:
                    answers = json.loads(draft)
                    allowed = json.loads(a["draft"])
                except ValueError:
                    return "Use the JSON answer bank"
                if not isinstance(answers, dict) or any(
                    k not in allowed or v != allowed[k] for k, v in answers.items()
                ):
                    return "Only remove answers. Add new answers in settings."
            # Retain the verified contact instruction when the owner edits the body.
            cta = a["draft"].rsplit(". ", 1)[-1]
            if a["type"] != "join" and (
                not draft.endswith(cta) or draft.count(cta) != 1
            ):
                return "Keep the original last sentence, including contact details"
            if a["type"] != "join":
                import re

                body = draft[: -len(cta)]
                if re.search(
                    r"\d{4,}|\b(?:whatsapp|dm|call|llama|rates?|loads? ready|loads? available|cargas disponibles|we have|tenemos|pago|pay|earn|aseguro|te consigo|te garantizo)\b",
                    body,
                    re.I,
                ):
                    return "Unverified claim or extra contact"
            if a["type"] == "comment" and len(draft.split()) > 65:
                return "Keep the reply short"
            if a["type"] != "join" and (
                not safe(draft, self.profile)
                or self.profile["company"]["brand_name"] not in draft
            ):
                return "Unsafe edit or missing brand"
            if a["type"] == "comment" and any(
                similar(draft, r["final_text"])
                for r in db.all(
                    "select final_text from actions where group_id=? and id!=? and type='comment' and created>?",
                    a["group_id"],
                    i,
                    db.now() - DAY,
                )
            ):
                return "Duplicate"
            if (
                a["type"] == "post"
                and db.one(
                    "select final_text from actions where group_id=? and type='post' and status='sent' order by sent_at desc",
                    a["group_id"],
                ).get("final_text")
                == draft
            ):
                return "Duplicate"
        state = "skipped" if cmd == "skip" else "approved"
        result = db.run(
            "update actions set status=?,approved_by='owner',final_text=? where id=? and status='pending' and expires>?",
            state,
            draft,
            i,
            db.now(),
        )
        if result.rowcount != 1:
            return "Already decided or expired"
        if a["type"] == "join" and cmd == "skip":
            db.run("update groups set status='candidate' where id=?", a["group_id"])
        db.run(
            "update history set source=? where action_id=? and status=?",
            source,
            i,
            state,
        )
        db.log(f"{cmd} {i} via {source}", a["group_id"], "decision", state)
        return state

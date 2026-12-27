"""Loopback dashboard. No Facebook worker or provider calls in demo mode."""

import hmac
import json
import re
import secrets
import shutil
import tempfile
import threading
from contextlib import ExitStack, closing
from datetime import datetime, timedelta
from pathlib import Path

import yaml
from flask import Flask, abort, g, jsonify, request, send_file
from werkzeug.serving import make_server

from agent import Agent
from browser import canonical
from demo import FixtureModel
from language import CATEGORIES, Model
from operations import (
    EDITABLE,
    change_phase,
    checklist,
    evaluate,
    import_labels,
    lock,
    missing,
    read_config,
    save_config,
    transaction,
)
from pilot import Monitor, check_ai, facebook_check, sample_ai
from store import Store


def seed(path):
    import sqlite3
    import time

    from demo import setup

    a, _ = setup()
    db = a.db
    db.now = time.time
    n = db.now()
    db.set("demo", True)
    db.set("demo_company", a.profile)
    db.run("delete from groups")
    names = [
        "Texas Owner Operators",
        "Cargas para Camiones",
        "Midwest Reefer Network",
        "Transportistas de Florida",
        "Flatbed Freight USA",
        "Camioneros del Oeste",
    ]
    for i, name in enumerate(names):
        group = a.inspect(
            dict(
                url=f"https://www.facebook.com/groups/demo{i}",
                name=name,
                members=8400 + i * 5130,
                privacy="public",
                activity=18,
                rules="Dispatchers may answer individual requests. No repetitive advertising."
                if i % 2 == 0
                else "Se permiten respuestas a solicitudes de carga. Sin publicidad repetitiva.",
            ),
            i < 5,
        )
        db.run(
            "update groups set language=?,last_visit=? where id=?",
            "es" if i % 2 else "en",
            n - i * 260 - 90 if i < 5 else 0,
            group["id"],
        )
    for i, name in enumerate(
        [
            "Mateo Ruiz",
            "Grace Wilson",
            "Sofía Díaz",
            "Ben Foster",
            "Carla Peña",
            "Sam Morgan",
            "Luis Castro",
            "Hana Brooks",
            "Mario Cruz",
            "Dave Walker",
            "Rosa Lara",
            "Jack Lewis",
        ]
    ):
        es = i % 2 == 0
        gid = (2 if i % 4 == 0 else 4) if es else (1, 3, 5)[i % 3]
        t = n - i * 1850 - 210
        text = (
            "Busco carga para flatbed en Laredo, disponible hoy. ¿Alguna salida hacia Houston?"
            if es
            else "Need a dry van load from Dallas to Memphis today. Ready after 2 pm."
        )
        a.ingest(
            a.group(gid),
            dict(
                text=text,
                author_name=name,
                url=f"https://www.facebook.com/groups/demo{gid - 1}/posts/{i + 1}",
                posted_at=n - 180,
                comments=i % 4,
            ),
        )
        db.run("update posts set posted_at=?,seen_at=? where id=?", t - 100, t, i + 1)
        db.run(
            "update leads set created_at=?,destination=?,status=? where id=?",
            t,
            "Houston" if es else "Memphis",
            "new" if i < 4 else ["replied", "in_conversation", "signed", "lost"][i % 4],
            i + 1,
        )
        db.log("Classified • " + name, gid, "classifier", "qualified")
        if i < 3 or i == 5:
            from language import options

            p = db.one("select * from posts where id=?", i + 1)
            draft = options(
                a.profile, p["language"], json.loads(p["classification_json"])
            )[0]
            db.run(
                "insert into actions(type,group_id,post_id,draft,final_text,status,created,expires,sent_at,actor) values('comment',?,?,?,?,?,?,?,?,?)",
                gid,
                i + 1,
                draft,
                draft,
                "pending" if i < 3 else "sent",
                t,
                t + 10800,
                t + 800 if i == 5 else None,
                name.lower(),
            )
    for i in range(18):
        db.run(
            "insert into events(ts,level,action,outcome,message,group_id) values(?,'info','visit','start','Feed opened',?)",
            n - 400 * i,
            i % 5 + 1,
        )
    for k, v in dict(
        cycle=n - 450,
        visit_due=n + 310,
        heartbeat=n,
        telegram_at=n - 24,
        llm_at=n - 42,
        facebook_at=n - 65,
        backup_at=n - 8600,
        channel_ok=True,
    ).items():
        db.set(k, v)
    db.set("tokens" + db.local().strftime("%Y-%m"), 123840)
    db.run("delete from outbox")
    target = sqlite3.connect(path)
    db.conn.backup(target)
    target.close()
    db.conn.close()


def overview(db):
    n = db.now()
    day = db.midnight()
    l = db.l
    phase = db.get("phase", 0)
    stop = db.get("stop")
    active = l["start"] <= db.local().hour < l["end"]
    state = (
        "HARD-STOPPED"
        if stop and stop != "manual"
        else "STOPPED"
        if stop
        else "PAUSED"
        if db.get("pause", 0) > n
        else "RUNNING"
        if db.get("demo") or n - db.get("heartbeat", 0) < 120
        else "STOPPED"
    )
    usage = {}
    for k in ["visit", "comment", "post", "join"]:
        count = (
            db.count("events", "action='visit' and outcome='start' and ts>=?", day)
            if k == "visit"
            else db.count("actions", "type=? and sent_at>=?", k, day)
        )
        usage[k] = [count, l["caps"][k]]
    usage["tokens"] = [
        db.get("tokens" + db.local().strftime("%Y-%m"), 0),
        l["monthly_tokens"],
    ]
    last = {
        "Posts seen": db.count("posts", "seen_at>=?", n - 86400),
        "Leads qualified": db.count("leads", "created_at>=?", n - 86400),
        "Errors": db.count(
            "events", "ts>=? and level in ('error','critical')", n - 86400
        ),
    }
    for label, condition in [
        ("Approved", "status in ('approved','sent','sending')"),
        ("Skipped", "status='skipped'"),
        ("Expired", "status='expired'"),
    ]:
        last[label] = db.count(
            "history h join actions a on a.id=h.action_id",
            "a.type='comment' and h.status=? and h.ts>=?",
            label.lower(),
            n - 86400,
        ) + db.count(
            "actions",
            "type='comment' and created>=? and not exists (select 1 from history where action_id=actions.id) and "
            + condition,
            n - 86400,
        )
    health = {
        k: db.get(v)
        for k, v in [
            ("Facebook", "facebook_at"),
            ("Telegram", "telegram_at"),
            ("LLM", "llm_at"),
            ("Backup", "backup_at"),
        ]
    }
    health["Disk"] = f"{shutil.disk_usage('.').free / 2**30:.1f} GB free"
    next_visit = max(
        db.get("next", 0),
        db.get("visit_due", 0),
        db.get("pause", 0),
        (
            db.one("select min(last_visit) t from groups where status='joined'").get(
                "t"
            )
            or 0
        )
        + l["refresh_minutes"] * 60,
        n,
    )
    if usage["visit"][0] >= usage["visit"][1] or not active:
        next_visit = max(
            next_visit,
            (
                db.local().replace(hour=l["start"], minute=0, second=0, microsecond=0)
                + timedelta(
                    days=int(
                        db.local().hour >= l["end"]
                        or usage["visit"][0] >= usage["visit"][1]
                    )
                )
            ).timestamp(),
        )
    return dict(
        state=state,
        reason=stop,
        phase=phase,
        active=active,
        cycle=db.get("cycle"),
        next=next_visit if phase and not stop else None,
        usage=usage,
        health=health,
        last=last,
        limits=l,
        queue=db.count("actions", "status='pending'"),
        total=db.count("posts"),
        demo=db.get("demo", False),
        pause=db.get("pause", 0),
        now=n,
    )


def monitor_due(db, info, group):
    if info["reason"] or group.get("status") != "joined":
        return None
    limits = db.l
    due = max(info["now"], info["pause"],
              (group.get("last_visit") or 0) + limits["refresh_minutes"] * 60)
    local = datetime.fromtimestamp(due, db.zone)
    used, cap = info["usage"]["visit"]
    if used >= cap and local.date() == db.local().date():
        local = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if local.hour >= limits["end"]:
        local = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if local.hour < limits["start"]:
        local = local.replace(hour=limits["start"], minute=0, second=0, microsecond=0)
    return local.timestamp()


def fetch(db, page):
    if page == "overview":
        return db.all(
            "select action,outcome,ts,group_id,message from events order by ts desc limit 5"
        )
    if page == "review":
        return db.all(
            """select p.seen_at,p.text,p.language,g.name from posts p
               join groups g on g.id=p.group_id
               where p.decision='review' and p.text!=''
               and not exists(select 1 from leads l where l.post_id=p.id)
               order by p.seen_at desc,p.id desc limit 100"""
        )
    if page == "leads":
        rows = db.all(
            """select l.*,p.text,p.language,p.url,p.classification_json,p.group_id,g.name,a.draft,a.final_text,a.approved_by,a.status decision,a.created,a.sent_at,a.id aid,a.expires from leads l join posts p on p.id=l.post_id join groups g on g.id=p.group_id left join actions a on a.post_id=p.id order by l.created_at desc"""
        )
        hist = {}
        for event in db.all(
            "select action_id,status,ts,source from history order by id"
        ):
            hist.setdefault(event["action_id"], []).append(event)
        for row in rows:
            row["history"] = hist.get(row["aid"], [])
        return rows
    if page == "approvals":
        return db.all(
            """select a.id,a.group_id,a.post_id,a.draft,a.type,a.expires,g.name,g.rules_text,g.promo_policy,g.comments,coalesce(p.language,g.language) language,p.author_name,p.text from actions a join groups g on g.id=a.group_id left join posts p on p.id=a.post_id where a.status='pending' order by a.created desc"""
        )
    if page == "groups":
        rows = db.all(
            """select g.*,(select count(*) from posts where group_id=g.id) seen,(select count(*) from posts p join leads l on p.id=l.post_id where p.group_id=g.id) found,(select count(*) from actions where type='comment' and status='sent' and group_id=g.id) replies from groups g order by g.id"""
        )
        for r in rows:
            r.update(
                priority=db.get("priority" + str(r["id"]), "normal"),
                manual=db.get("policy" + str(r["id"]), ""),
            )
        return [
            r for r in rows if r["status"] != "candidate" or db.get("phase", 0) >= 3
        ]
    if page == "activity":
        events = db.all("select * from events order by ts desc")
        for e in events:
            match = re.search(r"state[/\\]shots[/\\](\d+\.png)", e["message"] or "")
            if match:
                e["shot"] = match[1]
        sent = db.all(
            "select id,type action,group_id,final_text message,sent_at ts,screenshot_path from actions where status='sent' order by sent_at desc"
        )
        for r in sent:
            r.update(
                level="info",
                outcome="sent",
                shot=Path(r.pop("screenshot_path") or "").name,
            )
        return dict(events=events, sent=sent)
    if page == "settings":
        configs = {
            k: yaml.safe_dump(read_config(db, k), sort_keys=False, allow_unicode=True)
            for k in EDITABLE
        }
        return dict(configs=configs, missing=missing(read_config(db, "company")))
    if page == "phase":
        return checklist(db)
    if page == "evaluation":
        return dict(
            count=db.count("labels"),
            report=db.get("report"),
            progress=db.get("progress"),
            running=db.get("evaluating", False),
        )
    abort(404)


def add_group(db, url, name="", lang="auto"):
    if not url.startswith("https://") or lang not in ["auto", "en", "es"]:
        raise ValueError()
    url = canonical(url)
    if db.count("groups", "url=?", url):
        raise ValueError("duplicate")
    db.run(
        "insert into groups(name,url,language,status,joined_at) values(?,?,?,'joined',?)",
        name.strip()[:140] or url.split("/")[-1],
        url,
        lang,
        db.now(),
    )
    db.log("Manual registration", None, "group", "added")


def mutate(db, d):
    op = d["op"]
    i = int(d.get("id", 0))
    v = d.get("value", "")
    a = Agent(
        db, FixtureModel() if db.get("demo") else Model(db), read_config(db, "company")
    )
    if op == "phase":
        change_phase(db, i, v, d.get("opt") is True)
        return "Phase changed"
    if op == "labels":
        if db.get("evaluating"):
            raise ValueError()
        import_labels(db, v)
        return "Labels imported"
    with transaction(db):
        if op in ["resume", "stop", "pause"]:
            if (
                op == "resume"
                and db.get("stop") not in (None, "manual")
                and d.get("checked") is not True
            ):
                raise ValueError()
            if op == "pause":
                h = (
                    (
                        (db.local() + timedelta(days=1))
                        .replace(hour=db.l["start"], minute=0, second=0, microsecond=0)
                        .timestamp()
                        - db.now()
                    )
                    / 3600
                    if v == "tomorrow"
                    else float(v)
                )
                if not 0 < h <= 48:
                    raise ValueError()
                return a.command("pause " + str(h))
            return a.command(op)
        if op in ("approve", "skip", "edit", "block-group", "join", "promo"):
            if op in ("approve", "skip", "edit", "join", "promo") and db.get(
                "phase", 0
            ) < (3 if op in ("join", "promo") else 2):
                raise ValueError()
            return a.command(
                f"{op} {i} " + (v if op == "edit" else ""), source="dashboard"
            )
        if op == "block-author":
            row = db.one(
                "select l.id from leads l join actions a on a.post_id=l.post_id where a.id=? and a.status='pending'",
                i,
            )
            return a.command(f"lead {row['id']} lost")
        if op == "lead":
            if v not in ("new", "replied", "in_conversation", "signed", "lost", "spam"):
                raise ValueError()
            result = a.command(f"lead {i} {v}")
            db.run("update leads set notes=? where id=?", d["notes"][:4000], i)
            return result
        if op == "label":
            if v not in CATEGORIES or db.get("evaluating"):
                raise ValueError()
            row = db.one(
                "select p.text,p.language from posts p join leads l on p.id=l.post_id where l.id=?",
                i,
            )
            if not row["text"]:
                raise ValueError()
            db.run(
                "insert or replace into labels(text,language,category) values(?,?,?)",
                row["text"],
                row["language"],
                v,
            )
            db.set("eval", None)
            db.set("report", None)
        elif op == "group":
            add_group(db, v, d.get("name", ""), d.get("language", "auto"))
        elif op == "config":
            save_config(db, d["name"], yaml.safe_load(v))
        elif op == "priority" and v in ("low", "normal", "high"):
            db.set("priority" + str(i), v)
        elif op == "policy" and v in ("allowed", "restricted", "forbidden", "unclear"):
            db.set("policy" + str(i), v)
        elif op == "disable":
            db.run(
                "update groups set status='disabled' where id=? and status='joined'", i
            )
            db.run(
                "update actions set status='skipped' where group_id=? and status in ('approved','pending')",
                i,
            )
        elif op == "enable":
            db.run(
                "update groups set status='joined' where id=? and status='disabled'", i
            )
        else:
            raise ValueError()
        db.log(
            "Dashboard " + op,
            i if op in ["priority", "policy", "disable", "enable"] else None,
            "dashboard",
            "saved",
        )
        return "Saved"


def make_app(path, token, demo=False):
    app = Flask(__name__, static_folder="static")
    app.json.sort_keys = False
    app.config.update(MAX_CONTENT_LENGTH=2500000)
    csrf = secrets.token_urlsafe(32)

    def connect():
        db = Store(path)
        if bool(db.get("demo")) != demo:
            raise RuntimeError("mode mismatch")
        if demo:
            db.l = read_config(db, "limits")
        return db

    evaluation_lock = "demo-evaluation" if demo else "evaluation"
    try:
        with lock(evaluation_lock):
            initial = connect()
            with closing(initial.conn):
                if initial.get("evaluating"):
                    initial.set("evaluating", False)
                    initial.set("progress", "Interrupted. Run the evaluation again.")
    except RuntimeError as exc:
        if str(exc) != evaluation_lock + " already in use":
            raise

    monitor = Monitor(connect)

    @app.before_request
    def auth():
        if request.host.split(":")[0] != "127.0.0.1":
            abort(403)
        if request.path == "/" or request.path.startswith("/static/"):
            return
        if not hmac.compare_digest(
            request.headers.get("Authorization", "").encode(),
            ("Bearer " + token).encode(),
        ):
            abort(401)
        if request.method != "GET" and (
            request.headers.get("X-CSRF") != csrf
            or request.mimetype != "application/json"
        ):
            abort(403)
        g.db = connect()

    @app.teardown_request
    def close(error):
        if "db" in g:
            g.db.conn.close()

    @app.after_request
    def secure(r):
        r.headers["Cache-Control"] = "no-store"
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        r.headers["Referrer-Policy"] = "no-referrer"
        return r

    @app.get("/")
    def home():
        return app.send_static_file("index.html")

    @app.get("/api/<page>")
    def data(page):
        db = g.db
        info = overview(db)
        gid = monitor.gid
        info["monitor"] = monitor.state if gid is not None else ""
        info["monitorGroup"] = gid
        if info["monitor"]:
            group = db.one("select name,last_visit,status from groups where id=?", gid)
            info["monitorName"] = group.get("name")
            info["next"] = monitor_due(db, info, group)
        elif not demo and not info["phase"] and not info["reason"] and info["pause"] <= info["now"]:
            info["state"] = "READY" if db.get("login") else "LOGIN REQUIRED"
        info["issues"] = {"Facebook": db.get("feed_error"), "LLM": db.get("llm_error"),
                          "Backup": db.get("backup_error")}
        if db.get("cleanup_error"):
            info["issues"]["Backup"] = " ".join(filter(None, [
                db.get("backup_error"), db.get("cleanup_error")
            ]))
        if not demo and not info["phase"]:
            info["health"]["Facebook"] = db.get("feed_at")
            if not db.get("feed_at") and db.count("events", "action='stop' and message like 'Facebook check failed%'"):
                info["issues"]["Facebook"] = db.get("feed_error") or "Previous feed check failed"
            info["health"].pop("Telegram", None)
        return jsonify(csrf=csrf, overview=info, data=fetch(db, page))

    @app.get("/shot/<name>")
    def image(name):
        if demo or not re.fullmatch(r"\d+\.png", name):
            abort(404)
        path = Path("state/shots") / name
        if not path.is_file() or path.is_symlink():
            abort(404)
        return send_file(path.resolve(), mimetype="image/png")

    def run_eval(lease):
        with lease:
            evaluate_labels()

    def evaluate_labels():
        db = connect()
        try:
            evaluate(db, FixtureModel() if demo else Model(db), not demo)
        except Exception:
            db.log("Evaluation failed", None, "evaluation", "error", "error")
            db.set("progress", "Failed. Check provider settings and budget.")
        finally:
            db.set("evaluating", False)
            db.conn.close()

    @app.post("/action")
    def action():
        try:
            d = request.get_json()
            op = d["op"]
            if op == "stop":
                monitor.cancel.set()
            if op in ("testAI", "sampleAI") and demo:
                return jsonify(message="Unavailable in demo mode."), 400
            if op in ("testAI", "sampleAI"):
                message, status = (check_ai if op == "testAI" else sample_ai)(g.db)
                return jsonify(message=message), status
            if op in ("facebookCheck", "scanNow", "startMonitor"):
                if demo or d.get("authorized") is not True or type(d.get("id")) is not int:
                    return jsonify(message="Confirm access to the selected group."), 400
                if op != "facebookCheck" and d.get("share") is not True:
                    return jsonify(message="Confirm permission for AI processing."), 400
                if op == "startMonitor":
                    message, status = monitor.start(g.db, d["id"])
                else:
                    message, status = facebook_check(g.db, d["id"], scan=op=="scanNow")
                return jsonify(message=message), status
            if d["op"] == "evaluate":
                # Acquire before publishing the flag. The worker releases it after cleanup.
                lease = ExitStack()
                try:
                    lease.enter_context(lock(evaluation_lock))
                    with transaction(g.db):
                        if (
                            d.get("checked") is not True
                            or g.db.get("evaluating")
                            or not g.db.count("labels")
                        ):
                            raise ValueError()
                        g.db.set("evaluating", True)
                        g.db.set("report", None)
                        g.db.set("progress", [0, g.db.count("labels")])
                    try:
                        threading.Thread(target=run_eval, args=(lease,), daemon=True).start()
                    except Exception:
                        g.db.set("evaluating", False)
                        raise
                except Exception:
                    lease.close()
                    raise
                return jsonify(message="Evaluation started")
            return jsonify(message=mutate(g.db, d))
        except Exception:
            return jsonify(
                message="Request rejected. Check the fields, phase and safety limits."
            ), 400

    return app


def serve(demo=False, background=False):
    folder = Path("state")
    folder.mkdir(exist_ok=True)
    tokenfile = folder / ("demo.token" if demo else "dashboard.token")
    if not tokenfile.exists():
        tokenfile.write_text(secrets.token_urlsafe(36), encoding="ascii")
    token = tokenfile.read_text(encoding="ascii").strip()
    if len(token) < 32:
        raise ValueError("invalid token file")
    path = folder / "agent.sqlite"
    if demo:
        folder = Path(tempfile.mkdtemp(prefix="indus-demo-"))
        path = folder / "demo.sqlite"
        seed(path)
    app = make_app(path, token, demo)
    server = make_server("127.0.0.1", 8765, app, threaded=True)
    print(f"Open http://127.0.0.1:8765 • copy the key from {tokenfile}", flush=True)
    if background:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server
    try:
        server.serve_forever()
    finally:
        if demo:
            shutil.rmtree(folder, ignore_errors=True)

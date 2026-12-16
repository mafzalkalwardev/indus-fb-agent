"""Shared operating policy for CLI, worker and dashboard."""

import csv
import io
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from governor import DAY, validate
from language import CATEGORIES, complete, version
from store import config


def logging_setup():
    Path("state").mkdir(exist_ok=True)
    logger = logging.getLogger("indus")
    h = RotatingFileHandler(
        "state/monitor.log", maxBytes=1000000, backupCount=5, encoding="utf8"
    )
    h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger.setLevel(logging.INFO)
    logger.addHandler(h)


@contextmanager
def lock(name="profile"):
    path = Path("state", name + ".lock")
    path.parent.mkdir(exist_ok=True)
    with path.open("a+b") as f:
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError(name + " already in use") from None
        yield


def backup(db, force=False, folder=Path("state/backups")):
    day = db.local().date().isoformat()
    if not force and db.get("backup_day") == day:
        return
    folder.mkdir(exist_ok=True, parents=True)
    with lock("backup"):
        dest = folder / (day + ".sqlite")
        tmp = dest.with_suffix(".tmp")
        target = sqlite3.connect(tmp)
        try:
            db.conn.backup(target)
        finally:
            target.close()
        tmp.replace(dest)
        for p in sorted(folder.glob("????-??-??.sqlite"))[:-14]:
            p.unlink()
        db.set("backup_day", day)
        db.set("backup_at", db.now())
        db.log("Daily backup", None, "backup", "ok")
    return dest


def missing(p):
    errors = []

    def walk(x, t, key):
        if type(x) != type(t):
            errors.append(key)
            return
        if isinstance(t, dict):
            for name in t:
                walk(x.get(name), t[name], (key + "." + name).strip("."))
        elif isinstance(t, list):
            if not x and key in (
                "languages",
                "services",
                "equipment_supported",
                "lanes_or_regions",
            ):
                errors.append(key)
            for i, v in enumerate(x):
                walk(v, t[0], f"{key}[{i}]")
        elif isinstance(x, str) and (not x.strip() or "<" in x):
            errors.append(key)

    walk(p, config("schema"), "")
    if not errors and not complete(p):
        errors.append("contact.preferred_cta or languages")
    return errors


EDITABLE = ("limits", "company", "queries", "answers")


def validate_config(name, obj):
    if name not in EDITABLE:
        raise ValueError("config")
    if name == "limits":
        if set(obj) != set(config("baseline")):
            raise ValueError("limits")
        validate(obj)
    elif name == "company":

        def shape(x, t):
            if type(x) != type(t):
                raise ValueError("field type")
            if isinstance(t, dict):
                if set(t) != set(x):
                    raise ValueError("field names")
                for k in t:
                    shape(x[k], t[k])
            if isinstance(t, list):
                for item in x:
                    shape(item, t[0])

        shape(obj, config("schema"))
        if obj["contact"]["preferred_cta"] not in [
            "dm",
            "whatsapp",
            "phone",
            "<dm | whatsapp | phone>",
        ] or sorted(i["code"] for i in obj["languages"]) != ["en", "es"]:
            raise ValueError("contact or languages")
    elif name == "queries":
        if (
            not isinstance(obj, list)
            or not obj
            or not all(isinstance(v, str) and 0 < len(v.strip()) <= 150 for v in obj)
        ):
            raise ValueError(name)
    else:
        if set(obj) != {"en", "es"} or not all(
            isinstance(bank, dict)
            and all(
                isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip()
                for k, v in bank.items()
            )
            for bank in obj.values()
        ):
            raise ValueError(name)
    return obj


def enforce(db, l, save=False):
    validate(l)
    old = db.get("limits", config("baseline"))
    relaxed = (
        any(l["caps"][k] > v for k, v in old["caps"].items())
        or any(
            l[k] < old[k]
            for k in (
                "start",
                "comment_minutes",
                "post_minutes",
                "author_days",
                "promo_days",
                "join_score",
                "refresh_minutes",
                "reply_confidence",
                "auto_confidence",
            )
        )
        or any(
            l[k] > old[k] for k in ("end", "per_group", "max_comments", "fresh_hours")
        )
        or l["dwell"][0] < old["dwell"][0]
    )
    if relaxed and (
        any(
            not db.get("coverage" + (db.local().date() - timedelta(days=d)).isoformat())
            for d in range(1, 15)
        )
        or db.count("events", "action='stop' and ts>=?", db.now() - 14 * DAY)
    ):
        raise ValueError("14 clean monitoring days required before raising limits")
    if save:
        db.set("limits", l)
    db.l = l
    db.zone = ZoneInfo(l["timezone"])


def read_config(db, name):
    if name not in EDITABLE:
        raise ValueError("name")
    if db.get("demo"):
        return (
            db.get(
                "demo_" + name,
                config(
                    "schema"
                    if name == "company"
                    else "baseline"
                    if name == "limits"
                    else name
                ),
            )
            if name not in ("answers", "queries")
            else db.get(
                "demo_" + name,
                {"en": {}, "es": {}}
                if name == "answers"
                else ["owner operator loads", "camioneros cargas"],
            )
        )
    return config(name)


def save_config(db, name, value):
    validate_config(name, value)
    if name == "limits":
        enforce(db, value)
    if name == "company" and db.get("phase", 0) >= 2 and missing(value):
        raise ValueError("incomplete profile")
    if db.get("demo"):
        db.set("demo_" + name, value)
    else:
        path = Path("config", name + ".yaml")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            yaml.safe_dump(value, allow_unicode=True, sort_keys=False), encoding="utf8"
        )
        tmp.replace(path)
    if name == "limits":
        db.set("limits", value)
    if name in ("answers", "company"):
        db.run(
            "update actions set status='skipped' where status in ('pending','approved')"
        )
    db.log("Updated " + name, None, "config", "saved")


def parse_labels(text):
    text = text.lstrip("\ufeff")
    if text.lstrip().startswith("{"):
        import json

        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    else:
        rows = list(csv.DictReader(io.StringIO(text)))
    if not rows or len(rows) > 2000:
        raise ValueError("empty or large")
    clean = []
    seen = set()
    for row in rows:
        body = row["text"].strip()
        lang = row["language"].strip().lower()
        cat = row.get("category") or row.get("expected_category")
        if (
            not body
            or len(body) > 10000
            or lang not in ("en", "es")
            or cat not in CATEGORIES
            or body.casefold() in seen
        ):
            raise ValueError("bad label")
        seen.add(body.casefold())
        clean.append((body, lang, cat))
    return clean


def import_labels(db, text):
    rows = parse_labels(text)
    with transaction(db):
        db.run("delete from labels")
        db.conn.executemany(
            "insert into labels(text,language,category) values(?,?,?)", rows
        )
        db.set("eval", None)
        db.set("report", None)
        db.log("Labels imported", None, "evaluation", str(len(rows)))


@contextmanager
def transaction(db):
    db.run("begin immediate")
    try:
        yield
    except BaseException:
        db.run("rollback")
        raise
    else:
        db.run("commit")


def evaluate(db, model, real=False):
    from language import Model

    rows = db.all("select * from labels order by id")
    if not rows:
        raise ValueError("no labels")
    db.set("eval", None)
    results = {lang: dict(tp=0, fp=0, fn=0, tn=0, n=0) for lang in ("en", "es")}
    errors = []
    for i, r in enumerate(rows):
        if db.get("stop"):
            raise ValueError("stopped")
        c = model.classify(r["text"])
        actual = r["category"] == "driver_needs_load"
        pred = (
            c["category"] == "driver_needs_load"
            and c["confidence"] >= 0.8
            and c["language"] == r["language"]
        )
        m = results[r["language"]]
        m["n"] += 1
        m[("t" if pred == actual else "f") + ("p" if pred else "n")] += 1
        if (
            actual != pred
            or c["language"] != r["language"]
            or c["category"] != r["category"]
        ):
            errors.append(
                dict(
                    text=r["text"],
                    expected=r["category"],
                    predicted=c["category"],
                    language=r["language"],
                    detected=c["language"],
                )
            )
        db.set("progress", [i + 1, len(rows)])
    import json

    synthetic = {
        json.loads(x)["text"].strip().casefold()
        for x in Path("eval/SYNTHETIC.jsonl").read_text(encoding="utf8").splitlines()
    }
    passed = (
        real
        and type(model) is Model
        and not db.get("demo")
        and not any(r["text"].strip().casefold() in synthetic for r in rows)
    )
    for m in results.values():
        m["precision"] = m["tp"] / max(1, m["tp"] + m["fp"])
        m["recall"] = m["tp"] / max(1, m["tp"] + m["fn"])
        passed = (
            passed and m["n"] >= 100 and m["precision"] >= 0.9 and m["tn"] + m["fp"] > 0
        )
    report = dict(metrics=results, errors=errors, passed=bool(passed), ts=db.now())
    db.set("report", report)
    if passed:
        db.set("eval", version())
    db.log(
        "Evaluation complete", None, "evaluation", "passed" if passed else "below gate"
    )
    return report


def checklist(db):
    from worker import gate

    n = db.get("phase", 0) + 1
    start = db.get("phase_start", 0)
    out = []

    def add(label, val, ok):
        out.append([label, str(val), bool(ok)])

    if n == 5:
        return []
    joined = db.count("groups", "status='joined'")
    problem = gate(db, n)
    add("No unresolved stop", db.get("stop") or "Clear", not db.get("stop"))
    add("Telegram connected", db.get("channel_ok", False), db.get("channel_ok"))
    gaps = missing(read_config(db, "company"))
    add("Company profile", f"{len(gaps)} missing", not gaps)
    if n == 1:
        add("Manual login", db.get("login", False), db.get("login"))
        add("Registered groups", f"{joined} / 10", joined >= 10)
        add("Read-only doctor", db.get("doctor", False), db.get("doctor"))
        add("Evaluation set started", db.count("labels"), db.count("labels"))
    else:
        for lang in ["en", "es"]:
            m = (db.get("report") or {}).get("metrics", {}).get(lang, {})
            add(
                lang.upper() + " precision ≥90%",
                f"{m.get('precision', 0):.1%} • {m.get('n', 0)} labels",
                db.get("eval") == version()
                and m.get("precision", 0) >= 0.9
                and m.get("n", 0) >= 100,
            )
        days = 7 if n == 2 else 14
        stops = db.count(
            "events",
            "action='stop' and message!='manual' and ts>=?",
            start if n == 3 else db.now() - days * DAY,
        )
        add("Account warnings", stops, not stops)
        if n in (2, 4):
            count = sum(
                db.get(
                    "coverage" + (db.local().date() - timedelta(days=i)).isoformat(), 0
                )
                >= (10 if n == 2 else 1)
                for i in range(1, days + 1)
            )
            add(
                "Clean monitoring days"
                + (" • 10+ groups" if n == 2 else " at phase 3"),
                f"{count} / {days}",
                count == days and db.now() - start >= days * DAY,
            )
        if n == 2:
            add(
                "Lead alert delivered",
                db.get("lead_alert", False),
                db.get("lead_alert"),
            )
        if n == 3:
            rows = db.all(
                "select * from actions where type='comment' and approved_by='owner' and created>=?",
                start,
            )
            rate = sum(
                r["draft"] == r["final_text"] and r["status"] in ("approved", "sent")
                for r in rows
            ) / max(1, len(rows))
            sent = sum(r["status"] == "sent" for r in rows)
            responses = db.count("events", "action='response' and ts>=?", start)
            add("Reviewed", f"{len(rows)} / 50", len(rows) >= 50)
            add("Unedited approvals ≥70%", f"{rate:.1%}", rate >= 0.7)
            add("Sent", f"{sent} / 20", sent >= 20)
            add("Responses", responses, responses)
        if n == 4:
            add("Joined groups", f"{joined} / 20", joined >= 20)
            add("Stop tested", db.get("tested", False), db.get("tested"))
    if problem:
        add("Worker gate", problem, False)
    return out


def change_phase(db, n, typed="", opt=False):
    with transaction(db):
        old = db.get("phase", 0)
        if not 0 <= n <= 4 or abs(n - old) != 1:
            raise ValueError("one phase at a time")
        if n > old:
            if (
                db.get("demo")
                or typed != str(n)
                or not all(row[2] for row in checklist(db))
                or (n == 4 and not opt)
            ):
                raise ValueError("phase gate")
        else:
            db.run(
                "update actions set status='skipped' where status in ('pending','approved')"
            )
        db.set("phase_start", db.now())
        db.set("opt_in", bool(n == 4 and opt))
        db.set("phase", n)
        db.log(f"Phase {old} to {n}", None, "phase", "changed")

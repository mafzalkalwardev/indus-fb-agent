DAY = 86400


def key(author):
    return " ".join(author.casefold().split())


def eligible(db, p, c):
    l = db.l
    if c["category"] != "driver_needs_load":
        return "ignore"
    if (
        c["language"] not in ("en", "es")
        or c["confidence"] < 0.8
        or c["already_has_dispatcher_signals"]
    ):
        return "review"
    if not 0 <= db.now() - p["posted_at"] < l["fresh_hours"] * 3600:
        return "stale"
    if p["comments"] >= l["max_comments"]:
        return "crowded"
    a = db.one(
        "select * from authors_contacted where author_key=?", key(p["author_name"])
    )
    if a and (
        a["outcome"] == "lost"
        or db.now() - a["last_contacted_at"] < DAY * l["author_days"]
    ):
        return "suppressed"
    return "qualified"


def blocked(db, kind, g=None, p=None, c=None):
    n = db.now()
    l = db.l
    if db.get("stop") or n < db.get("pause", 0):
        return "paused"
    if not l["start"] <= db.local().hour < l["end"]:
        return "inactive"
    if db.get("phase", 0) < dict(visit=1, comment=2, join=3, post=3, search=3)[kind]:
        return "phase"
    if (
        db.count(
            "events", "action=? and outcome='start' and ts>=?", kind, db.midnight()
        )
        >= l["caps"][kind]
    ):
        return "cap"
    if kind == "search":
        return
    if kind == "join":
        if (
            g["status"] != "queued"
            or g["score"] < l["join_score"]
            or n < db.get("join_pause", 0)
            or db.count(
                "events", "group_id=? and action='join' and outcome='start'", g["id"]
            )
        ):
            return "join blocked"
        return
    if g["status"] != "joined":
        return "group unavailable"
    if kind == "visit":
        return
    if not g["rules_checked_at"] or n - g["rules_checked_at"] >= 14 * DAY:
        return "rules stale"
    if db.count(
        "events",
        "action=? and outcome='start' and ts>?",
        kind,
        n - l[kind + "_minutes"] * 60,
    ):
        return "spacing"
    if kind == "post":
        if g["promo_policy"] != "allowed":
            return "policy"
        if db.count(
            "events",
            "group_id=? and action='post' and outcome='start' and ts>?",
            g["id"],
            n - DAY * l["promo_days"],
        ):
            return "cooldown"
    else:
        if not g["comments"]:
            return "policy"
        if (
            db.count(
                "events",
                "group_id=? and action='comment' and outcome='start' and ts>=?",
                g["id"],
                db.midnight(),
            )
            >= l["per_group"]
        ):
            return "group cap"
        why = eligible(db, p, c)
        if why != "qualified":
            return why

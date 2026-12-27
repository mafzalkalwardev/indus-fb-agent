DAY = 86400
CEILINGS = {"visit": 200, "join": 5, "post": 5, "comment": 15}


def validate(l):
    from zoneinfo import ZoneInfo

    ZoneInfo(l["timezone"])
    if set(l["caps"]) != set(CEILINGS) | {"search"}:
        raise ValueError("caps")
    for k, v in l["caps"].items():
        if type(v) != int or not 1 <= v <= CEILINGS.get(k, 2):
            raise ValueError("cap " + k)
    for k in (
        "per_group",
        "comment_minutes",
        "post_minutes",
        "author_days",
        "promo_days",
        "fresh_hours",
        "max_comments",
        "monthly_tokens",
        "refresh_minutes",
        "max_posts_per_visit",
        "join_score",
    ):
        if type(l[k]) != int or l[k] < 1:
            raise ValueError(k)
    if not all(
        type(l[k]) in (float, int) for k in ("auto_confidence", "reply_confidence")
    ):
        raise ValueError("confidence")
    if not (
        l["author_days"] >= 14
        and l["promo_days"] >= 3
        and 0.8 <= l["reply_confidence"] <= l["auto_confidence"] <= 1
        and l["auto_confidence"] >= 0.9
        and l["join_score"] <= 100
        and l["per_group"] <= 15
    ):
        raise ValueError("floor")
    if (
        type(l["start"]) != int
        or type(l["end"]) != int
        or not 0 <= l["start"] < l["end"] <= 24
    ):
        raise ValueError("hours")
    a, b = l["dwell"]
    if type(a) != int or type(b) != int or not 1 <= a <= b <= 3600:
        raise ValueError("dwell")
    return l


def key(author):
    return " ".join(author.casefold().split())


def eligible(db, p, c):
    l = db.l
    import re

    if re.search(
        r"\b(no dispatchers?|do not contact|don.t contact|no soliciting|no despachadores|no me contacten|no quiero despacho|no gracias|no thanks)\b",
        p.get("text", ""),
        re.I,
    ):
        return "suppressed"
    if c["category"] != "driver_needs_load" or c["confidence"] < 0.5:
        return "ignore"
    if (
        c["language"] not in ("en", "es")
        or c["confidence"] < max(0.8, l["reply_confidence"])
        or c["already_has_dispatcher_signals"]
    ):
        return "review"
    if p.get("posted_at") is None or p.get("comments") is None:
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
    try:
        validate(l)
    except (ValueError, TypeError, KeyError):
        return "unsafe configuration"
    if db.get("stop") or n < db.get("pause", 0):
        return "paused"
    local_read = kind in ("facebook_check", "facebook_monitor")
    manual_check = kind == "facebook_check"
    if local_read and db.get("phase", 0) != 0:
        return "phase"
    if not manual_check and not l["start"] <= db.local().hour < l["end"]:
        return "inactive"
    diagnostic = kind == "diagnostic" or local_read
    if diagnostic:
        kind = "visit"
    if (
        not diagnostic
        and db.get("phase", 0)
        < dict(visit=1, comment=2, join=3, post=3, search=3)[kind]
    ):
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
        if n - g.get("last_visit", 0) < l["refresh_minutes"] * 60:
            return "refresh"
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
        if (
            g["promo_policy"] != "allowed"
            or db.get("policy" + str(g["id"]), "allowed") != "allowed"
        ):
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

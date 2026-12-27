"""Explicit, read-only Phase 0 monitoring. No outbound outreach or alert channel."""
import os
import threading

from requests import RequestException

from agent import Agent
from browser import Danger, Layout
from governor import blocked
from language import Model
from operations import enforce, lock


def configured():
    return all(os.getenv(k, "").strip() for k in ("LLM_URL", "LLM_MODEL", "LLM_KEY")) and os.getenv("LLM_URL").startswith("https://")


def provider_error(db, exc):
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status == 404:
        reason = "HTTP 404. Check the model ID, account access and chat endpoint."
    elif status:
        reason = f"AI provider returned HTTP {status}. Check model, key and quota."
    elif isinstance(exc, RequestException):
        reason = "Could not reach the AI provider. Check connectivity."
    elif str(exc) == "budget":
        reason = "Monthly token limit reached."
    else:
        reason = "Invalid AI response. Check model and JSON support."
    db.set("llm_error", reason)
    db.log(reason, None, "ai", "error", "error")
    return reason, 409


def check_ai(db):
    if not configured():
        return "Set LLM_KEY, LLM_MODEL and an HTTPS LLM_URL, then restart.", 409
    try:
        result = Model(db).ask("Return a JSON object with ok set to true.", "health")
        if result.get("ok") is not True:
            raise ValueError()
    except Exception as exc:
        return provider_error(db, exc)
    db.set("llm_at", db.now())
    db.set("llm_error", None)
    return "AI connection verified. No Facebook data sent.", 200


def sample_ai(db):
    """Two synthetic classification checks, without ingesting data or advancing a gate."""
    if not configured():
        return "Configure the model and restart first.", 409
    model = Model(db)
    results = []
    for lang, text in (
        ("en", "I am a truck driver in Dallas. I need a load for my flatbed today."),
        ("es", "Soy camionero en Miami y necesito una carga para mi camión hoy."),
    ):
        try:
            result = model.classify(text)
        except Exception as exc:
            return provider_error(db, exc)
        matched = result["language"] == lang and result["category"] == "driver_needs_load"
        results.append(f"{lang.upper()} {'matched' if matched else 'mismatch'}")
    summary = "Synthetic driver requests: " + ", ".join(results)
    db.log(summary, None, "ai_sample", "checked")
    return summary, 200


def ready(db, gid, scheduled=False):
    if db.get("phase", 0) != 0 or not db.get("login"):
        return None, "This check requires Phase 0 and a recorded manual login."
    group = db.one("select * from groups where id=? and status='joined'", gid)
    if not group:
        return None, "Select a registered, enabled group."
    enforce(db, db.l)
    reason = blocked(db, "facebook_monitor" if scheduled else "facebook_check", group)
    return group, reason


def facebook_check(db, gid, scan=False, scheduled=False):
    from main import browser_session

    if scan and not configured():
        return "Configure the AI provider and restart before scanning.", 409
    group, error = ready(db, gid, scheduled)
    if error:
        return {
            "paused": "Check Facebook manually before resuming.",
            "refresh": f"Wait {db.l['refresh_minutes']} minutes between visits to this group.",
            "cap": "Daily visit limit reached.",
        }.get(error, error), 409
    with browser_session(db) as browser:
        group, error = ready(db, gid, scheduled)
        if error:
            return error, 409
        db.log("Scheduled read" if scheduled else "Manual read", gid, "visit", "start")
        db.run("update groups set last_visit=? where id=?", db.now(), gid)
        try:
            rows = browser.feed(group, diagnostic=True, pilot=True)
            if not browser.p.locator(
                '[role="navigation"],[aria-label="Account"],[aria-label="Cuenta"]'
            ).count():
                raise Layout("missing login indicator")
            if not rows or any(
                row.get(field) in (None, "") for row in rows
                for field in ("url", "author_name", "text")
            ):
                raise Layout("incomplete")
        except Exception as exc:
            if isinstance(exc, Danger):
                detail = "Login, warning or unexpected destination. Inspect Facebook manually."
            elif isinstance(exc, Layout):
                detail = f"Feed issue ({exc}). Check group access and post layout."
            elif type(exc).__name__ == "TimeoutError":
                detail = "Page or post fields timed out."
            else:
                detail = "Browser or group page failed to load."
            db.set("feed_error", detail)
            db.stop(detail)
            return detail, 409
        skipped = getattr(browser, "skipped", 0)
    if db.get("stop") or db.now() < db.get("pause", 0):
        return "Test interrupted.", 409
    db.set("feed_at", db.now())
    partial = sum(row.get("posted_at") is None or row.get("comments") is None for row in rows)
    missing_dates = sum(row.get("posted_at") is None for row in rows)
    missing_counts = sum(row.get("comments") is None for row in rows)
    warning = (f"Missing timestamps: {missing_dates}. Missing comment counts: {missing_counts}. "
               f"Excluded from qualification: {partial}.") if partial else None
    db.set("feed_error", warning)
    unique = len({row["url"] for row in rows})
    message = f"Checked {len(rows)} posts ({unique} unique)."
    if warning:
        message += " " + warning
    if isinstance(skipped, int) and skipped:
        message += f" Skipped {skipped} incomplete posts."
    if scan:
        agent = Agent(db, Model(db), {})
        new = leads = 0
        for row in rows:
            if (db.get("stop") or db.now() < db.get("pause", 0) or db.get("phase", 0)
                    or not db.count("groups", "id=? and status='joined'", gid)):
                return "Scan interrupted.", 409
            try:
                decision = agent.ingest(group, row, local_only=True)
            except (ValueError, KeyError, TypeError, RequestException) as exc:
                reason, status = provider_error(db, exc)
                summary = (f"{message} Partial scan. {new} new, {leads} qualified. "
                           f"{reason} Retry at the next eligible visit.")
                db.log(summary, gid, "facebook_scan", "partial", "error")
                return summary, status
            new += decision is not None
            leads += decision == "qualified"
        message += f" {new} new, {leads} qualified."
    else:
        message += " No posts saved or sent."
    db.log(message, gid, "facebook_scan" if scan else "facebook_check", "ok")
    return message, 200


class Monitor:
    def __init__(self, connect):
        self.connect = connect
        self.guard = threading.Lock()
        self.cancel = threading.Event()
        self.gid = None
        self.state = ""

    def start(self, db, gid):
        with self.guard:
            if self.gid is not None:
                return "Monitoring already active.", 409
            group, reason = ready(db, gid, True)
            if reason and reason not in ("refresh", "inactive", "cap"):
                return f"Cannot start monitoring ({reason}).", 409
            if not configured():
                return "Configure AI before monitoring.", 409
            self.gid = gid
            self.state = "Waiting for next eligible visit"
            self.cancel.clear()
            threading.Thread(target=self.run, daemon=True).start()
            return "Read-only monitoring enabled for " + group["name"], 200

    def run(self):
        db = None
        try:
            with lock("service"):
                while not self.cancel.is_set():
                    db = self.connect()
                    if db.get("stop") or db.get("phase", 0):
                        break
                    _, reason = ready(db, self.gid, True)
                    if not reason and not self.cancel.is_set():
                        self.state = "Scanning"
                        message, status = facebook_check(db, self.gid, True, True)
                        if status != 200:
                            db.log(message, self.gid, "monitor", "error", "error")
                            break
                        db.set("cycle", db.now())
                        self.state = "Waiting for next visit"
                    elif reason in ("inactive", "refresh", "cap", "paused"):
                        self.state = {"inactive": "Outside hours", "refresh": "Waiting for next visit",
                                      "cap": "Daily limit reached", "paused": "Paused"}[reason]
                    else:
                        break
                    db.conn.close()
                    db = None
                    self.cancel.wait(30)
        except Exception:
            if db is None:
                db = self.connect()
            db.log("Monitor interrupted. Check Chrome, other workers and configuration.",
                   self.gid, "monitor", "error", "error")
        finally:
            if db is not None:
                db.conn.close()
            with self.guard:
                self.gid = None
                self.state = ""

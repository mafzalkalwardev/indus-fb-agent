import os
import time

import requests


class Telegram:
    def __init__(self, agent):
        self.a = agent
        self.db = agent.db
        self.owner = int(os.environ["OWNER_ID"])
        self.url = "https://api.telegram.org/bot" + os.environ["TELEGRAM_TOKEN"] + "/"

    def call(self, method, **kwargs):
        r = requests.post(self.url + method, json=kwargs, timeout=10)
        r.raise_for_status()
        data = r.json()
        if not data["ok"]:
            raise ValueError("telegram")
        return data["result"]

    def poll(self):
        db = self.db
        for u in self.call(
            "getUpdates",
            offset=db.get("offset", 0),
            timeout=0,
            allowed_updates=["message"],
        ):
            m = u.get("message", {})
            db.set("offset", u["update_id"] + 1)
            if (
                m.get("from", {}).get("id") != self.owner
                or m.get("chat", {}).get("id") != self.owner
                or not m.get("text")
            ):
                continue
            if (
                time.time() - m["date"] > 300
                and m["text"].strip().lstrip("/").lower() != "stop"
            ):
                continue
            try:
                result = self.a.command(m["text"])
            except (ValueError, IndexError, KeyError):
                result = "Invalid arguments"
            db.alert(result)
            db.set("channel_ok", True)
        db.set("telegram_at", db.now())
        for item in db.all(
            "select * from outbox order by (message like 'STOPPED%') desc,id limit 5"
        ):
            self.call(
                "sendMessage",
                chat_id=self.owner,
                text=item["message"],
                disable_web_page_preview=True,
            )
            db.run("delete from outbox where id=?", item["id"])
            if item["message"].startswith("Lead "):
                db.set("lead_alert", True)


def mirror(db):
    if not os.getenv("SHEET_ID") or db.get("sync", 0) > db.now() - 300:
        return
    from google.auth.transport.requests import AuthorizedSession
    import google.oauth2.service_account

    creds = google.oauth2.service_account.Credentials.from_service_account_file(
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"],
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    data = []
    for title, q in [
        (
            "Leads",
            "select l.*,p.url,p.language,g.name from leads l join posts p on l.post_id=p.id join groups g on g.id=p.group_id order by l.id",
        ),
        ("Daily", "select * from daily order by day"),
    ]:
        cursor = db.run(q)
        header = [c[0] for c in cursor.description]
        rows = [header] + [list(row.values()) for row in cursor]
        rows.extend([[""] * len(header) for _ in range(db.get(title, 0) - len(rows))])
        data.append(dict(range=title + "!A1", values=rows))
    with AuthorizedSession(creds) as s:
        r = s.post(
            "https://sheets.googleapis.com/v4/spreadsheets/"
            + os.environ["SHEET_ID"]
            + "/values:batchUpdate",
            json=dict(valueInputOption="RAW", data=data),
            timeout=20,
        )
        r.raise_for_status()
    for d in data:
        db.set(d["range"].split("!")[0], len(d["values"]))
    db.set("sync", db.now())


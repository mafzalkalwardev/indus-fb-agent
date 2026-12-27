import json
import logging
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml


def config(name):
    return yaml.safe_load(Path("config", name + ".yaml").read_text(encoding="utf8"))


schema = """
create table if not exists settings(key primary key,value);
create table if not exists groups(id integer primary key,name,url unique,language,members,privacy,activity,score,status,promo_policy,rules_text,rules_checked_at,joined_at,comments default 0,reason,last_visit default 0);
create table if not exists posts(id integer primary key,group_id,url unique,author_name,text,language,posted_at,seen_at,classification_json,comments,decision);
create table if not exists leads(id integer primary key,post_id unique,author_name,category,equipment,origin,destination,status default 'new',notes default '',created_at);
create table if not exists actions(id integer primary key,type,group_id,post_id,draft,final_text,status,approved_by,created,expires,sent_at,screenshot_path,actor,profile);
create table if not exists authors_contacted(author_key primary key,last_contacted_at,outcome);
create table if not exists events(id integer primary key,level,message,ts,group_id,action,outcome);
create table if not exists outbox(id integer primary key,message,created);
create table if not exists history(id integer primary key, action_id integer, status text, ts real, source text);
create trigger if not exists action_history after update of status on actions when old.status != new.status
begin
 insert into history(action_id,status,ts,source) values(new.id,new.status,unixepoch(),coalesce(new.approved_by,'system'));
end;
create table if not exists daily(day primary key,leads,replies,responses,joined,stops);
"""


class Store:
    def __init__(self, path=":memory:", clock=time.time):
        self.conn = sqlite3.connect(path, isolation_level=None, timeout=10)
        self.conn.row_factory = lambda c, r: dict(zip([d[0] for d in c.description], r))
        self.conn.executescript(schema)
        self.now = clock
        self.path = str(path)
        self.run(
            "create table if not exists labels(id integer primary key,text unique,language,category)"
        )
        self.run("create index if not exists event_ts on events(ts,action)")
        if self.one("pragma user_version")["user_version"] < 3:
            self.run("pragma user_version=3")
        self.l = config("limits")
        self.zone = ZoneInfo(self.l["timezone"])

    def run(self, q, *a):
        return self.conn.execute(q, a)

    def all(self, q, *a):
        return self.run(q, *a).fetchall()

    def one(self, q, *a):
        return self.run(q, *a).fetchone() or {}

    def count(self, table, where="1", *a):
        return self.one("select count(*) n from " + table + " where " + where, *a)["n"]

    def get(self, k, default=None):
        return (
            json.loads(
                self.one("select value from settings where key=?", k).get(
                    "value", "null"
                )
            )
            if self.count("settings", "key=?", k)
            else default
        )

    def set(self, k, v):
        self.run("insert or replace into settings values(?,?)", k, json.dumps(v))

    def local(self):
        return datetime.fromtimestamp(self.now(), self.zone)

    def midnight(self):
        return (
            self.local().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        )

    def log(self, msg, g=None, action="", outcome="", level="info"):
        logging.getLogger("indus").info("%s %s %s %s", level, action, outcome, g)
        self.run(
            "insert into events(level,message,ts,group_id,action,outcome) values(?,?,?,?,?,?)",
            level,
            msg,
            self.now(),
            g,
            action,
            outcome,
        )

    def alert(self, msg):
        self.run(
            "insert into outbox(message,created) values(?,?)", msg[:3900], self.now()
        )

    def stop(self, reason):
        if self.get("stop") not in (None, "manual") and reason == "manual":
            return
        self.set("stop", reason)
        self.log(reason, None, "stop", "blocked", "critical")
        self.alert("STOPPED • " + reason + " — inspect before resume")

    def cleanup(self, shots=Path('state/shots')):
        n = self.now()
        self.run(
            "update actions set status='expired' where status in ('approved','pending') and expires<=?",
            n,
        )
        self.run(
            "update groups set status='candidate' where status='queued' and not exists(select 1 from actions where group_id=groups.id and type='join' and status in ('pending','approved','sending','failed'))"
        )
        self.run(
            "update posts set text='' where seen_at<? and text!=''", n - 90 * 86400
        )
        self.run("delete from outbox where created<?", n - 90 * 86400)
        if self.path == ":memory:" or self.get("demo"):
            return
        for p in shots.glob("*.png"):
            if p.stat().st_mtime < n - 30 * 86400:
                p.unlink()

    def summary(self):
        t = self.midnight()
        counts = [
            self.count("leads", "created_at>=?", t),
            self.count("actions", "type='comment' and sent_at>=?", t),
            self.count("events", "action='response' and ts>=?", t),
            self.count("groups", "joined_at>=?", t),
            self.count("events", "action='stop' and ts>=?", t),
        ]
        self.run(
            "insert or replace into daily values(?,?,?,?,?,?)",
            self.local().date().isoformat(),
            *counts,
        )
        return "Today • leads {} / replies {} / responses {} / joined {} / stops {}".format(
            *counts
        )

    def status(self):
        return (
            f"Phase {self.get('phase', 0)} | stop={self.get('stop')} | pause until {self.get('pause', 0)} | joined {self.count('groups', "status='joined'")} | visits {self.count('events', "action='visit' and outcome='start' and ts>=?", self.midnight())}/{self.l['caps']['visit']} | pending {self.count('actions', "status='pending'")}\n"
            + self.summary()
            + f" | refresh {self.l['refresh_minutes']} min per group"
        )

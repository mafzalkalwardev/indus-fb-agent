from datetime import datetime

from agent import Agent
from store import Store, config


class FixtureModel:
    def rules(self, text):
        return dict(
            policy="allowed",
            comments=True,
            language="en",
            driver_audience=True,
            moderated=True,
        )

    def classify(self, text):
        es = "Busco" in text
        return dict(
            language="es" if es else "en",
            category="broker_posting_load"
            if "offering" in text
            else "driver_needs_load",
            confidence=0.95,
            equipment="flatbed" if es else "dry van",
            origin="Laredo" if es else "Dallas",
            destination=None,
            available_date=None,
            urgency="today",
            already_has_dispatcher_signals=False,
            reason="Synthetic fixture",
        )

    def ask(self, *args):
        return {"index": 0}


def setup():
    db = Store()
    db.clock = datetime(2026, 12, 15, 11, tzinfo=db.zone).timestamp()
    db.now = lambda: db.clock
    db.set("phase", 3)
    p = config("schema")

    def fill(x):
        if isinstance(x, dict):
            return {k: fill(v) for k, v in x.items()}
        if isinstance(x, list):
            return [fill(v) for v in x]
        return "example" if isinstance(x, str) and "<" in x else x

    p = fill(p)
    p["equipment_supported"] = ["dry van", "flatbed"]
    p["company"]["brand_name"] = "Demo Dispatch"
    p["contact"]["preferred_cta"] = "dm"
    a = Agent(db, FixtureModel(), p)
    g = a.inspect(
        dict(
            name="Sample carriers",
            url="https://www.facebook.com/groups/example",
            members=8000,
            activity=20,
            privacy="public",
            rules="Demo only",
        ),
        True,
    )
    return a, g


def sample(a, g, i=1):
    text = [
        "Need a dry van load out of Dallas today",
        "Busco carga para flatbed en Laredo",
        "Broker offering freight",
    ][i - 1]
    return dict(
        url=g["url"] + "/posts/" + str(i),
        text=text,
        author_name="Demo driver " + str(i),
        posted_at=a.db.now() - 300,
        comments=1,
    )


def run():
    a, g = setup()
    print("OFFLINE DRY RUN | synthetic fixtures | in-memory database")
    for i in (1, 2, 3, 1):
        print(i, a.ingest(g, sample(a, g, i)) or "duplicate")
    a.drafts()
    for row in a.db.all("select * from outbox"):
        print("\n" + row["message"])
    print("\nApproval simulation:", a.command("approve 1"), a.command("skip 2"))
    print(a.db.status())
    print("No external calls or Facebook submissions.")

import csv
import io
from unittest.mock import Mock

import pytest

from dashboard import fetch, mutate
from demo import sample, setup
from governor import blocked, eligible
from language import Model
from operations import change_phase, evaluate, import_labels


def test_per_language_gate():
    a, g = setup()
    db = a.db
    data = io.StringIO()
    w = csv.writer(data)
    w.writerow(["text", "language", "category"])
    for lang in ("en", "es"):
        for i in range(100):
            w.writerow(
                [
                    f"{lang} case {i}",
                    lang,
                    "driver_needs_load" if i < 50 else "irrelevant",
                ]
            )
    import_labels(db, data.getvalue())
    m = Model(db)

    def predict(text):
        lang, _, i = text.split()
        return {
            "language": lang,
            "category": "driver_needs_load"
            if int(i) < (50 if lang == "en" else 56)
            else "irrelevant",
            "confidence": 0.98,
        }

    m.classify = Mock(side_effect=predict)
    report = evaluate(db, m, real=True)
    assert report["metrics"]["en"]["precision"] == 1
    assert report["metrics"]["es"]["fp"] == 6 and len(report["errors"]) == 6
    assert not report["passed"] and not db.get("eval")


def test_threshold_and_opt_out():
    a, g = setup()
    p = sample(a, g)
    c = a.model.classify(p["text"])
    assert eligible(a.db, p, c | {"confidence": 0.49}) == "ignore"
    assert eligible(a.db, p, c | {"confidence": 0.5}) == "review"
    assert eligible(a.db, p, c | {"confidence": 0.8}) == "qualified"
    assert eligible(a.db, p | {"text": "No dispatchers please"}, c) == "suppressed"
    assert eligible(a.db, p | {"text": "No me contacten"}, c) == "suppressed"


def test_priority_policy_and_disable():
    a, g = setup()
    db = a.db
    db.set("demo", True)
    db.set("demo_company", a.profile)
    mutate(db, dict(op="priority", id=1, value="high"))
    assert fetch(db, "groups")[0]["priority"] == "high"
    mutate(db, dict(op="policy", id=1, value="forbidden"))
    assert blocked(db, "post", g) == "policy"
    mutate(db, dict(op="disable", id=1))
    assert blocked(db, "visit", a.group(1)) == "group unavailable"
    mutate(db, dict(op="block-group", id=1))
    mutate(db, dict(op="enable", id=1))
    assert a.group(1)["status"] == "left"


def test_concurrent_decisions_and_history():
    a, g = setup()
    db = a.db
    db.set("demo", True)
    db.set("demo_company", a.profile)
    a.ingest(g, sample(a, g))
    a.drafts()
    assert mutate(db, dict(op="approve", id=1)) == "approved"
    assert a.command("skip 1") != "skipped"
    assert fetch(db, "leads")[0]["history"][0]["source"] == "dashboard"


def test_phase_requires_number_and_all_evidence():
    a, g = setup()
    db = a.db
    db.set("phase", 0)
    db.set("channel_ok", True)
    for k in ["login", "doctor"]:
        db.set(k, True)
    for i in range(9):
        db.run(
            "insert into groups(name,url,status) values(?,?,'joined')", str(i), str(i)
        )
    db.run(
        "insert into labels(text,language,category) values('fixture','en','irrelevant')"
    )
    from unittest.mock import patch

    with patch("operations.read_config", return_value=a.profile):
        with pytest.raises(ValueError):
            change_phase(db, 1, "2")
        change_phase(db, 1, "1")
        with pytest.raises(ValueError):
            change_phase(db, 2, "2")
        assert db.get("phase") == 1


def test_cannot_auto_join_or_post():
    a, g = setup()
    db = a.db
    db.set("phase", 4)
    db.set("opt_in", True)
    a.command("promo 1")
    db.run("update groups set status='candidate'")
    a.command("join 1")
    assert db.count("actions", "status='pending'") == 2
    assert a.command('edit 2 {"unapproved":"claim"}').startswith("Only remove")

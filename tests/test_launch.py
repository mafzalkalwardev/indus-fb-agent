import ast
import inspect
import json
import textwrap
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from browser import Browser, Danger, check
from demo import sample, setup
from governor import blocked
from language import Model, options, safe
from main import doctor
from operations import backup, change_phase, lock, missing
from store import config
from worker import Worker

SAMPLES = [
    json.loads(line)
    for line in Path("eval/SYNTHETIC.jsonl").read_text(encoding="utf8").splitlines()
]


@pytest.mark.parametrize(
    "case", SAMPLES, ids=[f"{r['language']}-{i}" for i, r in enumerate(SAMPLES)]
)
def test_bilingual_contract(case):
    a, g = setup()
    p = sample(a, g)
    p["text"] = case["text"]
    lang = case["language"]
    es = lang == "es"
    category = case["expected_category"]
    c = a.model.classify("Busco" if es else "sample") | dict(
        category=category, origin=None, equipment=None, urgency="today"
    )
    m = Model(a.db)
    m.ask = Mock(return_value=c)
    a.model = m
    expected = "qualified" if category == "driver_needs_load" else "ignore"
    assert a.ingest(g, p) == expected
    m.ask.assert_called_once()
    assert a.db.count("leads") == int(expected == "qualified")
    assert (
        json.loads(
            a.db.one("select classification_json from posts")["classification_json"]
        )["language"]
        == lang
    )
    a.profile["contact"]["preferred_cta"] = "phone"
    a.profile["contact"]["phone"] = "555-0100"
    drafts = options(a.profile, lang, c if expected == "qualified" else None)
    assert len(drafts) >= 2
    for draft in drafts:
        assert ("Llámame al 555-0100." if es else "Call 555-0100.") in draft
        assert safe(draft, a.profile) and a.profile["company"]["brand_name"] in draft
        assert not safe(
            draft + (" Cargas garantizadas" if es else " Guaranteed income"), a.profile
        )
    a.profile["claims_forbidden"].append("Demo Dispatch")
    assert not options(a.profile, lang, c)


@pytest.mark.parametrize(
    "k,value",
    [
        ("comment", 16),
        ("post", 6),
        ("visit", 201),
        ("join", 6),
        ("promo_days", 2),
        ("author_days", 13),
        ("auto_confidence", 0.89),
        ("reply_confidence", 0.79),
    ],
)
def test_ceilings(k, value):
    a, g = setup()
    l = a.db.l
    (l["caps"] if k in l["caps"] else l)[k] = value
    assert blocked(a.db, "visit", g) == "unsafe configuration"


def test_no_write_path():
    for fn in (doctor, Browser.feed, Browser.go, check):
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        assert not {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} & {
            "fill",
            "type",
            "press",
            "click",
            "submit",
            "prepare",
            "dispatch_event",
            "evaluate",
            "insert_text",
        }


def test_doctor_mock(monkeypatch):
    a, g = setup()
    a.db.set("phase", 0)
    a.db.set("login", True)
    for k in ("LLM_KEY", "LLM_URL", "LLM_MODEL", "TELEGRAM_TOKEN", "OWNER_ID"):
        monkeypatch.setenv(k, "123")
    monkeypatch.delenv("SHEET_ID", raising=False)
    a.model.ask = Mock(return_value={"ok": True})
    with (
        patch("main.browser_session") as session,
        patch("main.Telegram.call", return_value={"chat": {"id": 123}}),
        patch("main.chrome_installed", return_value=True),
    ):
        b = session.return_value.__enter__.return_value
        b.feed.return_value = [sample(a, g)]
        assert doctor(a) == 0
        b.feed.assert_called_once_with(g, diagnostic=True)
        assert a.db.get("phase") == 0 and not a.db.count("actions")
        a.db.clock += 700
        b.shot.return_value = "test.png"
        b.feed.side_effect = Danger("checkpoint")
        assert doctor(a) == 1 and a.db.get("stop")
        b.shot.assert_called_once()


def test_duplicate_worker_and_backups(tmp_path, monkeypatch):
    a, _ = setup()
    db = a.db
    monkeypatch.chdir(tmp_path)
    with lock():
        with pytest.raises(RuntimeError):
            with lock():
                pass
    for day in range(16):
        backup(db, folder=tmp_path)
        db.clock += 86400
    assert len(list(tmp_path.glob("*.sqlite"))) == 14


def test_rollbacks():
    a, g = setup()
    db = a.db
    with pytest.raises(ValueError):
        change_phase(db, 1)
    with pytest.raises(ValueError):
        change_phase(db, 4, "4", True)
    a.ingest(g, sample(a, g))
    a.drafts()
    change_phase(db, 2)
    change_phase(db, 1)
    change_phase(db, 0)
    assert db.get("phase") == 0 and not db.count("actions", "status='pending'")
    with pytest.raises(ValueError):
        change_phase(db, 1, "1")


def test_missing_profile():
    assert missing(config("company"))
    assert not options(config("company"), "en")


def test_readonly_cycle():
    a, g = setup()
    a.db.set("phase", 1)
    b = Mock()
    b.feed.return_value = [sample(a, g, 1), sample(a, g, 2)]
    Worker(a, b, Mock()).tick()
    assert a.db.count("leads") == 2
    assert not a.db.count("actions")
    b.prepare.assert_not_called()
    b.submit.assert_not_called()
    b.search.assert_not_called()


def test_classifier_retry():
    a, g = setup()
    m = Model(a.db)
    m.ask = Mock(side_effect=[{}, a.model.classify("sample")])
    assert m.classify("Dallas dry van")["origin"] == "Dallas" and m.ask.call_count == 2

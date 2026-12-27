from unittest.mock import MagicMock
import main
import pytest
from governor import blocked
from dashboard import make_app, seed
from store import Store


@pytest.mark.parametrize("hour", [0, 12, 21, 23])
def test_facebook_only(tmp_path, monkeypatch, hour):
    path = tmp_path / "sample.sqlite"
    seed(path)
    db = Store(path)
    now = int(db.local().replace(hour=hour).timestamp())
    db.now = lambda: now
    monkeypatch.setattr("dashboard.Store", lambda p: Store(p, lambda: now))
    session = MagicMock()
    monkeypatch.setattr(main, "browser_session", session)
    browser = session.return_value.__enter__.return_value
    browser.feed.return_value = [dict(url="sample", author_name="fixture", text="sample", posted_at=now, comments=0)] * 2
    def check(demo=False, permission=True):
        client = make_app(path, "test", demo).test_client()
        headers = {"Authorization":"Bearer test"}
        url = "http://127.0.0.1"
        headers["X-CSRF"] = client.get("/api/groups", headers=headers, base_url=url).json["csrf"]
        return client.post("/action", headers=headers, base_url=url,
            json=dict(op="facebookCheck", id=1, authorized=permission))
    assert check(True).status_code == 400
    for k,v in dict(demo=False, phase=0, login=True, channel_ok=False, stop="manual").items():
        db.set(k,v)
    db.run("update groups set last_visit=0")
    assert check().status_code == 409
    db.set("stop", None)
    if hour != 12:
        assert blocked(db, "visit") == "inactive"
        assert blocked(db, "diagnostic") == "inactive"
    assert check(permission=False).status_code == 400
    session.assert_not_called()
    count = db.count("posts")
    result = check()
    assert result.status_code == 200, result.json
    assert "1 unique" in result.json["message"]
    assert db.count("posts") == count and not db.get("doctor")
    assert check().status_code == 409
    assert browser.feed.call_count == 1
    db.run("update groups set last_visit=0")
    browser.feed.return_value = [dict(url="sample", author_name="fixture", text="sample",
                                      posted_at=None, comments=77)]
    assert "Missing timestamps: 1. Missing comment counts: 0." in check().json["message"]
    db.run("update groups set last_visit=0")
    browser.feed.return_value = []
    assert check().status_code == 409 and db.get("stop")
    db.conn.close()



def test_scan_and_health(tmp_path, monkeypatch):
    from pilot import check_ai, facebook_check, Monitor
    from language import Model
    from requests import ConnectionError
    from dashboard_local import daily

    path = tmp_path / "local.sqlite"
    seed(path)
    db = Store(path)
    for k, v in dict(demo=False, phase=0, login=True, channel_ok=False, stop=None).items():
        db.set(k, v)
    db.run("update groups set last_visit=0")
    for k,v in dict(LLM_KEY="fake", LLM_MODEL="fixture", LLM_URL="https://example.invalid").items():
        monkeypatch.setenv(k,v)
    ask = MagicMock(side_effect=ConnectionError("private"))
    monkeypatch.setattr(Model, "ask", ask)
    assert check_ai(db)[1] == 409
    assert "private" not in db.get("llm_error")
    ask.side_effect = None
    ask.return_value = {"ok": True}
    assert check_ai(db)[1] == 200 and not db.get("llm_error")
    session = MagicMock()
    monkeypatch.setattr(main, "browser_session", session)
    browser = session.return_value.__enter__.return_value
    browser.feed.return_value = [dict(url="https://www.facebook.com/groups/demo0/posts/98765",
        text="need freight", author_name="fixture", posted_at=db.now()-1, comments=0)] * 2
    classify = MagicMock(return_value=dict(language="en", category="driver_needs_load",
        confidence=1, already_has_dispatcher_signals=False, equipment=None, origin=None,
        destination=None, reason="sample"))
    monkeypatch.setattr(Model, "classify", classify)
    old = db.count("leads")
    assert facebook_check(db,1,scan=True)[1] == 200
    assert db.count("leads") == old+1 and db.count("outbox") == 0
    assert classify.call_count == 1 and db.get("feed_at")
    assert not db.get("phase") and not db.get("channel_ok")
    row = browser.feed.return_value[0]
    browser.feed.return_value = [dict(row, url=row["url"] + suffix) for suffix in ("1", "2")]
    classify.side_effect = [classify.return_value, ConnectionError("private")]
    db.run("update groups set last_visit=0")
    msg, status = facebook_check(db, 1, scan=True)
    assert status == 409 and "Partial scan. 1 new" in msg and "private" not in msg
    db.run("update groups set last_visit=0")
    classify.side_effect = None
    assert facebook_check(db, 1, scan=True)[1] == 200
    assert classify.call_count == 4 and db.count("leads") == old + 3
    monitor = Monitor(lambda: Store(path))
    db.set("stop","manual")
    assert monitor.start(db,1)[1] == 409
    db.conn.close()
    import operations
    original = operations.backup
    monkeypatch.setattr("dashboard_local.backup",lambda db: original(db,folder=tmp_path/"copies"))
    daily(path)
    daily(path)
    assert len(list((tmp_path/"copies").glob("*.sqlite"))) == 1


def test_local_buttons(tmp_path):
    from playwright.sync_api import sync_playwright
    from werkzeug.serving import make_server
    import threading
    path = tmp_path / "ui.sqlite"
    seed(path)
    db = Store(path)
    db.set("phase", 0)
    db.set("demo", False)
    db.run("insert into posts(group_id,text,seen_at,decision) values(1,?,?,?)",
           "<b>fixture only</b>", db.now(), "review")
    db.conn.close()
    server = make_server("127.0.0.1",0,make_app(path,"fake"),threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page()
            page.set_default_timeout(5000)
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.fill("#key","fake")
            page.click("#unlock")
            page.locator('[data-act="testAI"]').wait_for()
            page.click('nav [data-id="Groups"]')
            for button, action in [("chooseScan","scanNow"),("chooseMonitor","startMonitor"),
                                    ("chooseFacebook","facebookCheck")]:
                page.click(f'[data-act="{button}"]')
                page.locator(f'[data-act="{action}"]').wait_for()
                assert not page.is_checked("#accessOk")
                page.keyboard.press("Escape")
            page.click('nav [data-id="Leads"]')
            page.click('[data-id="Review"]')
            page.get_by_text("<b>fixture only</b>", exact=True).wait_for()
            assert not page.locator('#body [data-act="approve"]').count()
            browser.close()
    finally:
        server.shutdown()


def test_repeat_schedule_and_stop(tmp_path, monkeypatch):
    from contextlib import nullcontext
    import pilot
    path = tmp_path / "monitor.sqlite"
    seed(path)
    db = Store(path)
    now = int(db.local().replace(hour=12).timestamp())
    for key, value in dict(demo=False, login=True, phase=0, stop=None).items():
        db.set(key, value)
    db.run("update groups set last_visit=0")
    monkeypatch.setattr(pilot, "lock", lambda name: nullcontext())
    monitor = pilot.Monitor(lambda: Store(path, lambda: now))
    monitor.gid = 1
    calls = []
    def scan(conn, gid, scan, scheduled):
        calls.append((gid, scan, scheduled))
        conn.run("update groups set last_visit=? where id=?", now, gid)
        return "ok", 200
    monkeypatch.setattr(pilot, "facebook_check", scan)
    def tick(seconds):
        nonlocal now
        now += 30
        if len(calls) == 2 or now > start + 720:
            monitor.cancel.set()
    start = now
    monkeypatch.setattr(monitor.cancel, "wait", tick)
    monitor.run()
    assert calls == [(1, True, True)] * 2
    assert now - start >= 600
    assert monitor.gid is None
    db.conn.close()


def test_model_rejection_releases_reservation(monkeypatch):
    from language import Model
    from requests import HTTPError
    from pilot import check_ai

    db = Store()
    for key, value in dict(LLM_KEY="fake", LLM_MODEL="openai/gpt-oss-20b",
                           LLM_URL="https://api.groq.com/openai/v1/chat/completions").items():
        monkeypatch.setenv(key, value)
    k = "tokens" + db.local().strftime("%Y-%m")
    db.set(k, 27)
    post = MagicMock()
    res = post.return_value
    res.status_code = 404
    res.raise_for_status.side_effect = HTTPError("not public", response=res)
    monkeypatch.setattr("language.requests.post", post)
    message, status = check_ai(db)
    assert status == 409 and "404" in message and "not public" not in message
    assert db.get(k) == 27 and db.get("llm_at") is None
    res.raise_for_status.side_effect = None
    res.status_code = 200
    res.json.return_value = {"usage": {"total_tokens": 19},
                             "choices": [{"message": {"content": '{"ok":true}'}}]}
    assert check_ai(db)[1] == 200
    assert post.call_args.kwargs["json"]["reasoning_effort"] == "low"
    assert db.get(k) == 46 and db.get("llm_at") and not db.get("llm_error")
    db.conn.close()


def test_samples_never_enter_real_data(monkeypatch):
    from pilot import sample_ai
    db = Store()
    monkeypatch.setattr("pilot.configured", lambda: True)
    mock = MagicMock(side_effect=[
        {"language": "en", "category": "driver_needs_load"},
        {"language": "es", "category": "broker_posting_load"},
    ])
    monkeypatch.setattr("pilot.Model.classify", mock)
    message, code = sample_ai(db)
    assert code == 200 and "EN matched" in message and "ES mismatch" in message
    assert mock.call_count == 2
    assert not db.get("eval") and not db.get("doctor")
    assert all(db.count(table) == 0 for table in ("leads", "posts", "outbox", "actions"))
    db.conn.close()


def test_daily_retention(tmp_path, monkeypatch):
    import os
    import dashboard_local

    path = tmp_path / "db.sqlite"
    db = Store(path)
    shots = tmp_path / "shots"
    shots.mkdir()
    monkeypatch.setattr(dashboard_local, "backup", lambda db: None)
    for age in [91, 1]:
        ts = db.now() - age * 86400
        db.run("insert into posts(text,seen_at) values(?,?)", "fixture", ts)
        shot = shots / f"{age}.png"
        shot.touch()
        os.utime(shot, (ts, ts))
    dashboard_local.daily(path)
    assert db.get("cleanup_day") == db.local().date().isoformat()
    assert db.count("posts", "text='fixture'") == 1
    assert list(shots.iterdir()) == [shots / "1.png"]
    monkeypatch.setattr(Store, "cleanup", lambda *args: pytest.fail("duplicate cleanup"))
    dashboard_local.daily(path)
    db.conn.close()


def test_next_eligible(tmp_path):
    from dashboard import monitor_due, overview
    from datetime import timedelta

    db = Store(tmp_path / "clock.sqlite")
    evening = db.local().replace(hour=db.l["end"] - 1, minute=59, second=0, microsecond=0)
    db.now = lambda: evening.timestamp()
    group = dict(status="joined", last_visit=db.now())
    info = overview(db)
    tomorrow = (evening + timedelta(days=1)).replace(hour=db.l["start"], minute=0)
    assert monitor_due(db, info, group) == tomorrow.timestamp()
    group["last_visit"] = 0
    assert monitor_due(db, info, group) == db.now()
    info["usage"]["visit"] = [1, 1]
    assert monitor_due(db, info, group) == tomorrow.timestamp()
    info["reason"] = "manual"
    assert monitor_due(db, info, group) is None
    db.conn.close()


def test_single_dashboard(tmp_path, monkeypatch):
    import dashboard_local as local
    from flask import Flask

    monkeypatch.setattr(local, "__file__", str(tmp_path / "launcher.py"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(local, "daily", lambda path: None)
    app = Flask(__name__)
    app.add_url_rule("/", "home", lambda: "ready")
    monkeypatch.setattr(local, "make_app", lambda *args: app)
    monkeypatch.setattr(local.sys, "argv", ["launcher", "--test"])
    record = tmp_path / "state" / "dashboard.port"
    record.parent.mkdir()
    record.write_text("stale")
    original = local.existing
    visits = []

    def observe(file):
        url = original(file)
        visits.append(url)
        return url

    monkeypatch.setattr(local, "existing", observe)
    serve = local.serve

    def launch(path, record):
        monkeypatch.setattr(local, "print", check_once, raising=False)
        serve(path, record)

    def check_once(*args):
        if "verified" in args[0]:
            local.main()

    monkeypatch.setattr(local, "serve", launch)
    local.main()
    assert len(visits) == 1 and visits[0].startswith("http://127.0.0.1:")
    assert not record.exists()


def test_recover_interrupted_evaluation(tmp_path, monkeypatch):
    import dashboard_local as local
    from operations import lock

    path = tmp_path / "db.sqlite"
    db = Store(path)
    db.set("evaluating", True)
    db.set("stop", "manual")
    monkeypatch.setattr(local.sys, "argv", ["launcher", "--test"])
    monkeypatch.setattr(local, "daily", lambda path: None)
    with lock("evaluation"):
        local.serve(path, tmp_path / "port")
        assert db.get("evaluating") is True
    local.serve(path, tmp_path / "port")
    assert db.get("evaluating") is False
    assert db.get("stop") == "manual"
    db.conn.close()


def test_dashboard_respects_evaluation_lock(tmp_path, monkeypatch):
    from operations import lock
    from unittest.mock import patch

    path = tmp_path / "db.sqlite"
    db = Store(path)
    db.run("insert into labels(text,language,category) values('test','en','irrelevant')")
    client = make_app(path, "test").test_client()
    headers = {"Authorization": "Bearer test"}
    url = "http://127.0.0.1"
    headers["X-CSRF"] = client.get("/api/groups", headers=headers, base_url=url).json["csrf"]
    with lock("evaluation"), patch("dashboard.threading.Thread.start") as start:
        response = client.post("/action", headers=headers, base_url=url,
                               json=dict(op="evaluate", checked=True))
        assert response.status_code == 400
        start.assert_not_called()
    assert not db.get("evaluating")
    db.conn.close()

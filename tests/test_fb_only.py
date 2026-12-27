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

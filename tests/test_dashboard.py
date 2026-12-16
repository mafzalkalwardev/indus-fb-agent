import threading
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from dashboard import make_app, seed
from store import Store, config


@pytest.fixture
def web(tmp_path, monkeypatch):
    path = tmp_path / "demo.sqlite"
    monkeypatch.setenv("LLM_KEY", "CANARY_PROVIDER_SECRET")
    seed(path)
    return make_app(path, "demo-access-for-test", True), path


def test_auth(web):
    app, path = web
    c = app.test_client()
    c.environ_base["HTTP_HOST"] = "127.0.0.1"
    url = "http://127.0.0.1"
    h = {"Authorization": "Bearer demo-access-for-test"}
    assert c.get("/api/leads", base_url=url).status_code == 401
    assert (
        c.get("/api/leads", headers=h, base_url="http://example.com").status_code == 403
    )
    assert (
        c.post("/action", base_url=url, json={"op": "stop"}, headers=h).status_code
        == 403
    )
    for page in [
        "/",
        "/api/overview",
        "/api/leads",
        "/api/settings",
        "/api/activity",
        "/api/phase",
    ]:
        r = c.get(page, base_url=url, headers=h)
        assert r.status_code == 200
        assert (
            b"CANARY_PROVIDER_SECRET" not in r.data
            and b"demo-access-for-test" not in r.data
        )
    h["X-CSRF"] = c.get("/api/overview", base_url=url, headers=h).json["csrf"]

    def action(**args):
        return c.post("/action", base_url=url, json=args, headers=h)

    import yaml

    for k, v in dict(visit=201, post=6, comment=16, join=6).items():
        l = config("limits")
        l["caps"][k] = v
        assert (
            action(op="config", name="limits", value=yaml.safe_dump(l)).status_code
            == 400
        )
    assert action(op="phase", id=4, value="4", opt=True).status_code == 400
    db = Store(path)
    db.stop("checkpoint")
    assert action(op="resume").status_code == 400
    assert action(op="resume", checked=True).status_code == 200
    assert action(op="skip", id=1).json["message"] == "skipped"
    assert action(op="approve", id=1).json["message"] != "approved"
    assert (
        action(op="group", value="https://www.facebook.com/groups/abc").status_code
        == 200
    )
    assert action(op="block-author", id=2).status_code == 200
    assert db.count("authors_contacted", "outcome='lost'") == 1
    db.conn.close()


def test_screens(web):
    app, path = web
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    folder = Path("docs/screens")
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            chrome = pw.chromium.launch(channel="chrome", headless=True)
            p = chrome.new_page(viewport=dict(width=1440, height=960))
            p.set_default_timeout(4500)
            errors = []
            p.on("pageerror", lambda err: errors.append(str(err)))
            p.goto(f"http://127.0.0.1:{server.server_port}/")
            p.fill("#key", "demo-access-for-test")
            p.click("#unlock")
            for name in "Overview Leads Approvals Groups Activity Settings Evaluation Phase".split():
                p.locator('nav [data-id="' + name + '"]').click()
                p.wait_for_function(
                    "n=>document.querySelector('#title').textContent===n", arg=name
                )
                assert p.locator("#body").inner_text().strip(), errors
                if name == "Overview":
                    db = Store(path)
                    visits = db.count(
                        "events", "action='visit' and ts>=?", db.midnight()
                    )
                    db.conn.close()
                    assert p.locator(".meter").filter(has_text="Feed visits").locator(
                        "strong"
                    ).inner_text() == str(visits)
                    assert (
                        p.locator(".meter")
                        .filter(has_text="Monthly tokens")
                        .locator("strong")
                        .inner_text()
                        == "123,840"
                    )
                if name == "Approvals":
                    p.wait_for_function(
                        "()=>document.querySelector('[data-exp]').textContent.length>0"
                    )
                p.screenshot(path=folder / (name.lower() + ".png"), full_page=True)
                if name == "Leads":
                    p.locator("tbody tr").first.click()
                    p.wait_for_selector("#notes")
                    p.click("#close")
            p.locator('nav [data-id="Overview"]').click()
            p.locator(".hero").wait_for()
            p.click("#theme")
            p.set_viewport_size(dict(width=390, height=844))
            p.screenshot(path=folder / "mobile-dark.png", full_page=True)
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.locator('[data-act="stop"]').click()
            p.wait_for_selector(".hero.off")
            p.locator('[data-act="resume"]').click()
            p.wait_for_selector(".hero:not(.off)")
            for width in (320, 768, 1024, 1440):
                p.set_viewport_size(dict(width=width, height=900))
                for view in "Overview Leads Approvals Groups Activity Settings Evaluation Phase".split():
                    if width <= 850:
                        p.click("#menu")
                    p.locator('nav [data-id="' + view + '"]').click()
                    p.wait_for_function(
                        "v=>document.querySelector('#title').textContent===v", arg=view
                    )
                    assert p.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    ), (width, view)
            assert not errors, errors
            chrome.close()
    finally:
        server.shutdown()
        thread.join()

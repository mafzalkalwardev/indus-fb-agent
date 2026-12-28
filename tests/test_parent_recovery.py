"""Synthetic parent cards only. No real browser profiles or external traffic."""
from unittest.mock import Mock

import pytest
from playwright.sync_api import sync_playwright

from browser import Browser, Danger, Layout, extract, pilot_source
from demo import setup


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome", headless=True)
        tab = chrome.new_page()
        tab.route("**/*", lambda route: route.abort())
        yield tab
        chrome.close()


GROUP = "https://www.facebook.com/groups/example"
STORY = '<div data-ad-rendering-role="story_message">Need freight</div>'


def feed(body):
    return f"""<nav role="navigation"></nav><div role="feed"><div role="article">
        <h3><a href="/groups/example/user/7">Driver</a></h3>
        <a href="/groups/example/posts/25">2h</a>
        <section>{body}</section><button>3 comments</button>
        <div role="article" aria-label="Comment by Another">
            <div data-ad-rendering-role="story_message">Reply only</div>
        </div></div></div>"""


def read(page, body):
    page.set_content(feed(body))
    card = page.locator('[role=feed] > div')
    return extract(card, True, pilot_source(card, GROUP))


@pytest.mark.parametrize("body", [
    STORY,
    STORY.replace("Need freight", '<p data-ad-preview="message">Need freight</p>'),
    '<div data-ad-preview="message">' + STORY + '</div>',
])
def test_story_body(page, body):
    post = read(page, body)
    assert post["text"] == "Need freight"
    assert post["comments"] == 3 and post["author_name"] == "Driver"
    assert post["posted_at"] is not None


@pytest.mark.parametrize("body", [
    '<img alt="Need freight">',
    '<div dir="auto">Unverified text</div>',
    '<div data-testid="comment_body">' + STORY + '</div>',
    '<div data-ad-rendering-role="shared_story">' + STORY + '</div>',
    '<div role="article">' + STORY + '</div>',
    '<div data-ad-rendering-role="story_message" hidden>Hidden</div>',
    STORY + '<p data-ad-preview="message">Other post</p>',
    STORY.replace("Need freight", '<div role="article">Only a reply</div>'),
])
def test_unverified_body_is_not_a_post(page, body):
    with pytest.raises(Layout):
        read(page, body)


@pytest.mark.parametrize("mode", ["loaded", "warning", "stop", "changed"])
def test_late_parent_after_scroll(page, monkeypatch, mode):
    agent, group = setup()
    agent.db.set("phase", 0)
    reader = Browser(page, agent.db)
    page.route(GROUP, lambda r: r.fulfill(content_type="text/html", body=feed("")))
    reader.go = Mock(side_effect=lambda url: page.goto(url))

    def scroll(*args):
        body = '<p data-ad-preview="message">Late original</p>'
        if mode == "warning":
            body += '<div role="alert">Action blocked</div>'
        if mode == "stop":
            agent.db.set("stop", "manual")
        if mode == "changed":
            page.locator("h3 a").evaluate("a => a.innerText='Different'")
        page.locator("section").evaluate("(el, html) => el.innerHTML=html", body)

    wheel = Mock(side_effect=scroll)
    monkeypatch.setattr(page.mouse, "wheel", wheel)
    try:
        if mode == "loaded":
            rows = reader.feed(group, diagnostic=True, pilot=True)
            assert [p["text"] for p in rows] == ["Late original"]
            assert reader.skipped == 0
        else:
            with pytest.raises((Danger, Layout)):
                reader.feed(group, diagnostic=True, pilot=True)
        wheel.assert_called_once()
        reader.go.assert_called_once()
        assert not agent.db.count("actions")
    finally:
        page.unroute(GROUP)

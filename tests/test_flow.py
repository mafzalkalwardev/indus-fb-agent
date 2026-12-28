import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from browser import Browser, Danger, Layout, Questions, canonical, check
from channels import Telegram
from demo import sample, setup
from governor import DAY, blocked, eligible
from language import Model, complete, safe
from main import evaluate
from store import config
from worker import Worker, gate, recover


class Flow(unittest.TestCase):
    def test_available_date(self):
        from language import CLASSIFY, version

        model = Model(self.a.db)
        for raw, expected in [("2026-12-27", "2026-12-27"), ("today", None), ("", None),
                              (None, None), ("2026-02-30", None), ("20261227", None)]:
            with self.subTest(raw=raw):
                model.ask = Mock(return_value=dict(category="driver_needs_load", language="en",
                    confidence=1, already_has_dispatcher_signals=False, urgency="today",
                    equipment=None, origin="Dallas", destination=None, reason="sample", available_date=raw))
                result = model.classify("Need a load from Dallas today")
                self.assertEqual(result["available_date"], expected)
                self.assertEqual(result["origin"], "Dallas")
                model.ask.assert_called_once_with(CLASSIFY, "Need a load from Dallas today")
        current = version()
        with patch("language.CLASSIFY", CLASSIFY + " changed"):
            self.assertNotEqual(current, version())

    def setUp(self):
        self.a, self.g = setup()
        self.db = self.a.db
        self.p = sample(self.a, self.g)
        self.c = self.a.model.classify(self.p["text"])

    def draft(self):
        self.a.ingest(self.g, self.p)
        self.a.drafts()

    def test_profile(self):
        self.assertTrue(complete(self.a.profile))
        self.assertFalse(complete(config("company")))
        self.assertFalse(safe("guaranteed loads", self.a.profile))

    def test_monitor(self):
        self.db.set("phase", 1)
        self.draft()
        self.draft()
        self.assertEqual(self.db.count("leads"), 1)
        self.assertEqual(self.db.count("actions"), 0)

    def test_filter(self):
        for change, result in [
            ({"confidence": 0.79}, "review"),
            ({"already_has_dispatcher_signals": True}, "review"),
            ({"category": "broker_posting_load"}, "ignore"),
        ]:
            self.assertEqual(eligible(self.db, self.p, self.c | change), result)
        self.assertEqual(eligible(self.db, self.p | {"comments": 9}, self.c), "crowded")
        self.assertEqual(
            eligible(self.db, self.p | {"posted_at": self.db.now() - 21600}, self.c),
            "stale",
        )

    def test_stop(self):
        self.a.command("stop")
        self.a.command("pause 1")
        self.db.clock += 3610
        self.assertEqual(blocked(self.db, "visit", self.g), "paused")
        self.a.command("resume")
        self.assertFalse(blocked(self.db, "visit", self.g))

    def test_caps(self):
        for _ in range(10):
            self.db.log("test", 1, "comment", "start")
        self.assertEqual(blocked(self.db, "comment", self.g, self.p, self.c), "cap")
        self.db.clock += 12 * 3600
        self.assertEqual(blocked(self.db, "visit", self.g), "inactive")

    def test_author(self):
        self.draft()
        self.a.command("lead 1 lost stop")
        self.db.clock += 20 * DAY
        self.p["posted_at"] = self.db.now()
        self.assertEqual(eligible(self.db, self.p, self.c), "suppressed")
        self.assertEqual(self.db.one("select status from actions")["status"], "skipped")

    def test_expire(self):
        self.draft()
        self.db.clock += 10800
        self.a.command("approve 1")
        self.assertEqual(self.db.one("select status from actions")["status"], "expired")

    def test_recover(self):
        self.draft()
        self.db.run("update actions set status='sending'")
        recover(self.db)
        self.assertTrue(self.db.get("stop"))
        self.assertEqual(self.db.one("select status from actions")["status"], "failed")

    def test_rules(self):
        for policy in ["restricted", "unclear", "forbidden"]:
            self.assertEqual(
                blocked(self.db, "post", self.g | {"promo_policy": policy}), "policy"
            )
        self.assertEqual(
            blocked(self.db, "comment", self.g | {"comments": 0}, self.p, self.c),
            "policy",
        )
        self.assertEqual(
            blocked(self.db, "join", self.g | {"status": "queued", "score": 59}),
            "join blocked",
        )

    def test_eval(self):
        self.assertFalse(evaluate(self.a, "eval/sample.csv"))
        self.assertTrue(gate(self.db, 4))

    def test_schema(self):
        m = Model(self.db)
        m.ask = Mock(return_value=self.c | {"confidence": True})
        self.assertRaises(ValueError, m.classify, "demo")

    def test_telegram(self):
        with patch.dict("os.environ", OWNER_ID="1", TELEGRAM_TOKEN="test"):
            t = Telegram(self.a)
            t.call = Mock(
                return_value=[
                    {
                        "update_id": 1,
                        "message": {
                            "chat": {"id": 1},
                            "from": {"id": 2},
                            "text": "stop",
                        },
                    }
                ]
            )
            t.poll()
            self.assertFalse(self.db.get("stop"))

    def test_send(self):
        self.draft()
        self.a.command("approve 1")
        b = Mock()
        b.about.return_value = dict(
            name="Demo",
            url=self.g["url"],
            members=3000,
            activity=10,
            privacy="public",
            rules="ok",
        )
        b.submit.return_value = "proof"
        w = Worker(self.a, b, Mock())
        w.send(self.db.one("select * from actions"))
        self.assertEqual(self.db.one("select status from leads")["status"], "replied")
        self.assertEqual(eligible(self.db, self.p, self.c), "suppressed")

    def test_phase4(self):
        self.db.set("phase", 4)
        self.db.set("opt_in", True)
        self.draft()
        self.assertEqual(
            self.db.one("select approved_by from actions")["approved_by"], "auto"
        )

    def test_url(self):
        self.assertRaises(Layout, canonical, "https://evil.example/groups/a")
        self.assertEqual(
            canonical("/groups/s/permalink/1?ref=test", True),
            "https://www.facebook.com/groups/s/posts/1",
        )


class DOM(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        cls.pw = sync_playwright().start()
        cls.chrome = cls.pw.chromium.launch(channel="chrome", headless=True)
        cls.page = cls.chrome.new_page()
        cls.page.route("**/*", lambda route: route.abort())

    @classmethod
    def tearDownClass(cls):
        cls.chrome.close()
        cls.pw.stop()

    def setUp(self):
        a, self.g = setup()
        self.b = Browser(self.page, a.db)
        self.b.shot = lambda: "fixture"

    def fixture(self, name):
        self.b.go = lambda url: self.page.set_content(
            Path("tests/fixtures/" + name + ".html").read_text(encoding="utf8")
        )

    def test_pages(self):
        self.fixture("search")
        self.assertEqual(self.b.search("load"), [self.g["url"]])
        self.fixture("about")
        self.assertEqual(self.b.about(self.g["url"])["members"], 8200)

    def test_comment_evidence(self):
        from browser import extract

        for lang, unit, action in [("en", "comments", "Comment"), ("es", "comentarios", "Comentar")]:
            template = Path("tests/fixtures/feed" + ("-es" if lang == "es" else "") + ".html").read_text("utf8")
            for evidence, expected in [("", 0), ("5 " + unit, 5), ("<i></i> 7", None),
                                       ('<div role="article">Reply</div>', None),
                                       ('<span aria-label="7"><svg></svg></span>', None),
                                       ("? " + unit, None)]:
                with self.subTest(lang=lang, evidence=evidence):
                    self.page.set_content(template.replace("2 " + unit, evidence + f"<button>{action}</button>"))
                    card = self.page.locator('[role=feed] > div')
                    self.assertEqual(extract(card, True)["comments"], expected)
                    if expected is None:
                        self.assertRaises(Layout, extract, card)
                    else:
                        post = extract(card)
                        self.assertEqual(post["comments"], expected)
                        if expected == 0:
                            post["posted_at"] = self.b.db.now() - 30
                            self.assertEqual(eligible(self.b.db, post, dict(category="driver_needs_load",
                                language=lang, confidence=1, already_has_dispatcher_signals=False)), "qualified")

    def test_feed(self):
        self.fixture("feed")
        p = self.b.feed(self.g)[0]
        self.assertEqual(p["comments"], 2)
        a = dict(type="comment", final_text="Demo response")
        self.assertEqual(
            self.b.submit(a, self.g, self.b.prepare(a, self.g, p)), "fixture"
        )

    def test_mixed_worker_feed(self):
        from playwright.sync_api import TimeoutError as FieldTimeout
        from browser import extract

        def card(i, author="Ana", body="Freight", when="4m"):
            return (f'<div role="article"><h3><a>{author}</a></h3>'
                    f'<a href="/groups/example/posts/{i}">{when}</a>'
                    f'<p data-ad-preview="message">{body}</p>2 comments</div>')

        def feed(cards):
            return '<div role="feed">' + cards + '</div>'

        bad = card(1, "Anonymous") + card(2, body="") + card(3, body="Text<button>See more</button>")
        self.b.go = lambda url: self.page.set_content(feed(bad + card(4, when="unknown") + card(5)))
        rows = self.b.feed(self.g)
        self.assertEqual([p["url"].split("/")[-1] for p in rows], ["4", "5"])
        self.assertIsNone(rows[0]["posted_at"])
        self.assertEqual(self.b.db.count("events", "action='feed_card' and outcome='skipped'"), 3)
        self.b.go = lambda url: self.page.set_content(feed(bad))
        self.assertRaises(Layout, self.b.feed, self.g)
        self.b.go = lambda url: self.page.set_content(feed(card(5)))
        self.b.db.run("insert into posts(url) values(?)", rows[1]["url"])
        with patch.object(self.page.mouse, "wheel", side_effect=lambda *a:
                          self.page.set_content(feed(card(6) + card(7) + card(7)))):
            def sometimes_timeout(card, **kwargs):
                if card.locator('a[href$="/6"]').count():
                    raise FieldTimeout("sensitive")
                return extract(card, **kwargs)

            with patch("browser.extract", side_effect=sometimes_timeout):
                posts = self.b.feed(self.g)
                self.assertEqual([p["url"] for p in posts], [self.g["url"] + "/posts/7"])
                self.assertEqual(self.b.skipped, 1)
        with patch("browser.extract", side_effect=Danger("warning")):
            self.assertRaises(Danger, self.b.feed, self.g)

    def test_pilot_missing_metadata(self):
        template = Path("tests/fixtures/feed.html").read_text(encoding="utf8")
        html = template.replace('<time datetime="2026-12-15T15:56:00Z">4m</time>', 'unknown').replace("2 comments", "")
        self.b.go = lambda url: self.page.set_content(html)
        row = self.b.feed(self.g, diagnostic=True, pilot=True)[0]
        self.assertIsNone(row["posted_at"])
        self.assertIsNone(row["comments"])
        self.assertEqual(self.b.feed(self.g), [row])
        self.assertRaises(Layout, self.b.prepare, dict(type="comment"), self.g, row)
        self.assertRaises(Layout, self.b.feed, self.g, diagnostic=True)
        classification = dict(category="driver_needs_load", language="en",
                              confidence=1, already_has_dispatcher_signals=False)
        self.assertEqual(eligible(self.b.db, row, classification), "review")

    def test_incomplete_article_does_not_hide_next_post(self):
        html = Path("tests/fixtures/feed.html").read_text(encoding="utf8")
        first = html.replace("<h3><a>Ana</a></h3>", "")
        second = html.replace("/posts/1", "/posts/2").replace("h3", "h4")
        self.b.go = lambda url: self.page.set_content(first + second)
        posts = self.b.feed(self.g, diagnostic=True, pilot=True)
        self.assertEqual(len(posts), 1)
        self.assertTrue(posts[0]["url"].endswith("/posts/2"))
        self.assertEqual(self.b.skipped, 1)
        self.b.go = lambda url: self.page.set_content(first)
        with self.assertRaisesRegex(Layout, "missing author link"):
            self.b.feed(self.g, diagnostic=True, pilot=True)

    def test_pilot_skips_field_timeout_but_never_account_warning(self):
        from playwright.sync_api import TimeoutError as FieldTimeout
        html = Path("tests/fixtures/feed.html").read_text(encoding="utf8")
        self.b.go = lambda url: self.page.set_content(html + html.replace("/posts/1", "/posts/2"))
        row = dict(url=self.g["url"] + "/posts/2")
        with patch("browser.extract", side_effect=[FieldTimeout("private"), row]):
            self.assertEqual(self.b.feed(self.g, diagnostic=True, pilot=True), [row])
        with patch("browser.extract", side_effect=Danger("account warning")):
            self.assertRaises(Danger, self.b.feed, self.g, diagnostic=True, pilot=True)

    def test_feed_card_with_comment_permalinks(self):
        html = """<div role="feed"><div><h3><a href="/groups/123/user/42">Driver</a></h3>
        <a href="/groups/example" aria-label="4 days">4d</a>
        <div data-ad-preview="message">Seeking freight</div><button>156 comments</button>
        <div role="article"><strong><a>Other person</a></strong>
        <a href="/groups/example/posts/83/?comment_id=55">2m</a>
        <div data-ad-preview="message">Comment, not a post</div></div></div></div>"""
        self.b.go = lambda url: self.page.set_content(html)
        rows = self.b.feed(self.g, diagnostic=True, pilot=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], "Seeking freight")
        self.assertEqual(rows[0]["author_name"], "Driver")
        self.assertEqual(rows[0]["url"], self.g["url"] + "/posts/83")
        self.assertGreater(time.time() - rows[0]["posted_at"], 3 * 86400)
        self.assertEqual(rows[0]["comments"], 156)
        html = html.replace('/groups/example" aria', '/groups/example/?ref=feed" aria')
        self.assertIsNotNone(self.b.feed(self.g, diagnostic=True, pilot=True)[0]["posted_at"])
        html = html.replace('<a href="/groups/example/?ref=feed" aria-label="4 days">4d</a>', '')
        parent = self.b.feed(self.g, diagnostic=True, pilot=True)[0]
        self.assertIsNone(parent["posted_at"])
        self.assertEqual(parent["text"], "Seeking freight")
        original = html
        html = html.replace("2m</a>", '2m</a><a href="/groups/example/posts/84/">other</a>')
        self.assertRaises(Layout, self.b.feed, self.g, diagnostic=True, pilot=True)
        html = original
        html = html.replace('<div data-ad-preview="message">Seeking freight</div>', '')
        self.assertRaises(Layout, self.b.feed, self.g, diagnostic=True, pilot=True)

    def test_parent_header_times(self):
        from browser import extract, pilot_source
        now = 1800000000
        for header, expected in [
            ('<a href="/groups/example" data-utime="1799999880">Post</a>', now - 120),
            ('<time datetime="2027-01-15T07:58:00Z"></time>', now - 120),
            ('<a href="/groups/example">Group</a><a href="/groups/example/?ref=x"><span aria-label="hace 2 horas">...</span></a>', now - 10800),
            ('<a href="/groups/example/posts/81">Post</a><abbr title="3 minutes ago"></abbr>', now - 240),
            ('<span role="link" aria-label="5 minutes ago">...</span>', now - 360),
            ('<a href="/groups/example">2h</a><a href="/groups/example">3m</a>', None),
            ('<a href="/groups/example/?comment_id=5">2m</a>', None),
            ('<a href="/groups/other">5m</a>', None),
            ('<time datetime="2027-01-15T07:58:00"></time>', None),
            ('', None),
        ]:
            with self.subTest(header=header), patch("browser.time.time", return_value=now):
                self.page.set_content(f"""<div role="feed"><div>
                  <h3><a href="/groups/example/user/42">Driver</a></h3>{header}
                  <p data-ad-preview="message">Looking for freight <time data-utime="1799999999">1s</time></p>
                  <div role="article" aria-label="Comment by Other">
                    <a href="/groups/example/posts/81/?comment_id=3">1m</a></div>
                  </div></div>""")
                card = self.page.locator('[role=feed] > div')
                row = extract(card, True, pilot_source(card, self.g["url"]))
                self.assertEqual(row["posted_at"], expected)

    def test_pilot_one_bounded_scroll(self):
        template = Path("tests/fixtures/feed.html").read_text("utf8")
        def cards(ids):
            return "".join(template.replace("/posts/1", f"/posts/{i}") for i in ids)
        self.b.go = Mock(side_effect=lambda url: self.page.set_content(cards([1, 2])))
        with patch.object(self.page.mouse, "wheel", side_effect=lambda *a:
                          self.page.set_content(cards([2, 3, 4, 5, 6, 7]))) as wheel:
            rows = self.b.feed(self.g, diagnostic=True, pilot=True)
            self.assertEqual([r["url"].split("/")[-1] for r in rows], list("12345"))
            wheel.assert_called_once()
            self.b.go.assert_called_once()
        with patch.object(self.page.mouse, "wheel", side_effect=lambda *a:
                          self.page.set_content('<div role="alert">Action blocked</div>')):
            self.assertRaises(Danger, self.b.feed, self.g, diagnostic=True, pilot=True)

    def test_pilot_does_not_scroll_at_limit(self):
        html = Path("tests/fixtures/feed.html").read_text("utf8")
        self.b.db.l["max_posts_per_visit"] = 1
        self.b.go = lambda url: self.page.set_content(html)
        with patch.object(self.page.mouse, "wheel") as wheel:
            self.assertEqual(len(self.b.feed(self.g, diagnostic=True, pilot=True)), 1)
            wheel.assert_not_called()

    def test_relative_post_times(self):
        from browser import post_time
        for label, age in [("2 hrs ago", 10800), ("hace 3 minutos", 240),
                           ("1 d", 172800), ("just now", 60), ("5 mins", 360)]:
            self.page.set_content(f'<a aria-label="{label}">Post</a>')
            self.assertEqual(post_time(self.page.locator("a"), 200000), 200000 - age)

    def test_post(self):
        self.fixture("post")
        a = dict(type="post", final_text="Demo promo")
        self.assertEqual(
            self.b.submit(a, self.g, self.b.prepare(a, self.g, None)), "fixture"
        )

    def test_join(self):
        self.fixture("join")
        a = dict(type="join")
        self.assertRaises(
            Questions, self.b.submit, a, self.g, self.b.prepare(a, self.g, None)
        )
        with patch("browser.config", return_value={"en": {"Why join?": "Read posts"}}):
            self.assertEqual(
                self.b.submit(a, self.g, self.b.prepare(a, self.g, None)), "fixture"
            )

    def test_spanish_join(self):
        import json

        self.fixture("join-es")
        g = self.g | {"language": "es"}
        bank = {"¿Por qué solicitas acceso?": "Leer publicaciones"}
        a = {"type": "join", "final_text": json.dumps(bank)}
        with patch("browser.config", return_value={"es": bank}):
            self.assertEqual(self.b.submit(a, g, self.b.prepare(a, g, None)), "fixture")
        self.assertEqual(json.loads(a["submitted_text"]), bank)

    def test_spanish_feed(self):
        self.fixture("feed-es")
        row = self.b.feed(self.g)[0]
        self.assertEqual(row["comments"], 2)
        self.assertEqual(row["author_name"], "María Silva")
        self.b.db.run("insert into posts(url) values(?)", row["url"])
        self.assertEqual(self.b.feed(self.g), [])

    def test_warning_context(self):
        for content in [
            '<div data-ad-preview="message">try again later</div>',
            '<div role="article" aria-label="Comment by Ana">captcha</div>',
            '<div data-testid="comment_body">try again later</div>',
            '<section aria-label="Group rules">Do not post captcha links</section>',
        ]:
            self.page.set_content(content)
            check(self.page)
        for role in ("dialog", "alert", "banner", "alertdialog", "status"):
            self.page.set_content(f'<div data-ad-preview="message"><div role="{role}">Action blocked</div></div>')
            self.assertRaises(Danger, check, self.page)
        for html in ['<div role="article">try again later</div>', '<main>CAPTCHA</main>',
                     '<div data-ad-preview="message">OK</div><section>Action blocked</section>',
                     '<div role="alert" aria-label="Temporarily blocked"></div>']:
            self.page.set_content(html)
            self.assertRaises(Danger, check, self.page)

    def test_session_fixtures(self):
        for name in ("login", "checkpoint", "captcha", "blocked"):
            self.fixture(name)
            self.b.go("local")
            self.assertRaises(Danger, check, self.page)

    def test_checkpoint(self):
        self.page.set_content("<div>Confirm your identity</div>")
        self.assertRaises(Danger, check, self.page)

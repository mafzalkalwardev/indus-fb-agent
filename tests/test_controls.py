import unittest
from datetime import timedelta
from unittest.mock import Mock, patch

from channels import mirror
from demo import sample, setup
from governor import DAY, blocked
from language import Model, similar, version
from worker import Worker, gate


class Controls(unittest.TestCase):
    def setUp(self):
        self.a, self.g = setup()
        self.d = self.a.db

    def test_limits(self):
        self.d.log("test", 1, "post", "start")
        self.assertEqual(blocked(self.d, "post", self.g), "spacing")
        self.d.clock += 1300
        self.assertEqual(blocked(self.d, "post", self.g), "cooldown")

    def test_promo(self):
        self.a.command("promo 1")
        self.a.command("approve 1")
        self.d.run("update actions set status='sent',sent_at=?", self.d.now())
        self.d.clock += 4 * DAY
        self.a.command("promo 1")
        self.assertEqual(self.d.count("actions"), 2)
        self.assertEqual(
            len({i["draft"] for i in self.d.all("select * from actions")}), 2
        )

    def test_dedupe(self):
        self.assertTrue(similar("Hello Dallas, call today!", "HELLO Dallas call today"))
        for i in [1, 2]:
            p = sample(self.a, self.g)
            self.a.ingest(self.g, p | {"url": p["url"] + str(i), "author_name": str(i)})
        self.a.drafts()
        x, y = self.d.all("select * from actions")
        self.assertFalse(similar(x["draft"], y["draft"]))

    def test_block(self):
        self.a.command("promo 1")
        self.a.command("approve 1")
        self.a.command("block-group 1")
        self.assertEqual(self.d.count("actions", "status='approved'"), 0)

    def test_stop_at_submit(self):
        self.a.command("promo 1")
        self.a.command("approve 1")
        b = Mock()
        t = Mock()
        t.poll.side_effect = lambda: self.a.command("stop")
        b.about.return_value = self.g | {"rules": "allowed"}
        Worker(self.a, b, t).send(self.d.one("select * from actions"))
        b.submit.assert_not_called()

    def test_join_expiry(self):
        self.d.run("update groups set status='candidate'")
        self.a.command("join 1")
        self.d.clock += DAY
        self.d.cleanup()
        self.assertEqual(self.a.group(1)["status"], "candidate")

    def test_declines(self):
        for i in range(3):
            self.d.run("insert into groups(url,status) values(?,'pending')", str(i))
            self.a.command("declined " + str(i + 2))
        self.assertEqual(self.d.get("join_pause"), self.d.now() + 7 * DAY)

    def test_phase2(self):
        self.d.set("phase", 1)
        self.d.set("channel_ok", True)
        self.d.set("eval", version())
        self.d.set("lead_alert", True)
        self.assertTrue(gate(self.d, 2))
        for i in range(1, 8):
            self.d.set(
                "coverage" + (self.d.local().date() - timedelta(days=i)).isoformat(), 10
            )
        self.assertFalse(gate(self.d, 2))
        self.d.stop("checkpoint")
        self.a.command("resume")
        self.assertTrue(gate(self.d, 2))

    def test_purge(self):
        self.a.ingest(self.g, sample(self.a, self.g))
        self.d.clock += 91 * DAY
        self.d.cleanup()
        self.assertFalse(self.d.one("select text from posts")["text"])
        self.assertEqual(self.d.count("leads"), 1)

    def test_sheet(self):
        import importlib.util

        if not importlib.util.find_spec("google"):
            self.skipTest("Install requirements-test.txt for optional Sheets test")
        try:
            import google.oauth2.service_account  # noqa: F401
        except ImportError:
            self.skipTest("Optional Google Auth is absent")
        with (
            patch.dict(
                "os.environ", SHEET_ID="test", GOOGLE_APPLICATION_CREDENTIALS="mock"
            ),
            patch(
                "google.oauth2.service_account.Credentials.from_service_account_file"
            ),
            patch("google.auth.transport.requests.AuthorizedSession") as session,
        ):
            mirror(self.d)
            data = session.return_value.__enter__.return_value.post.call_args.kwargs[
                "json"
            ]
            self.assertEqual(data["valueInputOption"], "RAW")
            self.assertEqual(len(data["data"]), 2)

    def test_budget(self):
        self.d.l["monthly_tokens"] = 1
        with (
            patch.dict("os.environ", LLM_MODEL="fixture"),
            patch("language.requests.post") as post,
        ):
            self.assertRaises(ValueError, Model(self.d).classify, "test")
            post.assert_not_called()

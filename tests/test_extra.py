import unittest
from unittest.mock import Mock

from demo import sample, setup
from worker import Worker


class Lifecycle(unittest.TestCase):
    def test_owner_edit(self):
        a, g = setup()
        a.ingest(g, sample(a, g))
        a.drafts()
        self.assertIn("Keep", a.command("edit 1 Demo Dispatch. Call somebody."))
        self.assertEqual(
            a.command("edit 1 Demo Dispatch here. Need a Dallas load? Send me a DM."),
            "approved",
        )

    def test_rotation(self):
        a, g = setup()
        b = Mock()
        b.feed.return_value = [sample(a, g)]
        a.db.set("phase", 1)
        w = Worker(a, b, Mock())
        w.tick()
        w.tick()
        b.feed.assert_called_once()
        self.assertEqual(a.db.count("leads"), 1)
        self.assertEqual(a.db.count("actions"), 0)
        self.assertEqual(a.db.get("cycle"), a.db.now())

    def test_low_confidence(self):
        a, g = setup()
        a.db.set("phase", 4)
        a.db.set("opt_in", True)
        a.model.classify = Mock(
            return_value=a.model.classify("test") | {"confidence": 0.89}
        )
        a.ingest(g, sample(a, g))
        a.drafts()
        self.assertEqual(a.db.one("select status from actions")["status"], "pending")

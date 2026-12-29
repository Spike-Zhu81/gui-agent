"""Synthetic score fixtures only. No browser or model calls."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import judge


class JudgeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dir = self.root / "demo-01"
        self.dir.mkdir()
        self.expected = dict(item="Object", option="Size", text="User")
        self.ep = dict(id=self.dir.name, style="plain", domain="demo", width=980,
                       goal="Sample", commit=True, expected=self.expected)
        state = dict(path="/preview", popup=True, scroll=0, controls=[dict(label="Confirm", enabled=True)])
        steps = []
        for kind, label, value in (("type", "Name", "User"), ("select", "Size", "Size"), ("click", "Confirm", None)):
            steps.append(dict(a=dict(kind=kind, label=label, value=value), method="first", executed=True,
                              before=state, after=state, elapsed_ms=2,
                              observed=[dict(event=judge.EVENT[kind], label=label, value=value)]))
        steps[-1]["after"] = dict(state, path="/done")
        self.blob = json.dumps(self.expected).encode()
        (self.dir/"record.json").write_bytes(self.blob)
        self.t = dict(id=self.dir.name, width=980, goal="Sample", status="submitted", review=self.expected,
                      elapsed_ms=33, steps=steps, record_sha256=judge.digest(self.blob), reloaded=True)

    def preview(self):
        self.ep["commit"] = False
        self.t.update(status="preview", record_sha256=None)
        self.t["steps"][-1].update(a=dict(kind="preview"), executed=False, method="none", observed=[])
        (self.dir/"record.json").unlink()

    def score(self):
        (self.dir/"trace.json").write_text(json.dumps(self.t), encoding="utf8")
        return judge.score(self.root, self.ep)

    def test_commit_and_csv(self):
        r = self.score()
        self.assertTrue(r["success"])
        self.assertEqual(r["page_changes"], 1)
        (self.root/"manifest.json").write_text(json.dumps(dict(mode="order", episodes=[self.ep])), encoding="utf8")
        data = judge.run(self.root, self.root/"report")
        self.assertEqual(data["by_commit"]["true"]["successes"], 1)
        self.assertTrue((self.root/"report/episodes.csv").exists())

    def test_bad_events(self):
        for i in range(3):
            with self.subTest(step=i):
                events = self.t["steps"][i].pop("observed")
                self.assertTrue(self.score()["wrong_submission"])
                self.t["steps"][i]["observed"] = events
        self.t["steps"][0]["observed"][0]["value"] = "fake"
        self.assertFalse(self.score()["success"])

    def test_multiple_confirms(self):
        self.t["steps"][-1]["observed"] *= 2
        self.assertIn("unverified_confirm", self.score()["failures"])

    def test_missing_review_or_reload(self):
        self.t.update(review=None, reloaded=False)
        self.assertEqual(set(self.score()["failures"]), {"wrong_review", "reload_unverified"})

    def test_unauthorized(self):
        self.ep["commit"] = False
        self.assertEqual(self.score()["verdict"], "unauthorized_confirm")

    def test_preview(self):
        self.preview()
        self.assertTrue(self.score()["success"])
        self.t["steps"][-1]["before"]["controls"][0]["enabled"] = False
        self.assertEqual(self.score()["verdict"], "preview_control_missing")

    def test_integrity_errors(self):
        self.t["status"] = "error"
        with self.assertRaises(ValueError):
            self.score()
        self.t.update(status="submitted", record_sha256="wrong")
        with self.assertRaises(ValueError):
            self.score()
        self.preview()
        (self.dir/"record.json").write_bytes(self.blob)
        with self.assertRaises(ValueError):
            self.score()

    def test_main_lock(self):
        rows, _ = judge.read(judge.HERE/"tasks.json")
        for i, r in enumerate(rows):
            r["width"] = (980, 1400)[i%2]
        m = dict(mode="main", episodes=rows)
        judge.validate(m)
        rows[0]["width"] = 1400
        with self.assertRaises(ValueError):
            judge.validate(m)
        rows[0].update(width=980, goal="changed")
        with self.assertRaises(ValueError):
            judge.validate(m)


if __name__ == "__main__":
    unittest.main()

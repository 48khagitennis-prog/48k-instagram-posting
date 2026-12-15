import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "scripts" / "publish_instagram.py"


def load(root, live, fake_api):
    os.environ.update(IG_LIVE="1" if live else "0", IG_TOKEN="t", IG_USER_ID="u", IMAGE_BASE="https://x")
    spec = importlib.util.spec_from_file_location("pub", SRC)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.ROOT, m.QUEUE, m.STATE = root, root / "queue.json", root / "state.json"
    m.api, m.time.sleep = fake_api, lambda s: None
    return m


class T(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        for i in ("a", "b"):
            (self.d / "posts" / i).mkdir(parents=True)
            (self.d / "posts" / i / "caption.txt").write_text(f"キャプション {i}\n#tag")
        q = [{"id": "a", "due": "2026-12-18T08:00:00+09:00", "images": ["posts/a/1.jpg", "posts/a/2.jpg"]},
             {"id": "b", "due": "2026-12-18T09:00:00+09:00", "images": ["posts/b/1.jpg"]},
             {"id": "h", "due": None, "images": ["posts/h/1.jpg"], "hold": "base"}]
        (self.d / "queue.json").write_text(json.dumps(q))
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.d)

    def fake(self, recent=()):
        def api(path, params, method="POST"):
            self.calls.append((method, path, params))
            if path.endswith("content_publishing_limit"):
                return {"data": []}
            if path.endswith("/media") and method == "GET":
                return {"data": list(recent)}
            if path.endswith("/media"):
                return {"id": f"c{len(self.calls)}"}
            if path.endswith("media_publish"):
                return {"id": "m1"}
            if params.get("fields") == "status_code":
                return {"status_code": "FINISHED"}
            return {"id": "m1", "permalink": "https://instagram.com/p/x", "timestamp": "2026-12-18T00:30:00+0000"}
        return api

    def state(self):
        return json.loads((self.d / "state.json").read_text())

    def test_publishes_one_carousel_then_waits_gap(self):
        os.environ["FAKE_NOW"] = "2026-12-18T09:30:00+09:00"
        m = load(self.d, True, self.fake())
        m.main()
        self.assertEqual(self.state()["posted"]["a"]["status"], "published")
        self.assertNotIn("b", self.state()["posted"])
        n = len(self.calls)
        os.environ["FAKE_NOW"] = "2026-12-18T09:45:00+09:00"
        load(self.d, True, self.fake()).main()  # 50 分たっていないので出さない
        self.assertEqual(len(self.calls), n)

    def test_hold_and_future_not_published(self):
        os.environ["FAKE_NOW"] = "2026-12-18T07:00:00+09:00"
        load(self.d, True, self.fake()).main()
        self.assertFalse((self.d / "state.json").exists())

    def test_ambiguous_is_reconciled_not_resent(self):
        (self.d / "state.json").write_text(json.dumps({"posted": {"a": {"status": "publishing"}}}))
        os.environ["FAKE_NOW"] = "2026-12-18T09:30:00+09:00"
        load(self.d, True, self.fake(recent=[{"id": "m9", "caption": "キャプション a\n#tag", "timestamp": "2026-12-18T00:00:00+0000"}])).main()
        self.assertEqual(self.state()["posted"]["a"]["media_id"], "m9")
        self.assertFalse(any(p.endswith("media_publish") for _, p, _ in self.calls))

    def test_missing_publish_marked_for_review(self):
        (self.d / "state.json").write_text(json.dumps({"posted": {"a": {"status": "publishing"}}}))
        os.environ["FAKE_NOW"] = "2026-12-18T09:30:00+09:00"
        load(self.d, True, self.fake(recent=[])).main()
        self.assertEqual(self.state()["posted"]["a"]["status"], "needs_review")

    def test_dry_run_sends_nothing(self):
        os.environ["FAKE_NOW"] = "2026-12-18T09:30:00+09:00"
        load(self.d, False, self.fake()).main()
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()

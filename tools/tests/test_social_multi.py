"""Offline tests for multi-photo Facebook posts. No network, no credentials, nothing is published."""
import json, os, sqlite3, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp()
os.environ["REMY_WORKSPACE"] = f"{TMP}/clawd"
os.environ["REMY_SECRETS"] = f"{TMP}/secrets"
os.environ["REMY_AGENT_DB"] = f"{TMP}/agent.sqlite"
os.environ["REMY_OWNER_ID"] = "+10000000001"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import remy_common as rc  # noqa: E402

OWNER = rc.OWNER_ID


class Base(unittest.TestCase):
    def setUp(self):
        for d in (rc.WORKSPACE / "social", rc.SECRETS / "state"):
            d.mkdir(parents=True, exist_ok=True)
        for f in (rc.WORKSPACE / "social").glob("*"):
            f.unlink()
        for f in (rc.SECRETS / "state").glob("*"):
            f.unlink()
        (rc.WORKSPACE / "ACTIVITY.md").write_text("")
        (rc.SECRETS / "meta.env").write_text("META_PAGE_TOKEN=tok\nMETA_PAGE_ID=123\n")
        for n in ("a.png", "b.png", "c.png"):
            (rc.WORKSPACE / "social" / n).write_bytes(b"x")
        (rc.WORKSPACE / "social" / "cap.txt").write_text("Hello world caption")
        self.calls = []
        self.uploaded = 0

    def fake_upload(self, c, path, temporary=True):
        self.uploaded += 1
        self.calls.append(("upload", Path(path).name, temporary))
        q = (rc.WORKSPACE / path).resolve()
        return f"pid{Path(path).stem}", f"https://cdn/{Path(path).stem}", q

    def fake_graph(self, path, params, method="POST"):
        self.calls.append(("graph", path, params))
        return {"id": "123_999"}

    def draft(self, *imgs, platform="facebook"):
        args = ["draft", "--platform", platform, "--caption-file", "social/cap.txt"]
        for i in imgs:
            args += ["--image-file", i]
        with mock.patch.object(rc, "_upload_unpublished", self.fake_upload), mock.patch.object(rc, "graph", self.fake_graph):
            return rc.social_main(args)

    def post_id(self):
        return next((rc.WORKSPACE / "social").glob("post-*.json")).stem

    def db(self, events):
        con = sqlite3.connect(os.environ["REMY_AGENT_DB"])
        con.execute("drop table if exists transcript_events")
        con.execute("create table transcript_events (created_at integer, event_json text)")
        for ts, ev in events:
            con.execute("insert into transcript_events values (?,?)", (ts, json.dumps(ev)))
        con.commit(); con.close()

    def shown_and_yes(self, shown_text, yes="👍", key="k1"):
        d = json.loads((rc.WORKSPACE / "social" / f"{self.post_id()}.json").read_text())
        t0 = int(rc.dt.datetime.fromisoformat(d["created"]).timestamp() * 1000)
        self.db([
            (t0 + 1000, {"message": {"role": "assistant", "content": [{"type": "toolCall", "name": "message", "arguments": {"text": shown_text}}]}}),
            (t0 + 2000, {"message": {"role": "user", "content": yes, "idempotencyKey": key,
                                     "__openclaw": {"senderId": OWNER, "transport": {"channel": "whatsapp"}}}}),
        ])

    def publish(self):
        with mock.patch.object(rc, "graph", self.fake_graph):
            return rc.social_publish_main([self.post_id()])


class DraftTests(Base):
    def test_order_and_unpublished_non_temporary(self):
        self.assertEqual(self.draft("social/b.png", "social/a.png", "social/c.png"), 0)
        d = json.loads((rc.WORKSPACE / "social" / f"{self.post_id()}.json").read_text())
        self.assertEqual([i["file"] for i in d["images"]], ["social/b.png", "social/a.png", "social/c.png"])
        self.assertTrue(all(c[2] is False for c in self.calls if c[0] == "upload"))

    def test_single_image_unchanged(self):
        self.assertEqual(self.draft("social/a.png"), 0)
        d = json.loads((rc.WORKSPACE / "social" / f"{self.post_id()}.json").read_text())
        self.assertNotIn("images", d)
        self.assertEqual(self.calls[0], ("upload", "a.png", True))

    def test_rejections(self):
        try:
            r = self.draft("social/a.png", "social/b.png", platform="instagram-reel")  # images on a Reel
        except SystemExit as e:
            r = e.code
        self.assertNotEqual(r, 0)
        self.assertNotEqual(self.draft("social/a.png", "social/a.png"), 0)
        self.assertNotEqual(self.draft(*[f"social/{i}.png" for i in range(11)]), 0)
        self.assertEqual(self.uploaded, 0)


class PublishTests(Base):
    def setUp(self):
        super().setUp()
        self.draft("social/b.png", "social/a.png", "social/c.png")
        self.calls.clear()

    def test_publishes_in_order_with_one_feed_call(self):
        self.shown_and_yes("Post: b.png a.png c.png — Hello world caption")
        self.assertEqual(self.publish(), 0)
        feed = [c for c in self.calls if c[0] == "graph"]
        self.assertEqual(len(feed), 1)
        self.assertEqual(feed[0][1], "123/feed")
        p = feed[0][2]
        self.assertEqual([json.loads(p[f"attached_media[{i}]"])["media_fbid"] for i in range(3)], ["pidb", "pida", "pidc"])
        self.assertEqual(p["message"], "Hello world caption")
        self.assertEqual(rc.daily_count("social"), 1)

    def test_refuses_if_an_image_was_not_shown(self):
        self.shown_and_yes("Post: b.png a.png — Hello world caption")
        self.assertNotEqual(self.publish(), 0)
        self.assertEqual(self.calls, [])

    def test_refuses_if_order_differs(self):
        self.shown_and_yes("Post: a.png b.png c.png — Hello world caption")
        self.assertNotEqual(self.publish(), 0)
        self.assertEqual(self.calls, [])

    def test_refuses_without_caption(self):
        self.shown_and_yes("b.png a.png c.png")
        self.assertNotEqual(self.publish(), 0)

    def test_refuses_without_yes(self):
        self.shown_and_yes("b.png a.png c.png Hello world caption", yes="what about the second one?")
        self.assertNotEqual(self.publish(), 0)
        self.assertEqual(self.calls, [])

    def test_daily_limit_and_approval_single_use(self):
        for _ in range(4):
            rc.daily_count("social", bump=True)
        self.shown_and_yes("b.png a.png c.png Hello world caption")
        self.assertNotEqual(self.publish(), 0)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()

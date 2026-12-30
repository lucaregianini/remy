"""Offline tests for Instagram/Facebook Reels. No network, no credentials, nothing is published."""
import json, os, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_social_multi import Base, rc  # noqa: E402  (shared temp workspace + transcript helpers)


class ReelBase(Base):
    def setUp(self):
        super().setUp()
        (rc.WORKSPACE / "social" / "reel.mp4").write_bytes(b"\x00" * 2048)
        self.uploads = []

    def fake_graph(self, path, params, method="POST"):
        self.calls.append(("graph", path, dict(params)))
        if path.endswith("/video_reels") and params.get("upload_phase") == "start":
            return {"video_id": "v77", "upload_url": "https://rupload.facebook.com/video-upload/v21.0/v77"}
        if path.endswith("/video_reels"):
            return {"success": True}
        if path == "123" and method == "GET":
            return {"instagram_business_account": {"id": "ig1"}}
        if path == "ig1/media":
            return {"id": "cont9"}
        if path == "cont9" and method == "GET":
            return {"status_code": "FINISHED"}
        if path == "ig1/media_publish":
            return {"id": "m5"}
        if path == "m5":
            return {"permalink": "https://www.instagram.com/reel/abc/"}
        return {"id": "x"}

    def fake_rupload(self, url, tok, data):
        self.uploads.append(url); self.calls.append(("rupload", url))
        return {"success": True}

    def reel_draft(self, platform="instagram-reel", video="social/reel.mp4", secs=15.0, extra=()):
        args = ["draft", "--platform", platform, "--caption-file", "social/cap.txt", "--video-file", video, *extra]
        with mock.patch.object(rc, "graph", self.fake_graph), mock.patch.object(rc, "_video_seconds", lambda q: secs):
            try:
                return rc.social_main(args)
            except SystemExit as e:  # path/type checks exit like the image checks do
                return e.code

    def publish(self):
        with mock.patch.object(rc, "graph", self.fake_graph), mock.patch.object(rc, "_rupload", self.fake_rupload):
            return rc.social_publish_main([self.post_id()])


class ReelDraftTests(ReelBase):
    def test_draft_uploads_nothing(self):
        self.assertEqual(self.reel_draft(), 0)
        d = json.loads((rc.WORKSPACE / "social" / f"{self.post_id()}.json").read_text())
        self.assertEqual(d["video_file"], "social/reel.mp4")
        self.assertEqual(self.calls, [])

    def test_rejections(self):
        self.assertNotEqual(self.reel_draft(platform="instagram"), 0)          # video on a photo post
        self.assertNotEqual(self.reel_draft(video="social/a.png"), 0)          # not a video
        self.assertNotEqual(self.reel_draft(video="../outside.mp4"), 0)        # outside workspace
        self.assertNotEqual(self.reel_draft(secs=2), 0)                        # too short
        self.assertNotEqual(self.reel_draft(secs=200), 0)                      # too long
        self.assertNotEqual(self.reel_draft(extra=["--image-file", "social/a.png"]), 0)
        self.assertEqual(list((rc.WORKSPACE / "social").glob("post-*.json")), [])

    def test_unknown_duration_is_allowed(self):
        self.assertEqual(self.reel_draft(secs=None), 0)


class ReelPublishTests(ReelBase):
    def test_instagram_reel(self):
        self.reel_draft("instagram-reel"); self.calls.clear()
        self.shown_and_yes("Here's the reel reel.mp4 Hello world caption")
        self.assertEqual(self.publish(), 0)
        media = [c for c in self.calls if c[0] == "graph" and c[1] == "ig1/media"][0][2]
        self.assertEqual((media["media_type"], media["upload_type"], media["caption"]), ("REELS", "resumable", "Hello world caption"))
        self.assertEqual(self.uploads, ["https://rupload.facebook.com/ig-api-upload/v21.0/cont9"])
        self.assertTrue(any(c[1] == "ig1/media_publish" for c in self.calls if c[0] == "graph"))
        self.assertFalse(any("video_reels" in str(c[1]) for c in self.calls))
        d = json.loads((rc.WORKSPACE / "social" / f"{self.post_id()}.json").read_text())
        self.assertEqual(d["links"], ["https://www.instagram.com/reel/abc/"])

    def test_facebook_reel(self):
        self.reel_draft("facebook-reel"); self.calls.clear()
        self.shown_and_yes("reel.mp4 Hello world caption")
        self.assertEqual(self.publish(), 0)
        phases = [c[2].get("upload_phase") for c in self.calls if c[0] == "graph" and c[1] == "123/video_reels"]
        self.assertEqual(phases, ["start", "finish"])
        fin = [c[2] for c in self.calls if c[0] == "graph" and c[2].get("upload_phase") == "finish"][0]
        self.assertEqual((fin["video_state"], fin["description"]), ("PUBLISHED", "Hello world caption"))
        self.assertEqual(self.uploads, ["https://rupload.facebook.com/video-upload/v21.0/v77"])

    def test_both_processes_instagram_before_facebook_goes_live(self):
        self.reel_draft("both-reel"); self.calls.clear()
        self.shown_and_yes("reel.mp4 Hello world caption")
        self.assertEqual(self.publish(), 0)
        order = [c[1] if c[0] == "graph" else "rupload" for c in self.calls]
        self.assertLess(order.index("cont9"), [i for i, c in enumerate(self.calls) if c[0] == "graph" and c[2].get("upload_phase") == "finish"][0])
        self.assertEqual(rc.daily_count("social"), 1)

    def test_refuses_without_seeing_video_or_caption_or_yes(self):
        self.reel_draft("both-reel"); self.calls.clear()
        for shown, yes in (("Hello world caption", "👍"), ("reel.mp4", "👍"), ("reel.mp4 Hello world caption", "hmm change the music?")):
            self.shown_and_yes(shown, yes=yes)
            self.assertNotEqual(self.publish(), 0)
        self.assertEqual(self.calls, [])

    def test_check_does_not_publish(self):
        self.reel_draft("instagram-reel"); self.calls.clear()
        with mock.patch.object(rc, "graph", self.fake_graph), mock.patch.object(rc, "_rupload", self.fake_rupload):
            self.assertEqual(rc.social_main(["check", self.post_id()]), 0)
        self.assertFalse(any(c[0] == "graph" and c[1] == "ig1/media_publish" for c in self.calls))


if __name__ == "__main__":
    unittest.main()

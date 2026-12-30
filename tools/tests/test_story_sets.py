"""Offline tests for Instagram story sets (several stories, one approval). No network."""
import json, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_social_multi import Base, rc  # noqa: E402


class StoryBase(Base):
    def setUp(self):
        super().setUp()
        self.fail_on = None
        self.published = []

    def fake_graph(self, path, params, method="POST"):
        self.calls.append(("graph", path, dict(params)))
        if path == "123" and method == "GET":
            return {"instagram_business_account": {"id": "ig1"}}
        if path == "ig1/media":
            if self.fail_on and params.get("image_url", "").endswith(self.fail_on):
                raise RuntimeError("Meta API 400: bad image")
            return {"id": "c-" + params["image_url"].rsplit("/", 1)[-1]}
        if path.startswith("c-") and method == "GET":
            return {"status_code": "FINISHED"}
        if path == "ig1/media_publish":
            self.published.append(params["creation_id"]); return {"id": "m" + str(len(self.published))}
        return {"id": "x"}

    def story_draft(self, *imgs):
        args = ["draft", "--platform", "instagram-story"]
        for i in imgs:
            args += ["--image-file", i]
        with mock.patch.object(rc, "_upload_unpublished", self.fake_upload), mock.patch.object(rc, "graph", self.fake_graph):
            try:
                return rc.social_main(args)
            except SystemExit as e:
                return e.code

    def draft_json(self):
        return json.loads((rc.WORKSPACE / "social" / f"{self.post_id()}.json").read_text())


class StorySetTests(StoryBase):
    def test_draft_keeps_order_and_uses_temporary_uploads(self):
        self.assertEqual(self.story_draft("social/c.png", "social/a.png", "social/b.png"), 0)
        self.assertEqual([i["file"] for i in self.draft_json()["images"]], ["social/c.png", "social/a.png", "social/b.png"])
        self.assertTrue(all(x[2] is True for x in self.calls if x[0] == "upload"))
        self.assertFalse(any(x[0] == "graph" and x[1] == "ig1/media_publish" for x in self.calls))

    def test_one_yes_publishes_all_in_order_counts_once(self):
        self.story_draft("social/c.png", "social/a.png", "social/b.png"); self.calls.clear()
        self.shown_and_yes("Three stories: c.png a.png b.png")
        self.assertEqual(self.publish(), 0)
        self.assertEqual(self.published, ["c-c", "c-a", "c-b"])
        self.assertEqual(rc.daily_count("social"), 1)
        self.assertEqual(self.draft_json()["status"], "published")

    def test_refuses_if_not_all_shown_or_wrong_order(self):
        self.story_draft("social/c.png", "social/a.png", "social/b.png"); self.calls.clear()
        self.shown_and_yes("c.png a.png")
        self.assertNotEqual(self.publish(), 0)
        self.shown_and_yes("a.png c.png b.png", key="k2")
        self.assertNotEqual(self.publish(), 0)
        self.assertEqual(self.published, [])

    def test_failure_midway_saves_progress_and_resumes_without_reposting(self):
        self.story_draft("social/c.png", "social/a.png", "social/b.png"); self.calls.clear()
        self.fail_on = "/a"
        self.shown_and_yes("c.png a.png b.png")
        self.assertNotEqual(self.publish(), 0)
        self.assertEqual(self.published, ["c-c"])
        self.assertEqual(self.draft_json()["published_stories"], ["social/c.png"])
        self.assertEqual(rc.daily_count("social"), 1)
        self.fail_on = None
        self.shown_and_yes("c.png a.png b.png", key="k2")
        self.assertEqual(self.publish(), 0)
        self.assertEqual(self.published, ["c-c", "c-a", "c-b"])
        self.assertEqual(rc.daily_count("social"), 1)

    def test_single_story_unchanged(self):
        self.assertEqual(self.story_draft("social/a.png"), 0)
        self.assertNotIn("images", self.draft_json())

    def test_limits(self):
        self.assertNotEqual(self.story_draft(*[f"social/s{i}.png" for i in range(11)]), 0)
        self.assertNotEqual(self.story_draft("social/a.png", "social/a.png"), 0)


if __name__ == "__main__":
    unittest.main()

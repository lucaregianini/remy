"""Offline tests for Instagram carousels. No network, no credentials, nothing is published."""
import json, unittest
from unittest import mock
from test_social_multi import Base, rc


class CarouselBase(Base):
    def fake_graph(self, path, params, method="POST"):
        self.calls.append(("graph", path, dict(params)))
        if method == "GET" and "status_code" in params.get("fields", ""):
            return {"status_code": "FINISHED"}
        if method == "GET" and params.get("fields") == "permalink":
            return {"permalink": "https://instagram.com/p/x"}
        if path.endswith("/media"):
            n = sum(1 for c in self.calls if c[1].endswith("/media"))
            return {"id": f"cont{n}"}
        if path.endswith("/media_publish"):
            return {"id": "media1"}
        return {"id": "123_999"}

    def setUp(self):
        super().setUp()
        (rc.SECRETS / "meta.env").write_text("META_PAGE_TOKEN=tok\nMETA_PAGE_ID=123\nMETA_IG_USER_ID=ig1\n")


class CarouselDraft(CarouselBase):
    def test_instagram_carousel_draft_keeps_order(self):
        self.assertEqual(self.draft("social/c.png", "social/a.png", "social/b.png", platform="instagram"), 0)
        d = json.loads((rc.WORKSPACE / "social" / f"{self.post_id()}.json").read_text())
        self.assertEqual([i["file"] for i in d["images"]], ["social/c.png", "social/a.png", "social/b.png"])
        self.assertTrue(all(c[2] is False for c in self.calls if c[0] == "upload"))

    def test_several_stories_make_a_story_set(self):
        # since 2026-11-26 several images on instagram-story are a story set (see test_story_sets.py)
        self.assertEqual(self.draft("social/a.png", "social/b.png", platform="instagram-story"), 0)
        self.assertTrue(all(c[2] is True for c in self.calls if c[0] == "upload"))


class CarouselPublish(CarouselBase):
    def setUp(self):
        super().setUp()
        self.draft("social/c.png", "social/a.png", "social/b.png", platform="instagram")
        self.calls.clear()

    def test_children_in_order_then_parent_then_publish(self):
        self.shown_and_yes("Carousel: c.png a.png b.png — Hello world caption")
        with mock.patch("time.sleep"):
            self.assertEqual(self.publish(), 0)
        media = [c for c in self.calls if c[1] == "ig1/media"]
        self.assertEqual([m[2].get("image_url") for m in media[:3]], ["https://cdn/c", "https://cdn/a", "https://cdn/b"])
        self.assertTrue(all(m[2].get("is_carousel_item") == "true" for m in media[:3]))
        parent = media[3][2]
        self.assertEqual(parent["media_type"], "CAROUSEL")
        self.assertEqual(parent["children"], "cont1,cont2,cont3")
        self.assertEqual(parent["caption"], "Hello world caption")
        self.assertEqual([c[1] for c in self.calls if c[1].endswith("media_publish")], ["ig1/media_publish"])
        self.assertFalse(any(c[1] == "123/feed" for c in self.calls))
        self.assertEqual(rc.daily_count("social"), 1)

    def test_refuses_if_order_differs(self):
        self.shown_and_yes("Carousel: a.png c.png b.png — Hello world caption")
        self.assertNotEqual(self.publish(), 0)
        self.assertEqual(self.calls, [])

    def test_refuses_without_yes(self):
        self.shown_and_yes("c.png a.png b.png Hello world caption", yes="hmm wait")
        self.assertNotEqual(self.publish(), 0)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()

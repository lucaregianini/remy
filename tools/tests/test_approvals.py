"""What counts as an approval, and what must never count."""
import json, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_mail_cc_attach import FakeSMTP, MailBase  # noqa: E402
from test_social_multi import OWNER, rc  # noqa: E402

FULL = "To news@paper.example. Subject: Pitch. Hello press"


class YesTests(unittest.TestCase):
    def test_clear_yes(self):
        for t in ("👍", "👍🏽", "✅", "yes", "Yes!", "ok", "okay, send it", "send both", "go ahead", "Yes please, post it now",
                  "looks good, send it", "do it", "approved"):
            self.assertTrue(rc.is_yes(t), t)

        for t in ("good stuff. send it", "post the insta stories.", "post the next one", "next post it", "post reel",
                  "perfect, send them all out"):  # how people really text
            self.assertTrue(rc.is_yes(t), t)

    def test_not_a_yes(self):
        for t in ("okay ill talk to claude", "Ill post the last one myself", "ok I'll check later", "sure, but change the title", "send me the numbers first",
                  "yes?", "is it ok to send?", "don't send it", "do not post", "no", "looks good", "thanks", "nice",
                  "post office opens at nine", "send it tomorrow", "yesterday was ok", "👎", "ok 👎", "", "yes " * 60):
            self.assertFalse(rc.is_yes(t), t)


class ConversationTests(MailBase):
    """Whole conversations: `msgs` is a list of (who, text)."""
    def setUp(self):
        super().setUp()
        self.draft()

    def talk(self, *msgs, sender=OWNER, channel="whatsapp"):
        d = json.loads((rc.OUTBOX / f"{self.did()}.json").read_text())
        t0 = int(rc.dt.datetime.fromisoformat(d["created"]).timestamp() * 1000)
        rows = []
        for n, (who, text) in enumerate(msgs, 1):
            m = {"role": "assistant", "content": [{"type": "text", "text": text}]} if who == "remy" else {
                "role": "user", "content": text, "idempotencyKey": f"m{n}",
                "__openclaw": {"senderId": sender, "transport": {"channel": channel}}}
            rows.append((t0 + n * 1000, {"message": m}))
        self.db(rows)

    def assertSent(self, yes):
        self.assertEqual(self.send() == 0, yes)
        self.assertEqual(len(FakeSMTP.sent), 1 if yes else 0)

    def test_shown_then_yes(self):
        self.talk(("remy", FULL), ("owner", "send it")); self.assertSent(True)

    def test_yes_before_seeing_it(self):
        self.talk(("owner", "send it"), ("remy", FULL)); self.assertSent(False)

    def test_ok_inside_another_sentence(self):
        self.talk(("remy", FULL), ("owner", "okay ill talk to claude")); self.assertSent(False)

    def test_yes_taken_back(self):
        self.talk(("remy", FULL), ("owner", "yes"), ("owner", "wait, stop")); self.assertSent(False)

    def test_wait_then_yes(self):
        self.talk(("remy", FULL), ("owner", "hmm wait"), ("owner", "ok send it")); self.assertSent(True)

    def test_text_was_not_shown(self):
        self.talk(("remy", "Email to news@paper.example about the Pitch is ready"), ("owner", "send it")); self.assertSent(False)

    def test_old_yes_runs_out(self):
        self.talk(("remy", FULL), ("owner", "send it"))
        real = rc.now
        rc.now = lambda: real() + rc.dt.timedelta(hours=7)
        try:
            self.assertSent(False)
        finally:
            rc.now = real

    def test_someone_else_says_yes(self):
        self.talk(("remy", FULL), ("owner", "send it"), sender="+10000000009"); self.assertSent(False)

    def test_yes_from_another_channel(self):
        self.talk(("remy", FULL), ("owner", "send it"), channel="email"); self.assertSent(False)

    def test_draft_edited_after_creation(self):
        f = rc.OUTBOX / f"{self.did()}.json"
        d = json.loads(f.read_text()); d["body"] = "Something else"; f.write_text(json.dumps(d))
        self.talk(("remy", "To news@paper.example. Subject: Pitch. Something else"), ("owner", "send it")); self.assertSent(False)

    def test_one_yes_sends_once(self):
        self.talk(("remy", FULL), ("owner", "send it")); self.assertSent(True)
        f = rc.OUTBOX / f"{self.did()}.json"
        d = json.loads(f.read_text()); d["status"] = "pending"; f.write_text(json.dumps(d))
        self.assertNotEqual(self.send(), 0); self.assertEqual(len(FakeSMTP.sent), 1)

    def test_no_owner_configured(self):
        self.talk(("remy", FULL), ("owner", "send it"), sender="")
        old, rc.OWNER_ID = rc.OWNER_ID, ""
        try:
            self.assertSent(False)
        finally:
            rc.OWNER_ID = old


if __name__ == "__main__":
    unittest.main()

"""Offline tests for email CC + attachments. Fake SMTP/IMAP, nothing is sent."""
import email, email.policy, json, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_social_multi import Base, rc, OWNER  # noqa: E402


class FakeSMTP:
    sent = []
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def starttls(self, **k): pass
    def login(self, *a): pass
    def send_message(self, msg): FakeSMTP.sent.append(msg)


class MailBase(Base):
    def setUp(self):
        super().setUp()
        (rc.SECRETS / "mail.env").write_text("MAIL_USER=me@example.org\nMAIL_APP_PASSWORD=x\n")
        rc.OUTBOX.mkdir(parents=True, exist_ok=True)
        for f in rc.OUTBOX.glob("*"):
            f.unlink()
        (rc.WORKSPACE / "outbox" / "body.txt").write_text("Hello press")
        (rc.WORKSPACE / "assets").mkdir(exist_ok=True)
        (rc.WORKSPACE / "assets" / "kit.pdf").write_bytes(b"%PDF-1.4 kit")
        (rc.WORKSPACE / "assets" / "hero.png").write_bytes(b"\x89PNG hero")
        FakeSMTP.sent = []

    def draft(self, *extra):
        args = ["draft", "--to", "news@paper.example", "--subject", "Pitch", "--body-file", "outbox/body.txt",
                "--from", "team@example.com", *extra]
        try:
            return rc.mail_main(args)
        except SystemExit as e:
            return e.code

    def did(self):
        return next(rc.OUTBOX.glob("mail-*.json")).stem

    def approve(self, shown):
        d = json.loads((rc.OUTBOX / f"{self.did()}.json").read_text())
        t0 = int(rc.dt.datetime.fromisoformat(d["created"]).timestamp() * 1000)
        self.db([
            (t0 + 1000, {"message": {"role": "assistant", "content": [{"type": "text", "text": shown}]}}),
            (t0 + 2000, {"message": {"role": "user", "content": "send it", "idempotencyKey": "m1",
                                     "__openclaw": {"senderId": OWNER, "transport": {"channel": "whatsapp"}}}}),
        ])

    def send(self):
        with mock.patch.object(rc.smtplib, "SMTP", FakeSMTP), mock.patch.object(rc, "imap_connect", side_effect=Exception("offline")):
            return rc.mail_send_main([self.did(), "--to", "news@paper.example", "--from", "team@example.com"])


class CcAttachTests(MailBase):
    def test_sends_cc_and_attachments(self):
        self.assertEqual(self.draft("--cc", "editor@paper.example", "--attach", "assets/kit.pdf", "--attach", "assets/hero.png"), 0)
        self.approve("To news@paper.example, cc editor@paper.example, with kit.pdf and hero.png attached. Subject: Pitch. Hello press")
        self.assertEqual(self.send(), 0)
        msg = FakeSMTP.sent[0]
        self.assertEqual(msg["Cc"], "editor@paper.example")
        names = [p.get_filename() for p in msg.iter_attachments()]
        self.assertEqual(names, ["kit.pdf", "hero.png"])
        self.assertEqual(next(msg.iter_attachments()).get_content_type(), "application/pdf")

    def test_refuses_if_cc_not_shown(self):
        self.draft("--cc", "editor@paper.example")
        self.approve("To news@paper.example. Subject: Pitch. Hello press")
        self.assertNotEqual(self.send(), 0)
        self.assertEqual(FakeSMTP.sent, [])

    def test_refuses_if_attachment_not_shown(self):
        self.draft("--attach", "assets/kit.pdf", "--attach", "assets/hero.png")
        self.approve("To news@paper.example with kit.pdf. Subject: Pitch. Hello press")
        self.assertNotEqual(self.send(), 0)

    def test_refuses_if_file_changed_after_draft(self):
        self.draft("--attach", "assets/kit.pdf")
        (rc.WORKSPACE / "assets" / "kit.pdf").write_bytes(b"something else")
        self.approve("To news@paper.example with kit.pdf. Subject: Pitch. Hello press")
        self.assertNotEqual(self.send(), 0)
        self.assertEqual(FakeSMTP.sent, [])

    def test_draft_rejections(self):
        self.assertNotEqual(self.draft("--cc", "not an address"), 0)
        self.assertNotEqual(self.draft("--attach", "../secrets/mail.env"), 0)
        self.assertNotEqual(self.draft("--attach", "outbox/missing.pdf"), 0)
        (rc.WORKSPACE / "assets" / "x.sh").write_text("echo")
        self.assertNotEqual(self.draft("--attach", "assets/x.sh"), 0)
        self.assertEqual(list(rc.OUTBOX.glob("mail-*.json")), [])

    def test_plain_email_unchanged(self):
        self.assertEqual(self.draft(), 0)
        self.approve("Draft to news@paper.example. Subject: Pitch. Hello press")
        self.assertEqual(self.send(), 0)
        msg = FakeSMTP.sent[0]
        self.assertIsNone(msg["Cc"])
        self.assertEqual(list(msg.iter_attachments()), [])


if __name__ == "__main__":
    unittest.main()

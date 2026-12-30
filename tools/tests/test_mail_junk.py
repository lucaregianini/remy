"""Offline tests: Remy reads Junk as well as the inbox (fake IMAP server, no network)."""
import contextlib, io, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_social_multi import Base, rc  # noqa: E402


def raw(frm, subj, date, body="hello"):
    return (f"From: {frm}\r\nTo: support@example.com\r\nSubject: {subj}\r\nDate: {date}\r\n"
            f"Message-ID: <{subj.replace(' ', '')}@x>\r\n\r\n{body}\r\n").encode()


class FakeIMAP:
    def __init__(self, folders):
        self.folders, self.cur = folders, None
    def select(self, name, readonly=True):
        name = name.strip('"')
        if name not in self.folders:
            return "NO", [b"no such folder"]
        self.cur = name; return "OK", [b"1"]
    def uid(self, cmd, *args):
        box = self.folders[self.cur]
        if cmd == "SEARCH":
            crit = list(args[1:]); uids = sorted(box)
            if "UID" in crit:
                lo = int(crit[crit.index("UID") + 1].split(":")[0]); uids = [u for u in uids if u >= lo] or uids[-1:]
            return "OK", [" ".join(map(str, uids)).encode()]
        if cmd == "FETCH":
            out = []
            for u in [int(x) for x in args[0].decode().split(",")]:
                if u in box:
                    out.append((f"{u} (UID {u} FLAGS ())".encode(), box[u])); out.append(b")")
            return "OK", out
    def logout(self): pass


class JunkTests(Base):
    def setUp(self):
        super().setUp()
        (rc.SECRETS / "mail.env").write_text("MAIL_USER=me@example.org\nMAIL_APP_PASSWORD=x\n")
        self.box = {
            "INBOX": {5: raw("a@shop.example", "Inbox order", "Mon, 16 Nov 2026 10:00:00 +0100")},
            "Junk": {7: raw("press@paper.example", "Interview request", "Mon, 16 Nov 2026 11:00:00 +0100", "real press mail")},
        }

    def run_mail(self, *args):
        buf = io.StringIO()
        with mock.patch.object(rc, "imap_connect", lambda cfg: FakeIMAP(self.box)), contextlib.redirect_stdout(buf):
            code = rc.mail_main(list(args))
        return code, buf.getvalue()

    def test_list_includes_junk_newest_first(self):
        code, out = self.run_mail("list", "--days", "3650")
        self.assertEqual(code, 0)
        lines = out.strip().splitlines()
        self.assertTrue(lines[0].startswith("J7\t") and "[in Junk]" in lines[0], out)
        self.assertTrue(lines[1].startswith("5\t") and "Junk" not in lines[1], out)

    def test_read_junk_message(self):
        code, out = self.run_mail("read", "J7")
        self.assertEqual(code, 0)
        self.assertIn("real press mail", out); self.assertIn("in Junk", out)
        code, out = self.run_mail("read", "5")
        self.assertIn("Inbox order", out); self.assertNotIn("in Junk", out)

    def test_new_reports_junk_after_first_run(self):
        self.assertIn("First run", self.run_mail("new", "--cursor", "t")[1])
        self.box["Junk"][9] = raw("lead@hotel.example", "Bulk order", "Mon, 16 Nov 2026 12:00:00 +0100")
        self.box["INBOX"][6] = raw("b@x.example", "Hi", "Mon, 16 Nov 2026 12:30:00 +0100")
        code, out = self.run_mail("new", "--cursor", "t")
        self.assertIn("J9\t", out); self.assertIn("6\t", out)
        self.assertIn("No new mail", self.run_mail("new", "--cursor", "t")[1])

    def test_existing_inbox_cursor_keeps_working(self):
        rc._cursor("old", 5)  # cursor from before Junk support
        self.box["INBOX"][6] = raw("b@x.example", "Hi", "Mon, 16 Nov 2026 12:30:00 +0100")
        code, out = self.run_mail("new", "--cursor", "old")
        self.assertIn("6\t", out)
        self.assertNotIn("J7", out)  # old Junk isn't dumped on the first run

    def test_no_junk_folder_is_fine(self):
        del self.box["Junk"]
        code, out = self.run_mail("list", "--days", "3650")
        self.assertEqual(code, 0); self.assertIn("Inbox order", out)

    def test_bad_uid(self):
        with mock.patch.object(rc, "imap_connect", lambda cfg: FakeIMAP(self.box)):
            with self.assertRaises(SystemExit):
                rc.mail_main(["read", "J7; rm"])


if __name__ == "__main__":
    unittest.main()

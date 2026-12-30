"""Approval check must read transcript events that OpenClaw stored zstd-compressed (event_json NULL)."""
import json, os, shutil, sqlite3, subprocess, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_social_multi import Base, rc, OWNER  # noqa: E402

HAVE_ZSTD = shutil.which("zstd") is not None


def zc(obj):
    return subprocess.run(["zstd", "-cq"], input=json.dumps(obj).encode(), capture_output=True, check=True).stdout


class ZstdApprovalTests(Base):
    def make_db(self, rows):
        con = sqlite3.connect(os.environ["REMY_AGENT_DB"])
        con.execute("drop table if exists transcript_events")
        con.execute("create table transcript_events (created_at integer, event_json text, event_zstd blob)")
        con.executemany("insert into transcript_events values (?,?,?)", rows)
        con.commit(); con.close()

    def events(self, t0, compress_shown, yes="send both"):
        shown = {"message": {"role": "assistant", "content": [{"type": "text", "text": "Draft to hello@cafe.example: Hi there..."}]}}
        reply = {"message": {"role": "user", "content": yes, "idempotencyKey": "z1",
                             "__openclaw": {"senderId": OWNER, "transport": {"channel": "whatsapp"}}}}
        a = (t0 + 1000, None, zc(shown)) if compress_shown else (t0 + 1000, json.dumps(shown), None)
        return [a, (t0 + 2000, json.dumps(reply), None)]

    @unittest.skipUnless(HAVE_ZSTD, "zstd CLI not installed")
    def test_compressed_preview_counts(self):
        created = rc.now().isoformat()
        t0 = int(rc.dt.datetime.fromisoformat(created).timestamp() * 1000)
        self.make_db(self.events(t0, compress_shown=True))
        ok, why = rc.owner_ok(created, ["hello@cafe.example"], "email")
        self.assertTrue(ok, why)

    @unittest.skipUnless(HAVE_ZSTD, "zstd CLI not installed")
    def test_compressed_still_needs_yes(self):
        created = rc.now().isoformat()
        t0 = int(rc.dt.datetime.fromisoformat(created).timestamp() * 1000)
        self.make_db(self.events(t0, compress_shown=True, yes="wait, change the subject?"))
        ok, _ = rc.owner_ok(created, ["hello@cafe.example"], "email")
        self.assertFalse(ok)

    def test_plain_json_still_works_and_old_schema(self):
        created = rc.now().isoformat()
        t0 = int(rc.dt.datetime.fromisoformat(created).timestamp() * 1000)
        self.make_db(self.events(t0, compress_shown=False))
        ok, why = rc.owner_ok(created, ["hello@cafe.example"], "email")
        self.assertTrue(ok, why)


if __name__ == "__main__":
    unittest.main()

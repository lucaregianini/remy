"""Offline tests for remy-remind against a fake `openclaw` CLI (no gateway, no network)."""
import contextlib, io, json, os, stat, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_social_multi import Base, rc  # noqa: E402

# Node prints this on stderr when OpenClaw opens its SQLite store; it used to break every JSON parse.
WARN = "(node:42) ExperimentalWarning: SQLite is an experimental feature and might change at any time\n"

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
db = os.environ["FAKE_OC_DB"]
jobs = json.load(open(db)) if os.path.exists(db) else []
a = sys.argv[1:]
sys.stderr.write(os.environ.get("FAKE_OC_WARN", ""))
if a[:2] == ["cron", "list"]:
    print(json.dumps({"jobs": jobs, "total": len(jobs)}, indent=2))
elif a[:2] == ["cron", "add"]:
    if "--agent" not in a:  # the real gateway refuses this once more than one agent is configured
        sys.stderr.write("invalid cron.add params: Multiple agents are configured, but this operation has no explicit owner.\n")
        sys.exit(1)
    open(db + ".agent", "w").write(a[a.index("--agent") + 1])
    name = a[a.index("--name") + 1]
    job = {"id": "job%d" % (len(jobs) + 1), "name": name, "enabled": True,
           "schedule": {"kind": "at", "at": "2030-07-01T14:00:00.000Z"}, "state": {"nextRunAtMs": 1909226400000}}
    jobs.append(job); json.dump(jobs, open(db, "w"))
    print(json.dumps(job, indent=2))
elif a[:2] == ["cron", "rm"]:
    jobs = [j for j in jobs if j["id"] != a[2]]; json.dump(jobs, open(db, "w"))
    print(json.dumps({"ok": True, "removed": True}))
else:
    sys.exit(3)
'''


class RemindTests(Base):
    def setUp(self):
        super().setUp()
        self.td = tempfile.TemporaryDirectory()
        b = Path(self.td.name) / "openclaw"
        b.write_text(FAKE); b.chmod(b.stat().st_mode | stat.S_IEXEC)
        self.env = {"PATH": f"{self.td.name}:{os.environ['PATH']}", "FAKE_OC_DB": f"{self.td.name}/db.json",
                    "FAKE_OC_WARN": WARN}
        self.old = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)

    def tearDown(self):
        for k, v in self.old.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        self.td.cleanup()

    def run_cmd(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = rc.remind_main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_add_list_cancel_with_node_warnings(self):
        code, out, err = self.run_cmd("add", "--at", "2030-07-01T16:00", "--text", "call Ben")
        self.assertEqual(code, 0, err)
        self.assertIn("id job1", out)
        self.assertIn("16:00 (Malta time)", out)
        self.assertEqual(Path(f"{self.td.name}/db.json.agent").read_text(), "main")  # Remy's agent owns the reminder
        code, out, err = self.run_cmd("list")
        self.assertEqual(code, 0, err)
        self.assertIn("job1", out)
        self.assertIn("16:00 Malta", out)  # 14:00Z is 16:00 in Malta (summer), not the raw UTC string
        self.assertIn("call Ben", out)
        code, out, err = self.run_cmd("cancel", "job1")
        self.assertEqual((code, out.strip()), (0, "Cancelled."), err)
        self.assertEqual(self.run_cmd("list")[1].strip(), "No reminders.")

    def test_schedule_lists_everything(self):
        Path(self.env["FAKE_OC_DB"]).write_text(json.dumps([
            {"id": "a", "name": "Morning brief", "schedule": {"kind": "cron", "expr": "0 8 * * 1-6", "tz": "Europe/Malta"},
             "state": {"nextRunAtMs": 1909216800000}, "enabled": True}]))
        code, out, err = self.run_cmd("schedule")
        self.assertEqual(code, 0, err)
        self.assertIn("Morning brief", out)
        self.assertIn("Malta", out)

    def test_schedule_without_tz_shows_gateway_zone_not_utc(self):
        # OpenClaw runs a cron with no tz in the gateway's TZ (Europe/Malta), so "(UTC)" was a wrong label.
        Path(self.env["FAKE_OC_DB"]).write_text(json.dumps([
            {"id": "d", "name": "Memory Dreaming Promotion", "schedule": {"kind": "cron", "expr": "0 3 * * *"},
             "state": {"nextRunAtMs": 1797818400000}, "enabled": True}]))
        old_tz = os.environ.get("TZ")
        os.environ["TZ"] = "Europe/Malta"
        try:
            code, out, err = self.run_cmd("schedule")
        finally:
            if old_tz is None: os.environ.pop("TZ", None)
            else: os.environ["TZ"] = old_tz
        self.assertEqual(code, 0, err)
        self.assertIn("cron 0 3 * * * (Europe/Malta)", out)
        self.assertNotIn("(UTC)", out)
        self.assertIn("03:00 Malta", out)

    def test_list_failure_is_reported_not_hidden(self):
        os.environ["PATH"] = "/nonexistent"
        code, out, err = self.run_cmd("list")
        self.assertNotEqual(code, 0)
        self.assertNotIn("No reminders", out)
        self.assertIn("couldn't read the schedule", err)

    def test_past_time_rejected_in_malta_time(self):
        import datetime as dt, zoneinfo
        past = (dt.datetime.now(zoneinfo.ZoneInfo("Europe/Malta")) - dt.timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M")
        code, _, err = self.run_cmd("add", "--at", past, "--text", "x")
        self.assertNotEqual(code, 0)
        self.assertIn("in the past", err)

    def test_json_parser_tolerates_noise(self):
        self.assertEqual(rc._oc_json('log line\n{"jobs": [1]}\n' + WARN), {"jobs": [1]})


if __name__ == "__main__":
    unittest.main()

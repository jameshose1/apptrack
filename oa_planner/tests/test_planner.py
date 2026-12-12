"""Tests for oa_planner. Standard library only, no network.

Run from the repo root:  python3 -m unittest discover -s oa_planner/tests -t .
"""
import copy
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from oa_planner import ValidationError, plan, to_ics, to_text, validate
from oa_planner.__main__ import main

HERE = Path(__file__).parent
SAMPLE = HERE.parent / "samples" / "sample_request.json"
# Fields the implementation adds on top of the spec's worked example.
EXTRA_DAY = ("protected_for_title", "protected_until")
EXTRA_ITEM = ("title", "type", "deadline")


def sample():
    return json.loads(SAMPLE.read_text())


def base(**kw):
    req = {
        "timezone": "America/New_York",
        "now": "2026-12-07T12:00:00-05:00",
        "sleep": {"bedtime": "00:00", "wake": "08:00"},
        "max_study_hours_per_day": 4,
        "assessments": [],
    }
    req.update(kw)
    return req


def blocks(p, aid=None):
    return [b for d in p["days"] for b in d["blocks"] if aid is None or b["assessment_id"] == aid]


def status(p, aid):
    return next(a for a in p["assessments"] if a["id"] == aid)


class WorkedExample(unittest.TestCase):
    def test_matches_spec_golden(self):
        got = plan(sample())
        for d in got["days"]:
            for k in EXTRA_DAY:
                d.pop(k)
        for a in got["assessments"]:
            for k in EXTRA_ITEM:
                a.pop(k)
        want = json.loads((HERE / "worked_example.expected.json").read_text())
        self.assertEqual(got, want)

    def test_deterministic_and_input_untouched(self):
        req = sample()
        before = copy.deepcopy(req)
        a = json.dumps(plan(req))
        self.assertEqual(req, before)
        self.assertEqual(a, json.dumps(plan(req)))
        self.assertEqual(to_ics(plan(req)), to_ics(plan(sample())))

    def test_no_network(self):
        real = socket.socket

        def boom(*a, **k):
            raise AssertionError("planner opened a socket")
        socket.socket = boom
        try:
            p = plan(sample())
            to_ics(p)
            to_text(p)
        finally:
            socket.socket = real

    def test_text_and_ics(self):
        p = plan(sample())
        txt = to_text(p)
        self.assertIn("Mon Dec 7   (4h of 4h)", txt)
        self.assertIn("protected for CMSC351 Final until 16:00", txt)
        ics = to_ics(p)
        self.assertTrue(ics.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertIn("UID:a1-1@planner\r\n", ics)
        self.assertIn("DTSTAMP:20261207T170000Z\r\nDTSTART:20261207T170000Z\r\nDTEND:20261207T190000Z", ics)
        self.assertEqual(ics.count("BEGIN:VEVENT"), len(blocks(p)))
        self.assertNotIn("CMSC351 Final\r\n", ics.split("SUMMARY:")[0])  # exams not exported


class Rules(unittest.TestCase):
    def test_rule1_sleep_and_wake_buffer(self):
        p = plan(base(now="2026-12-07T23:30:00-05:00", assessments=[
            {"id": "a", "title": "P", "type": "project", "deadline": "2026-12-09T12:00", "estimated_hours": 2}]))
        bs = blocks(p, "a")
        self.assertEqual(bs[0]["start"], "2026-12-08T08:30:00-05:00")

    def test_rule1_bedtime_before_midnight(self):
        p = plan(base(sleep={"bedtime": "22:00", "wake": "07:00"}, max_study_hours_per_day=16, assessments=[
            {"id": "a", "title": "P", "type": "project", "deadline": "2026-12-08T12:00", "estimated_hours": 12}]))
        for b in blocks(p, "a"):
            self.assertLessEqual(b["end"][11:16], "21:45")
            self.assertGreaterEqual(b["start"][11:16], "07:15")

    def test_rule2_busy_padding(self):
        p = plan(base(busy=[{"label": "Work", "start": "2026-12-07T12:00", "end": "2026-12-07T15:00"}],
                      assessments=[{"id": "a", "title": "OA", "type": "oa",
                                    "deadline": "2026-12-08T12:00", "estimated_hours": 1}]))
        self.assertEqual(blocks(p, "a")[0]["start"], "2026-12-07T15:30:00-05:00")

    def test_rule3_protection_blocks_other_work(self):
        p = plan(base(exams=[{"id": "e", "course": "X", "title": "X Final", "start": "2026-12-08T09:00", "minutes": 60}],
                      assessments=[{"id": "a", "title": "OA", "type": "oa",
                                    "deadline": "2026-12-08T20:00", "estimated_hours": 1}]))
        # Mon 12-07 is protected (day before), Tue until 09:00; exam+pad ends 10:15
        self.assertEqual(blocks(p, "a")[0]["start"], "2026-12-08T10:30:00-05:00")

    def test_rule4_daily_cap(self):
        p = plan(base(max_study_hours_per_day=2, assessments=[
            {"id": "a", "title": "P", "type": "project", "deadline": "2026-12-10T12:00", "estimated_hours": 5}]))
        for d in p["days"]:
            self.assertLessEqual(d["planned_minutes"], 120)
        self.assertEqual(status(p, "a")["status"], "scheduled")

    def test_rule5_deadline_buffer(self):
        p = plan(base(assessments=[{"id": "a", "title": "OA", "type": "oa",
                                    "deadline": "2026-12-07T15:00", "estimated_hours": 2}]))
        self.assertEqual(blocks(p, "a")[0]["end"], "2026-12-07T14:00:00-05:00")
        p = plan(base(assessments=[{"id": "a", "title": "OA", "type": "oa",
                                    "deadline": "2026-12-07T14:30", "estimated_hours": 2}]))
        self.assertEqual(status(p, "a")["status"], "impossible")

    def test_rule6_oa_one_sitting_and_per_day(self):
        p = plan(base(max_study_hours_per_day=8, assessments=[
            {"id": "a", "title": "A OA", "type": "oa", "deadline": "2026-12-09T12:00", "estimated_hours": 3},
            {"id": "b", "title": "B OA", "type": "oa", "deadline": "2026-12-09T12:00", "estimated_hours": 1}]))
        self.assertEqual(len(blocks(p, "a")), 1)
        self.assertEqual(blocks(p, "a")[0]["start"][:10], "2026-12-07")
        self.assertEqual(blocks(p, "b")[0]["start"][:10], "2026-12-08")

    def test_rule7_chunk_sizes(self):
        p = plan(base(max_study_hours_per_day=8, assessments=[
            {"id": "a", "title": "P", "type": "project", "deadline": "2026-12-12T12:00", "estimated_hours": 6}]))
        for b in blocks(p, "a"):
            from datetime import datetime
            m = (datetime.fromisoformat(b["end"]) - datetime.fromisoformat(b["start"])).seconds // 60
            self.assertTrue(30 <= m <= 120 and m % 30 == 0, m)

    def test_rule8_order_ties(self):
        p = plan(base(assessments=[
            {"id": "z", "title": "Proj", "type": "project", "deadline": "2026-12-08T20:00", "estimated_hours": 1},
            {"id": "y", "title": "OA", "type": "oa", "deadline": "2026-12-08T20:00", "estimated_hours": 1}]))
        self.assertLess(blocks(p, "y")[0]["start"], blocks(p, "z")[0]["start"])

    def test_rule10_partial_and_flag(self):
        p = plan(base(max_study_hours_per_day=2, assessments=[
            {"id": "a", "title": "P", "type": "project", "deadline": "2026-12-08T20:00", "estimated_hours": 6}]))
        s = status(p, "a")
        self.assertEqual(s["status"], "partial")
        self.assertEqual(s["scheduled_minutes"] + s["shortfall_minutes"], 360)
        self.assertTrue(any(f["code"] == "PARTIAL" and f["assessment_id"] == "a" for f in p["flags"]))

    def test_rule11_overload(self):
        p = plan(base(max_study_hours_per_day=1, assessments=[
            {"id": "a", "title": "P", "type": "project", "deadline": "2026-12-08T20:00", "estimated_hours": 5}]))
        self.assertTrue(any(f["code"] == "OVERLOAD" for f in p["flags"]))

    def test_dst_change(self):
        # US clocks fall back on 2026-11-01; a 2h block must still be 2 real hours.
        p = plan(base(now="2026-10-31T22:00:00-04:00", assessments=[
            {"id": "a", "title": "OA", "type": "oa", "deadline": "2026-11-02T12:00", "estimated_hours": 2}]))
        b = blocks(p, "a")[0]
        self.assertEqual((b["start"], b["end"]), ("2026-11-01T08:30:00-05:00", "2026-11-01T10:30:00-05:00"))


class Validation(unittest.TestCase):
    def assertInvalid(self, req, needle):
        errs = validate(req)
        self.assertTrue(any(needle in e for e in errs), errs)
        with self.assertRaises(ValidationError):
            plan(req)

    def test_errors(self):
        ok = {"id": "a", "title": "OA", "type": "oa", "deadline": "2026-12-08T12:00", "estimated_hours": 1}
        self.assertInvalid(base(timezone="Mars/Base", assessments=[ok]), "timezone")
        self.assertInvalid(base(assessments=[dict(ok, deadline="2026-12-01T12:00")]), "12h in the past")
        self.assertInvalid(base(assessments=[dict(ok, deadline="2028-01-01T12:00")]), "365 days")
        self.assertInvalid(base(assessments=[ok, ok]), "duplicate id")
        self.assertInvalid(base(assessments=[dict(ok, estimated_hours=0)]), "estimated_hours")
        self.assertInvalid(base(assessments=[dict(ok, type="exam", course="NOPE")]), "type exam")
        self.assertInvalid(base(busy=[{"start": "2026-12-08T12:00", "end": "2026-12-08T11:00"}],
                                assessments=[ok]), "end comes before start")
        self.assertInvalid(base(assessments=[]), "1 to 50")


class Cli(unittest.TestCase):
    def run_cli(self, args, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        old = sys.stdin
        if stdin is not None:
            sys.stdin = io.StringIO(stdin)
        try:
            with redirect_stdout(out), redirect_stderr(err):
                code = main(args)
        finally:
            sys.stdin = old
        return code, out.getvalue(), err.getvalue()

    def test_file_out_dir_and_ics(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = self.run_cli(["run", "--in", str(SAMPLE), "--out", d, "--ics", os.path.join(d, "x.ics")])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["version"], "1")
            self.assertEqual(sorted(os.listdir(d)), ["plan.ics", "plan.json", "plan.txt", "x.ics"])

    def test_stdin_and_starwish_params(self):
        code, out, _ = self.run_cli([], stdin=json.dumps({"params": sample()}))
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)["assessments"]), 4)

    def test_invalid_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err = self.run_cli(["--out", d], stdin=json.dumps(base()))
            self.assertEqual(code, 2)
            self.assertIn("errors.json", os.listdir(d))

    def test_module_entrypoint(self):
        root = HERE.parent.parent
        r = subprocess.run([sys.executable, "-m", "oa_planner", "--in", str(SAMPLE), "--text"],
                           cwd=root, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Jane Street OA", r.stdout)


if __name__ == "__main__":
    unittest.main()

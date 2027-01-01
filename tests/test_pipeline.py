import csv
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from generate import generate
from src.pipeline import (DATA, ROOT, CONTROL, PERIODS, SCENARIOS, load, run,
                          answer, read_csv, route, snapshot, query, bridge)
from src.review import stage, decide, approved


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "data"
        shutil.copytree(DATA, self.folder)
        self.db = self.root / "history.sqlite"

    def test_fixture_reproduces(self):
        terms = generate(self.folder)
        frozen = read_csv(DATA / "enrollments.csv")[1:]
        self.assertEqual([[str(v) for v in r] for r in terms], frozen)
        self.assertEqual(load(), load(self.folder))

    def test_numeric_account_ids(self):
        lines, tickets = load()
        history = read_csv(DATA / "approved_history.csv")[1:]
        accounts = {r[1] for rows in (lines, tickets, history) for r in rows}
        self.assertEqual(accounts, {str(n) for n in range(10001, 10306)})

    def test_reference_independent(self):
        with closing(snapshot(*load())) as db:
            controls = query(db, "check", "2025-02", "2025-03")
        for row in controls:
            totals = CONTROL[row["month"]]
            for k in ("members","billed","tickets"):
                self.assertEqual(row[k], totals[k])

    def test_read_only(self):
        with closing(snapshot(*load())) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM lines")
            with self.assertRaises(ValueError):
                query(db,"other","2025-02","2025-03")

    def test_bridge(self):
        s = bridge({"a":30,"b":10,"c":20}, {"a":20,"b":40,"d":60})
        self.assertEqual(s["parts"],dict(joined=60,departed=-20,upgrades=30,downgrades=-10))
        self.assertEqual(s["closing"]-s["opening"], sum(s["parts"].values()))

    def test_monthly_reference(self):
        march = run("2025-03")
        self.assertEqual(march["status"], "pending")
        self.assertEqual(march["summary"]["churn"], 7.8125)
        self.assertEqual(march["summary"]["closing"], 1138000)

    def test_control_requires_one_row_per_month(self):
        for indices in ([], [0], [0, 0], [0, 1, 1]):
            def partial_control(db, name, *periods):
                rows = query(db, name, *periods)
                return [rows[i] for i in indices] if name == "check" else rows

            with self.subTest(indices=indices), patch("src.pipeline.query", partial_control):
                report = run("2025-03")
                self.assertEqual(report["status"], "blocked")
                self.assertEqual(report["checks"][-1]["name"], "Source totals")
                self.assertIsNone(report["summary"])

    def test_join_multiplication(self):
        broken = run("2025-03","fanout")
        a = broken["audit"]
        self.assertEqual(a["proposed"] - a["control"],316800)
        self.assertEqual(a["example"]["expected"],(2400,3))
        self.assertEqual(a["example"]["actual"],(7200,6))

    def test_credit_error_hits_both_months(self):
        broken = run("2025-03","regression")
        self.assertEqual([r["name"] for r in broken["checks"] if not r["ok"]],
                         ["Prior month replay","Current month tie-out"])

    def test_reject_source_errors_before_query(self):
        for scenario in ("stale","duplicate"):
            report = run("2025-02",scenario)
            self.assertNotIn("sql",report)
            self.assertIsNone(report["summary"])

    def test_prior_balance_swap_keeps_totals_but_fails(self):
        path = self.folder / "lines.csv"
        rows = read_csv(path)
        plan = [row for row in rows if row[0]=="2025-02" and row[2]=="plan"]
        a, b = plan[0],next(r for r in plan if r[3]!=plan[0][3])
        a[3], b[3] = b[3], a[3]
        with path.open("w",newline="") as f:
            csv.writer(f).writerows(rows)
        report = run("2025-03",folder=self.folder)
        self.assertEqual(report["status"],"blocked")
        self.assertEqual(report["checks"][-1]["name"],"Frozen input")

    def test_incomplete_charges_block_before_period_filter(self):
        path = self.folder / "lines.csv"
        rows = read_csv(path)
        for index in range(4):
            bad = rows[1].copy()
            bad[index] = " "
            with self.subTest(field=rows[0][index]):
                with path.open("w", newline="") as f:
                    csv.writer(f).writerows([*rows, bad])
                report = run("2025-03", folder=self.folder)
                self.assertEqual(report["checks"][-1]["name"], "Source contract")
                self.assertEqual(report["status"], "blocked")
                self.assertNotIn("sql", report)

    def test_bad_ticket_rows_block_before_sql(self):
        path = self.folder / "tickets.csv"
        rows = read_csv(path)
        for broken in ([], rows[1][:2], rows[1] + ["extra"], rows[1][:2] + ["  "]):
            with self.subTest(row=broken):
                with path.open("w", newline="") as f:
                    csv.writer(f).writerows([rows[0], broken, *rows[2:]])
                report = run("2025-02", folder=self.folder)
                self.assertEqual(report["status"], "blocked")
                self.assertEqual(report["checks"][-1]["name"], "Source contract")
                self.assertNotIn("sql", report)
                self.assertIsNone(report["summary"])

    def test_malformed_header(self):
        path = self.folder / "lines.csv"
        path.write_text(path.read_text().replace("cents","dollars"))
        self.assertEqual(run("2025-03",folder=self.folder)["status"],"blocked")

    def test_unsupported_requests(self):
        for q in ("revenue and churn","DROP TABLE lines","revenue in 2030","", "why did sales fall"):
            self.assertEqual(route(q),"review")
        self.assertEqual(route("   Churn  RATE!?"),"churn")

    def test_all_fixture_questions(self):
        expected = json.loads((DATA/"expected.json").read_text())
        for month in PERIODS:
            for mode in SCENARIOS:
                r = run(month, mode)
                for q, metric in read_csv(DATA/"cases.csv")[1:]:
                    label = metric if mode == "clean" else "review"
                    self.assertEqual(answer(r,q),dict(route=label,values=expected[month].get(label)))

    def test_approval_survives_failed_or_rejected_runs(self):
        rid = stage(self.db,run("2025-03"))
        self.assertIsNone(approved(self.db,"2025-03"))
        decide(self.db,rid,"approved","Reviewer A")
        before = approved(self.db,"2025-03")
        self.assertEqual(before["id"],rid)
        bad = stage(self.db,run("2025-03","fanout"))
        with self.assertRaises(ValueError):
            decide(self.db,bad,"approved","Reviewer B")
        new = stage(self.db,run("2025-03"))
        decide(self.db,new,"rejected","Reviewer B")
        self.assertEqual(approved(self.db,"2025-03"),before)
        self.assertIsNone(approved(self.db,"2025-02"))

    def test_missing_or_malformed_checks_block_approval(self):
        report = run("2025-03")
        for checks in (None, [], [{}], [None], [{"ok": "false"}], [{"ok": 1}]):
            with self.subTest(checks=checks):
                rid = stage(self.db, dict(report, checks=checks))
                with self.assertRaisesRegex(ValueError, "pending"):
                    decide(self.db, rid, "approved", "Reviewer")
        self.assertIsNone(approved(self.db, "2025-03"))

    def test_late_approval_does_not_replace_a_newer_run(self):
        report = run("2025-03")
        first, second = stage(self.db, report), stage(self.db, report)
        decide(self.db, second, "approved", "Reviewer B")
        decide(self.db, first, "approved", "Reviewer A")
        self.assertEqual(approved(self.db, "2025-03")["id"], second)

    def test_decide_only_once(self):
        rid = stage(self.db,run("2025-02"))
        for name in ("  ", None, 42):
            with self.assertRaisesRegex(ValueError, "reviewer name"):
                decide(self.db, rid, "approved", name)
        decide(self.db,rid,"rejected","reviewer")
        with self.assertRaises(ValueError):
            decide(self.db,rid,"approved","reviewer")

    def test_saved_evidence(self):
        audit = json.loads((ROOT/"reports/audit.json").read_text(encoding="utf-8"))
        self.assertEqual(audit["runs"]["2025-03"]["clean"],run("2025-03"))
        self.assertEqual(audit["scores"]["block"]["correct"],280)

    def test_current_swap_and_approved_history(self):
        rid = stage(self.db, run("2025-03"))
        decide(self.db, rid, "approved", "Reviewer")
        before = approved(self.db, "2025-03")
        result = run("2025-03", "swap")
        self.assertEqual(result["checked_total"], 1138000)
        self.assertNotIn("sql", result)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual([e["charged"] - e["expected"] for e in result["exceptions"]], [-2000, 2000])
        self.assertIsNone(answer(result, "Why did revenue change?")["values"])
        with self.assertRaises(ValueError):
            decide(self.db, stage(self.db, result), "approved", "Reviewer")
        self.assertEqual(approved(self.db, "2025-03"), before)

    def test_terms_require_exact_coverage(self):
        path = self.folder / "enrollments.csv"
        rows = read_csv(path)
        for changed in (rows + [rows[-1]], rows[:-1],
                        rows + [["10999","2025-03","2025-04","2800"]],
                        rows + [["10999","2025-13","2026-01","2800"]],
                        rows + [["10999","2025-03","2025-03","2800"]]):
            with path.open("w", newline="") as f:
                csv.writer(f).writerows(changed)
            r = run("2025-03", folder=self.folder)
            self.assertEqual(r["status"], "blocked")
            self.assertEqual(r["checks"][-1]["name"], "Enrollment terms")
        path.unlink()
        self.assertEqual(run("2025-03", folder=self.folder)["status"], "blocked")

    def test_exclusive_end(self):
        path = self.folder / "enrollments.csv"
        with path.open("a", newline="") as f:
            csv.writer(f).writerow(["10999", "2024-12", "2025-02", "2800"])
        self.assertEqual(run("2025-03", folder=self.folder)["status"], "pending")
        self.assertEqual(run("2025-02", folder=self.folder)["status"], "blocked")

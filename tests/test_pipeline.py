"""End-to-end tests on made-up data: the same pipeline as the report, with nothing private in it.

Run: python -m unittest discover -s tests -v   (standard library only)
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import build_db  # noqa: E402
import config  # noqa: E402
import make_sample_data as sample  # noqa: E402


def call(*args: str, cwd: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def run(*args: str, cwd: Path = ROOT) -> str:
    done = call(*args, cwd=cwd)
    if done.returncode:
        raise AssertionError(f"{args} failed:\n{done.stdout}\n{done.stderr}")
    return done.stdout


def keys_of(x):
    """Every key at any depth of a JSON value."""
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from keys_of(v)
    elif isinstance(x, list):
        for v in x:
            yield from keys_of(v)


# Keys that once held a single purchase, a grand total or a group of a few purchases. They must not come back.
TOO_PERSONAL = {"top5", "total_amount", "subscriptions_big_charges", "spend_total_by_month", "top10pct_min_amount",
                "big_buys_by_category", "biggest_category_changes", "gaming_next_month", "item", "itemName", "item_name", "notes"}


class SampleData(unittest.TestCase):
    """The generator: repeatable, shaped like a real backup, and interesting enough to analyse."""

    @classmethod
    def setUpClass(cls):
        cls.data = sample.make()
        cls.rows = cls.data["expenses"]

    def test_same_seed_gives_the_same_bytes(self):
        self.assertEqual(json.dumps(self.data), json.dumps(sample.make()))

    def test_another_seed_gives_other_data(self):
        self.assertNotEqual(json.dumps(self.data), json.dumps(sample.make(seed=7)))

    def test_shape_of_a_backup(self):
        for key in ("version", "exportDate", "expenses", "categories", "budgets", "budgetUpdatedAt", "deletedIds"):
            self.assertIn(key, self.data)
        for row in self.rows:
            self.assertTrue({"id", "itemName", "amount", "category", "day", "createdAt"} <= row.keys())
            self.assertGreater(row["amount"], 0)
        self.assertEqual(len({r["id"] for r in self.rows}), len(self.rows))

    def test_covers_the_evidence_window_and_both_part_months(self):
        months = {r["day"][:7] for r in self.rows}
        self.assertTrue({"2025-08", config.WINDOW_START, config.WINDOW_END, "2026-11"} <= months)
        self.assertEqual(sum(config.WINDOW_START <= m <= config.WINDOW_END for m in months), 14)

    def test_logging_gets_better_in_may_2026(self):
        def same_day(rows):
            return mean(r["createdAt"][:10] == r["day"] for r in rows)
        self.assertLess(same_day([r for r in self.rows if r["day"] < "2026-05"]), 0.5)
        self.assertGreater(same_day([r for r in self.rows if r["day"] >= "2026-05"]), 0.5)

    def test_has_a_deleted_entry_a_refund_and_income(self):
        kinds = {(r.get("ext") or {}).get("kind") for r in self.rows}
        self.assertTrue({"refund", "income"} <= kinds)
        self.assertTrue(set(self.data["deletedIds"]) & {r["id"] for r in self.rows})

    def test_no_budget_is_copied_from_the_real_one(self):
        with open(ROOT / "data/budgets.csv", encoding="utf-8", newline="") as fh:
            real = {r["key"]: float(r["value"]) for r in csv.DictReader(fh)}
        self.assertEqual([c for c, v in sample.BUDGETS.items() if real.get(c) == v], [])


class Rules(unittest.TestCase):
    """The small decisions every number depends on."""

    def test_a_calendar_day_is_never_shifted_by_a_time_zone(self):
        self.assertEqual(build_db.day_of({"day": "2026-03-01", "date": "2026-02-28T16:30:00Z"}), "2026-03-01")
        self.assertEqual(build_db.day_of({"date": "2026-02-28T16:30:00Z"}), "2026-03-01")   # 00:30 on 1 Mar in Singapore
        self.assertEqual(build_db.day_of({"date": "2026-02-28"}), "2026-02-28")

    def test_investing_is_saving_and_never_spending(self):
        self.assertEqual(build_db.flow_of("expense", "Investment"), "saving")
        self.assertEqual(build_db.flow_of("expense", "Food & Dining"), "spend")
        self.assertEqual(build_db.flow_of("refund", "Shopping"), "refund")
        self.assertEqual(build_db.flow_of("income", ""), "income")

    def test_an_unknown_kind_counts_as_an_expense(self):
        self.assertEqual(build_db.kind_of({"ext": {"kind": "gift"}}), "expense")
        self.assertEqual(build_db.kind_of({}), "expense")

    def test_ride_hailing_is_transport_only(self):
        self.assertEqual(build_db.label_of("Grab to town", "Transportation", {}), ("Ride-hailing", 1, 0, 0))
        self.assertEqual(build_db.label_of("GrabFood order", "Food & Dining", {}), ("Food & Dining item", 0, 0, 1))

    def test_labels_never_show_the_item_text(self):
        self.assertEqual(build_db.label_of("Something personal", "Shopping", {})[0], "Shopping item")
        self.assertEqual(build_db.label_of("Trim", "Grooming", {"trim": "Haircut"})[0], "Haircut")

    def test_a_part_month_is_not_a_full_month(self):
        by = {r["day"]: r for r in build_db.date_dim("2026-10-01", "2026-11-25", "2026-11-25")}
        self.assertEqual((by["2026-10-31"]["month_complete"], by["2026-10-31"]["full_month"]), (1, 1))
        self.assertEqual((by["2026-11-25"]["month_complete"], by["2026-11-25"]["full_month"]), (0, 0))

    def test_the_last_day_of_the_export_does_not_count(self):
        self.assertEqual(build_db.last_full_day_of("2026-11-26T09:00:00+08:00", []), "2026-11-25")


class Pipeline(unittest.TestCase):
    """Generate, build, query and forecast, then check the answers a second way."""

    @classmethod
    def setUpClass(cls):
        run("scripts/make_sample_data.py")
        cls.backup = json.loads(sample.OUT.read_text(encoding="utf-8"))
        run("scripts/build_db.py", str(sample.OUT))
        cls.sql_out = run("scripts/run_sql.py")
        cls.fc_out = run("scripts/forecast.py")
        cls.con = sqlite3.connect(config.DB_PATH)
        cls.con.executescript((ROOT / "sql/00_scope.sql").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def live(self):
        gone = set(self.backup["deletedIds"])
        return [r for r in self.backup["expenses"] if r["id"] not in gone]

    def test_sql_total_equals_a_python_total(self):
        total = 0.0
        for r in self.live():
            kind = (r.get("ext") or {}).get("kind") or "expense"
            if config.WINDOW_START <= r["day"][:7] <= config.WINDOW_END and r["category"] != "Investment":
                total += {"expense": r["amount"], "refund": -r["amount"]}.get(kind, 0)
        self.assertAlmostEqual(self.con.execute("SELECT SUM(net_spend) FROM v_full").fetchone()[0], total, places=2)

    def test_no_entry_is_lost_or_counted_twice(self):
        self.assertEqual(self.con.execute("SELECT COUNT(*), COUNT(DISTINCT id) FROM fact_entries").fetchone(), (len(self.live()),) * 2)

    def test_the_window_is_fourteen_full_months(self):
        self.assertEqual(self.con.execute("SELECT COUNT(DISTINCT month) FROM v_full").fetchone()[0], 14)
        self.assertEqual(self.con.execute("SELECT COUNT(DISTINCT month) FROM dim_date WHERE full_month = 1").fetchone()[0], 14)

    def test_every_query_prints_a_table(self):
        for f in sorted((ROOT / "sql").glob("*.sql")):
            if f.stem != "00_scope":
                block = self.sql_out.split(f"## {f.stem}:")[1].split("\n## ")[0].strip().splitlines()
                self.assertGreaterEqual(len(block), 3, f"{f.stem} returned no rows")

    def test_deciles_hold_a_tenth_of_the_purchases_each(self):
        n = [c for _, c in self.con.execute("SELECT spend_decile, COUNT(*) FROM fact_entries WHERE spend_decile IS NOT NULL GROUP BY 1")]
        self.assertEqual(len(n), 10)
        self.assertLessEqual(max(n) - min(n), 1)

    def test_the_backtest_only_looks_backwards(self):
        months = [(m, round(s, 2)) for m, s in self.con.execute("SELECT month, SUM(net_spend) FROM v_full GROUP BY month ORDER BY month")]
        pos, val = {m: i for i, (m, _) in enumerate(months)}, [v for _, v in months]
        checked = 0
        with open(config.MODEL_DIR / "backtest.csv", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                i = pos[r["month"]]
                want = {"last month": val[i - 1], "3-month average": mean(val[i - 3:i]), "6-month average": mean(val[i - 6:i]),
                        "long-run average": mean(val[:i])}.get(r["method"])
                if want is not None:
                    checked += 1
                    self.assertAlmostEqual(float(r["predicted"]), want, delta=0.02, msg=f"{r['method']} {r['month']}")
        self.assertEqual(checked, 4 * 8)

    def test_the_forecast_names_its_error(self):
        self.assertIn("typical error about", self.fc_out)


class WholePipeline(unittest.TestCase):
    """Every script on invented data, in a copy, so the published answers are not touched."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        for name in ("scripts", "sql", "docs", "pbi"):
            shutil.copytree(ROOT / name, cls.root / name, ignore=shutil.ignore_patterns("__pycache__", "*.pdf", "*.jpg", ".pbi"))
        (cls.root / "data").mkdir()
        shutil.copy(ROOT / "data/budgets.csv", cls.root / "data/budgets.csv")
        run("scripts/make_sample_data.py", cwd=cls.root)
        run("scripts/build_db.py", "sample/spendtrack-sample.json", cwd=cls.root)
        run("scripts/forecast.py", cwd=cls.root)
        run("scripts/reference_answers.py", cwd=cls.root)
        cls.answers = json.loads((cls.root / "docs/reference_answers.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_answers_hold_no_single_purchase(self):
        self.assertEqual(set(keys_of(self.answers)) & TOO_PERSONAL, set())
        with open(self.root / "data/model/fact_entries.csv", encoding="utf-8", newline="") as fh:
            biggest = max(float(r["amount"]) for r in csv.DictReader(fh) if r["flow"] == "spend")
        self.assertNotIn(f"{biggest:.2f}", (self.root / "docs/reference_answers.json").read_text(encoding="utf-8"))

    def test_the_answers_name_the_data_they_came_from(self):
        self.assertRegex(self.answers["_meta"]["data_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(self.answers["_meta"]["entries"], len(sample.make()["expenses"]) - 1)

    def test_the_reconciliation_runs_and_reports(self):
        done = call("scripts/test_reconcile.py", cwd=self.root)
        self.assertNotIn("Traceback", done.stderr)
        self.assertRegex(done.stdout, r"\d+ checks passed, \d+ failed")

    def test_the_report_refuses_data_its_titles_do_not_fit(self):
        before = sorted(p.read_bytes() for p in (self.root / "pbi").rglob("*") if p.is_file())
        done = call("scripts/build_pbip.py", cwd=self.root)
        self.assertEqual(done.returncode, 1)
        self.assertNotIn("Traceback", done.stderr)
        self.assertRegex(done.stderr, r"no longer|reword")
        self.assertEqual(before, sorted(p.read_bytes() for p in (self.root / "pbi").rglob("*") if p.is_file()))

    def test_the_monthly_check_runs(self):
        self.assertIn("24-hour pause", run("scripts/monthly_check.py", cwd=self.root))


class Public(unittest.TestCase):
    """Nothing in this repository is a data file, and nothing published carries an item field."""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        cls.tracked = done.stdout.splitlines()
        if done.returncode or not cls.tracked:
            raise unittest.SkipTest("not a git checkout")

    def test_no_data_file_is_tracked(self):
        bad = [p for p in self.tracked if p.lower().endswith((".db", ".sqlite", ".pbix", ".abf", ".xlsx"))
               or (p.endswith(".csv") and p != "data/budgets.csv") or (p.startswith("sample/") and p.endswith(".json"))]
        self.assertEqual(bad, [])

    def test_budgets_hold_no_investing_amount(self):
        self.assertNotIn("Investment", (ROOT / "data/budgets.csv").read_text(encoding="utf-8"))

    def test_the_published_answers_hold_no_single_purchase(self):
        published = json.loads((ROOT / "docs/reference_answers.json").read_text(encoding="utf-8"))
        self.assertEqual(set(keys_of(published)) & TOO_PERSONAL, set())

    def test_the_model_names_no_folder_of_mine(self):
        text = next((ROOT / "pbi").rglob("expressions.tmdl")).read_text(encoding="utf-8")
        self.assertIn('expression DataFolder = "C:\\path\\to\\this-repo\\data\\model"', text)

    def test_no_local_path_is_tracked(self):
        bad = []
        for p in self.tracked:
            if Path(p).suffix.lower() in (".md", ".py", ".sql", ".json", ".tmdl", ".csv", ".yml", ".cjs", ".pbir", ".pbip"):
                if re.search(r"[A-Z]:[\\/]+(Users|dev)[\\/]", (ROOT / p).read_text(encoding="utf-8-sig")):
                    bad.append(p)
        self.assertEqual(bad, [])

    def test_report_definitions_are_valid_json(self):
        files = list((ROOT / "pbi").rglob("*.json"))
        self.assertGreater(len(files), 50)
        for f in files:
            json.loads(f.read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()

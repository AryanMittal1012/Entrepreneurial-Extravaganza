"""Golden reconciliation tests use the delivered XLSX, including its original retries."""

import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

import history

SOURCE = Path(__file__).with_name("Sponsor Dataset.xlsx")


class HistoricalBenchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = sqlite3.connect(":memory:")
        cls.info = history.import_book(cls.conn, SOURCE)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_import_manifest_and_original(self):
        self.assertEqual(self.info["diagnostics"], [])
        for sheet, expected in {
            "Sponsor interactions": (953, 950),
            "Opportunity history": (230, 228),
            "Brand qualification": (434, 433),
            "Field guide": (87, 87),
        }.items():
            entry = self.info["sheets"][sheet]
            self.assertEqual((entry["raw_rows"], entry["unique_rows"]), expected)
        original = history.original_workbook(self.conn)
        self.assertEqual(original, SOURCE.read_bytes())
        self.assertEqual(hashlib.sha256(original).hexdigest(), self.info["sha256"])
        self.assertEqual(
            history.import_book(self.conn, SOURCE), history.manifest(self.conn)
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM history_rows WHERE sheet='Brands'")

    def test_golden_snapshots(self):
        for day, expected in {
            "2025-03-14": (53, 40, 20, 14, 1325000, 3, 180000),
            "2025-03-15": (55, 55, 28, 14, 1325000, 3, 180000),
            "2025-04-11": (60, 55, 28, 20, 2000000, 4, 240000),
            "2025-04-20": (60, 55, 28, 20, 2000000, 4, 240000),
        }.items():
            with self.subTest(day=day):
                result = history.snapshot(self.conn, day)
                fields = (
                    "qualified",
                    "qualified_goal",
                    "confirmed_goal",
                    "cash_count",
                    "cash_inr",
                    "in_kind_count",
                    "in_kind_inr",
                )
                self.assertEqual(tuple(result[k] for k in fields), expected)
                self.assertIsNone(result["collected_cash_inr"])
                self.assertEqual(result["diagnostics"], [])

    def test_final_stages_and_cohorts(self):
        result = history.snapshot(self.conn, "2025-04-20")
        self.assertEqual(
            result["stages"],
            dict(
                partner_confirmed=24,
                negotiating=8,
                lost=7,
                prospecting=6,
                contacted=6,
                proposal_sent=6,
                withdrawn=1,
            ),
        )
        self.assertEqual(
            result["interactions"],
            dict(
                outreach_sent=322,
                delivered=322,
                replied=131,
                meeting_booked=60,
                meeting_held=60,
                introduction_received=30,
                web_inbound=18,
                opt_out=7,
            ),
        )
        self.assertEqual(result["distinct_attempts"], 370)
        self.assertEqual(result["funnel"]["events"], 950)
        self.assertEqual(result["funnel"]["replied_outbound_attempts"], 83)
        self.assertEqual(len(result["campaigns"]), 6)
        self.assertEqual(sum(r["events"] for r in result["campaigns"]), 950)

    def test_beardo_and_cutoff(self):
        rows = history.evidence(self.conn, "Opportunity history", "Beardo")["rows"]
        signed = next(r for r in rows if r["stage"] == "partner_confirmed")
        lost = next(r for r in rows if r["stage"] == "lost")
        self.assertEqual(signed["opportunity_id"], "O001")
        self.assertEqual(lost["opportunity_id"], "O002")
        for day, included in [
            ("2025-03-07", False),
            ("2025-03-08", True),
            ("2025-04-20", True),
        ]:
            eligible = history.snapshot(self.conn, day)["evidence"][
                "Opportunity history"
            ]
            self.assertEqual(signed["history_id"] in eligible, included)
        early = history.snapshot(self.conn, "2025-01-14")
        self.assertIsNone(early["qualified_goal"])
        self.assertEqual(early["funnel"]["events"], 0)
        self.assertIsNone(early["funnel"]["outbound_reply_rate"])
        self.assertEqual(early["campaigns"], [])

    def test_conflict_diagnostics_and_foreign_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = load_workbook(SOURCE)
            brands = book["Brands"]
            row = [c.value for c in brands[2]]
            row[0] = "Conflicting fixture"
            brands.append(row)
            path = Path(tmp) / "conflict.xlsx"
            book.save(path)
            book.close()
            conn = sqlite3.connect(":memory:")
            try:
                info = history.import_book(conn, path)
                errors = {r["error"] for r in info["diagnostics"]}
                self.assertEqual(
                    errors, {"Conflicting stable identifier", "Missing foreign key"}
                )
                self.assertEqual(history.evidence(conn, "Brands", row[4])["total"], 0)
                with self.assertRaises(ValueError):
                    history.import_book(conn, SOURCE)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()

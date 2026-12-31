import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from reconcile import InputError, MAX_FILE_BYTES, MAX_ROWS, parse_amount, read_rows, reconcile

ROOT = Path(__file__).resolve().parents[1]


class ReconciliationTests(unittest.TestCase):
    def test_money(self):
        self.assertEqual(parse_amount("12.3"), 1230)
        self.assertEqual(parse_amount("0"), 0)
        for raw in ("-1", "1.001", "1e2", "NaN", "1,200", "", " 1", "1000000000"):
            with self.subTest(raw=raw), self.assertRaises(InputError):
                parse_amount(raw)

    def test_sample_and_conservation(self):
        invoices = read_rows(ROOT / "data/invoices.csv", ("invoice_id", "amount"))
        payments = read_rows(ROOT / "data/payments.csv", ("payment_id", "invoice_id", "amount"))
        report = reconcile(invoices, payments)
        self.assertEqual(report["invoice_total_cents"], 61000)
        self.assertEqual(report["applied_payment_cents"], 37500)
        self.assertEqual(report["orphaned_payment_cents"], 2500)
        self.assertEqual(report["payment_total_cents"], 40000)
        self.assertEqual([x["status"] for x in report["invoices"]],
                         ["matched", "partial", "overpaid", "unpaid", "matched"])
        self.assertEqual(report, reconcile(list(reversed(invoices)), list(reversed(payments))))

    def test_invalid_rows_fail_closed(self):
        for content in ("invoice_id,amount\nI1,1\nI1,2\n",
                        "invoice_id,amount\nI1,1,extra\n",
                        "invoice_id,amount\nI 1,2\n", "wrong,amount\nI1,2\n",
                        "invoice_id,amount\nI1,-4\n"):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "input.csv"
                path.write_text(content)
                with self.assertRaises(InputError):
                    read_rows(path, ("invoice_id", "amount"))

    def test_resource_limits(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "input.csv"
            path.write_bytes(b"x" * (MAX_FILE_BYTES + 1))
            with self.assertRaisesRegex(InputError, "maximum size"):
                read_rows(path, ("invoice_id", "amount"))
            path.write_text("invoice_id,amount\n" + "".join(
                f"I{i},1\n" for i in range(MAX_ROWS + 1)))
            with self.assertRaisesRegex(InputError, "maximum row count"):
                read_rows(path, ("invoice_id", "amount"))
            with self.assertRaisesRegex(InputError, "regular file"):
                read_rows(Path(temp), ("invoice_id", "amount"))

    def test_cli_errors_do_not_echo_values_or_filenames(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "private-filename.csv"
            path.write_text("invoice_id,amount\nI1,sensitive-value\n")
            result = subprocess.run([sys.executable, "-B", "-m", "reconcile", str(path),
                                     "data/payments.csv"], cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("sensitive-value", result.stderr)
            self.assertNotIn("private-filename", result.stderr)
            path.write_bytes(b"\xff")
            with self.assertRaises(UnicodeError):
                read_rows(path, ("invoice_id", "amount"))

    def test_empty_inputs(self):
        self.assertEqual(reconcile([], [])["payment_total_cents"], 0)

    def test_cli_success_and_error(self):
        result = subprocess.run([sys.executable, "-m", "reconcile", "data/invoices.csv",
                                 "data/payments.csv"], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["payment_total_cents"], 40000)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad.csv"
            path.write_text("invoice_id,amount\nX,nope\n")
            result = subprocess.run([sys.executable, "-m", "reconcile", str(path),
                                     "data/payments.csv"], cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertIn("Validation failed", result.stderr)


if __name__ == "__main__":
    unittest.main()

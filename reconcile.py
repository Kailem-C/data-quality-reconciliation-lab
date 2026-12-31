"""Deterministic reconciliation of synthetic invoice and payment datasets."""
from __future__ import annotations

import argparse
import csv
import json
import io
import os
import stat
import re
import sys
from pathlib import Path


class InputError(ValueError):
    """Input could not be validated."""


_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
_AMOUNT = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,2})?")
MAX_FILE_BYTES = 1024 * 1024
MAX_ROWS = 10_000


def parse_amount(raw: str) -> int:
    """Convert a validated decimal amount to integer cents, without floats."""
    if not _AMOUNT.fullmatch(raw):
        raise InputError("invalid amount")
    whole, _, fraction = raw.partition(".")
    return int(whole) * 100 + int(fraction.ljust(2, "0"))


def read_rows(path: Path, headers: tuple[str, ...]) -> list[dict]:
    rows = []
    seen_ids = set()
    # Restrict the demo to bounded, regular-file snapshots. On platforms
    # supporting O_NONBLOCK, opening a FIFO cannot hang waiting for a writer.
    if not stat.S_ISREG(path.stat().st_mode):
        raise InputError("input must be a regular file")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise InputError("input must be a regular file")
        content = handle.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise InputError("input exceeds maximum size")
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
    if tuple(next(reader, [])) != headers:
        raise InputError(f"expected header {','.join(headers)}")
    for line, raw in enumerate(reader, 2):
        if line - 1 > MAX_ROWS:
            raise InputError("input exceeds maximum row count")
        try:
            if len(raw) != len(headers):
                raise InputError("wrong column count")
            record = dict(zip(headers, raw))
            for field in headers[:-1]:
                if not _ID.fullmatch(record[field]):
                    raise InputError(f"invalid {field}")
            identifier = record[headers[0]]
            if identifier in seen_ids:
                raise InputError(f"duplicate {headers[0]}")
            seen_ids.add(identifier)
            rows.append({**record, "amount_cents": parse_amount(record["amount"])})
        except InputError as exc:
            raise InputError(f"record {line}: {exc}") from exc
    return rows


def reconcile(invoices: list[dict], payments: list[dict]) -> dict:
    """Reconcile validated records. Every payment appears exactly once."""
    invoice_totals = {row["invoice_id"]: row["amount_cents"] for row in invoices}
    grouped = {key: [] for key in invoice_totals}
    orphaned = []
    for row in sorted(payments, key=lambda item: item["payment_id"]):
        payment = {key: row[key] for key in ("payment_id", "invoice_id", "amount_cents")}
        if payment["invoice_id"] in grouped:
            grouped[payment["invoice_id"]].append(payment)
        else:
            orphaned.append(payment)
    results = []
    for invoice_id, expected in sorted(invoice_totals.items()):
        applied = sum(row["amount_cents"] for row in grouped[invoice_id])
        if applied == expected:
            status = "matched"
        elif applied > expected:
            status = "overpaid"
        elif applied == 0:
            status = "unpaid"
        else:
            status = "partial"
        results.append({
            "invoice_id": invoice_id,
            "expected_cents": expected,
            "applied_cents": applied,
            "balance_cents": expected - applied,
            "status": status,
            "payment_ids": [row["payment_id"] for row in grouped[invoice_id]],
        })
    applied_total = sum(row["applied_cents"] for row in results)
    orphaned_total = sum(row["amount_cents"] for row in orphaned)
    payment_total = sum(row["amount_cents"] for row in payments)
    if applied_total + orphaned_total != payment_total:
        raise RuntimeError("payment conservation check failed")
    return {
        "invoice_total_cents": sum(invoice_totals.values()),
        "applied_payment_cents": applied_total,
        "orphaned_payment_cents": orphaned_total,
        "payment_total_cents": payment_total,
        "invoices": results,
        "orphaned_payments": orphaned,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("invoices", type=Path)
    parser.add_argument("payments", type=Path)
    args = parser.parse_args(argv)
    try:
        invoices = read_rows(args.invoices, ("invoice_id", "amount"))
        payments = read_rows(args.payments, ("payment_id", "invoice_id", "amount"))
        report = reconcile(invoices, payments)
    except InputError as exc:
        print(f"Validation failed: {exc}", file=sys.stderr)
        return 2
    except (OSError, UnicodeError, csv.Error):
        print("Validation failed: unreadable file or invalid CSV encoding/format", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

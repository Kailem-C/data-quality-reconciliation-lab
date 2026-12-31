# Data Quality & Reconciliation Lab

A standalone educational CLI that checks fictional invoice and payment records, rejects invalid inputs, and produces a deterministic JSON reconciliation report. Both sample files are wholly synthetic and represent an imaginary business. No production data, source systems, credentials, or private business logic are included.

## Quick start

Requires Python 3.10+; no third-party packages.

```bash
python -m reconcile data/invoices.csv data/payments.csv
python -m unittest discover -s tests -v
```

The first command writes JSON to stdout. Redirect it to a new file if desired. Validation errors print to stderr and exit with code 2 without emitting a report.

## Input contract

- Invoice columns: `invoice_id,amount`.
- Payment columns: `payment_id,invoice_id,amount`.
- Identifiers: 1–40 letters, numbers, hyphens or underscores; duplicate IDs in either file are rejected.
- Amounts: nonnegative decimal dollars, up to 2 decimal places and 9 integer digits; no grouping, signs or exponent notation.
- CSV must have exactly the declared headers and row width. UTF-8 with optional BOM is supported. Each file must be regular, at most 1 MiB and at most 10,000 data rows. Invalid input is rejected without echoing supplied values or filenames.
- Each payment references an invoice. Multiple distinct payments can reference the same invoice. An unknown invoice reference is reported, not silently discarded.

## Design

```
CSV → validated rows → integer cents → grouping by invoice reference → JSON report
```

Parsing is separated from the pure reconciliation engine. Integer cents avoid floating-point money errors. Rows are sorted by ID for repeatability; exact reference matching deliberately avoids guessing identities from amounts or dates. Missing, partial, exact, overpaid and orphaned records are visible, with a payment conservation check and independently summed invoice balance. A zero invoice with no payment is considered matched.

This is not an accounting package; no time zones, credits, refunds, multi-currency, audit retention, database, authentication, tax treatment or production integration. A real system would establish those requirements before extending the data model.

## Verification

Unit tests cover partial payments, duplicates, malformed amounts and headers, unknown references, ordering, zero values, and CLI exit codes. Example input contains five invoices and six payments; expected totals:

| Metric | Cents |
|---|---:|
| Invoice total | 61000 |
| Applied payments | 37500 |
| Orphaned payments | 2500 |
| Total payments | 40000 |

Invoice results: I-001 matched, I-002 partial, I-003 overpaid, I-004 unpaid, I-005 matched (zero invoice).

## Skills demonstrated

Python data validation, CSV ingestion, integer-based monetary arithmetic, deterministic aggregation, modular design, automated tests, CLI error handling, and documenting limitations.

## Security boundaries

Local CLI only; use synthetic examples or authorized local copies. It holds bounded input and output in memory. Do not commit actual invoices, payments or generated reports; ignore rules are a safeguard, not a secret scanner. The JSON report contains input IDs and amounts; protect it appropriately. This tool is not a hostile multi-tenant service or a sandbox. It follows local filesystem permissions and may follow symlinks to regular files. Third-party packages are not required.

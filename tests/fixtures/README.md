# Parser fixture provenance and formats

Every CSV in this directory is a hand-authored synthetic example. Names,
descriptions, dates, balances, and amounts are invented for parser tests; the
fixtures were not copied from a real person, bank, account, or statement.

- `sbi_metadata_split.csv` models a statement with metadata before its header,
  `Tran Date` / `Details` aliases, split debit and credit columns, Indian rupee
  notation and grouping, plus a bad date and a transaction with no amount.
- `axis_reversed_columns.csv` models the `CR` / `DR` / `BAL` aliases where the
  `CR` column represents incoming funds and the `DR` column represents outgoing
  funds. The fixture originally exposed the historical reversed parser alias mapping; the headers themselves use ordinary CR/DR semantics. Short, descending and balance-free variants exercise the corrected convention.
- `debit_credit_aliases.csv` covers `Date` / `PARTICULARS`, day-first dates,
  quoted Indian digit grouping, and accounting-style negative amounts.

The tests assert normalized rows and parser warnings for each fixture. These
examples are intentionally small and contain no account identifiers or actual
customer data.

## Phase 9 paired statements

`test_paired_ledger` in `tests/test_pdf_importer.py` builds CSV, XLS, XLSX and two-page ReportLab PDFs in memory or temporary storage. See `LAYOUTS` for exact headings and [bank coverage](../../roadmap.md#bank-coverage) for provenance. All dates are day first. A competing value date of 7 February must never replace a posting date.

| Posting date | Description | Type | Signed INR | Balance | Default category |
| --- | --- | --- | ---: | ---: | --- |
| 1 February 2024 | Example Salary | credit | +1000.25 | 1000.25 | Income |
| 2 February 2024 | Example Cafe | debit | −25.15 | 975.10 | Dining |

From zero, expect two candidates, both included without warnings or edits. One observable balance transition matches. Cash in and income are ₹1,000.25, cash out and spending ₹25.15, net and savings ₹975.10. PDF page 1 holds the credit and page 2 the debit. Both use line 3 for SBI, IDFC FIRST and the unnamed layout with split headings, line 2 otherwise. Repeated headers move 12 points on page 2. The generic example uses a separate direction and Kotak uses DR/CR suffixes.

The protected counterpart in `test_pdf_spatial_rows_and_page_break` and the four matching formats in `test_pdf_format_parity_and_locked_replacement` use an independent January ledger. From ₹100 opening, expect Salary +₹1,000.25 on 1 January (page 1 line 4), UPI Coffee Shop −₹25.15 on 5 January (page 1 line 5 through page 2 line 3) and NEFT Rent −₹100.10 on 6 January (page 2 line 4). Three candidates, three matched transitions, ₹875.00 movement, ₹975.00 closing. A missing final date blocks confirmation. Only synthetic inputs belong in these tests.

The separate `outlined_ledger` fixture reproduces only the ruled SBI layout with invented contents. A cover precedes the credit on page 2 line 3 and debit on page 3 line 2. The paired February expectations above apply, with two matched transitions from the printed zero opening. Only Balance is selectable in each header. The summary has one debit and one credit. A changed debit total or missing institution marker must reject this layout.

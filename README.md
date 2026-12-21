# LedgerLens

LedgerLens turns bank statements into an interactive financial dashboard on your own computer. Transaction categorization is deterministic and rule based; financial data is not sent to an external analysis service.

![LedgerLens statement import screen](docs/ledgerlens-import.jpg)

## Get started

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.14 or newer. From the project directory, run:

```sh
uv run python -m app
```

`uv` prepares the project environment on the first run. Open [http://127.0.0.1:8000](http://127.0.0.1:8000), and press Ctrl+C in the terminal to stop the server. The server listens only on this computer. It has no user authentication, so do not expose it to a network.

## Analyze statements

1. Choose **Standard** to save a report locally, or **Private** for a temporary, memory-only analysis.
2. Add one or more CSV, Excel (`.xlsx`, `.xls`), or selectable-text PDF statements. Optionally select a date range.
3. Preview the import, review mappings and warnings, correct or skip flagged rows, and resolve possible overlaps. Optionally assign registered accounts and review transfers.
4. Confirm to open the dashboard. Explore financial and cash flow summaries, charts and transactions; correct categories or financial treatment as needed.

The dashboard exports filtered transactions to CSV, the complete report as offline HTML, and the complete report to PDF through your browser's print dialog. Editing requires the running application. Accounts and categorization rules can be managed from the navigation bar.

## Import and calculations

- Imports recognize common date, description, debit, credit, signed amount, direction and balance headers. Ambiguous columns and unresolved rows require review. Running balances are reconciled before date filtering. Originals are not modified.
- Uploads are limited to 10 files, 10 MiB per file and 50 MiB per request. PDF imports require selectable text in a recognizable table; scanned PDFs need another export format. Locked PDFs can be unlocked in the preview.
- Duplicate removal requires reliable cross-source evidence; uncertain overlaps require a decision. Support varies by bank and export layout; see the [verification records](roadmap.md#bank-coverage).
- Cash flow includes transfers. Financial summaries exclude confirmed internal transfers and show gross expenses, refunds and net expenses separately. Amounts are rounded to paise.

## Rules and privacy

Rules are evaluated in order; the first match wins. In Settings, use plain text for a case-insensitive literal, `case:` for a case-sensitive literal, `re:` for a case-insensitive regular expression, or `re:case:` for a case-sensitive regular expression. Rules can apply to credits, debits or both. Standard-mode merchant corrections can be remembered for future imports; private corrections are temporary.

Standard reports and sessions are stored locally and expire after 180 days by default; change retention or delete reports through the app. Private reports stay in memory, expire after 15 minutes of inactivity, and disappear when ended or when the server stops. Previews are also temporary. Explicit downloads remain wherever you save them, and a PDF password does not protect generated reports. Local rules, settings and account registrations live in the ignored `data/` directory.

For implementation decisions, testing history, known limitations and planned work, see [roadmap.md](roadmap.md) and [docs/adr.md](docs/adr.md).

## Development

```powershell
uv run pytest
uv run ruff check .
uv run mypy
```

Install the Git hook once per clone with `uv run pre-commit install`. On each commit, Ruff and mypy check staged Python files. A version check requires changes under `app/` or to `main.py` to increase the version in `pyproject.toml` from the current commit and match the version in `uv.lock`; stage both files after running `uv lock`. The version check reads the Git index, including when running `uv run pre-commit run --all-files`. These local hooks can be bypassed and must be installed in each clone. Use synthetic statements when contributing tests; never commit private financial records.

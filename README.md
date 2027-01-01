# KaasLens

KaasLens turns bank statements into an interactive financial dashboard on your own computer. Transaction categorization is deterministic and rule based; financial data is not sent to an external analysis service.

![KaasLens dashboard with synthetic spending trends, hidden amounts and the masked PDF option](docs/kaaslens-dashboard.jpg)

## Get started

KaasLens runs locally in your browser. Start with the [official repository](https://github.com/HariprasadPoojary/KaasLens) or a verified source ZIP from [Releases](https://github.com/HariprasadPoojary/KaasLens/releases). Desktop installers are deferred.

### Windows

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) once. It can download Python 3.14 and the locked dependencies on first use. Allow internet access for that setup.
2. Extract the entire ZIP into a writable folder. If you cloned the repository, use the checkout directly.
3. Double-click **Start KaasLens.bat**. Keep the console open. Your default browser opens when the local server is ready. If the tab doesn't appear, copy the address printed in the console.
4. Try the sample `tests/fixtures/axis_reversed_columns.csv`. When finished, press **Ctrl+C** in the console. If asked to terminate the batch job, press **Y** and Enter. Closing the tab alone leaves KaasLens running.

### macOS

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and extract the entire ZIP into a writable folder, or use your checkout.
2. Open Terminal in the folder containing the [Makefile](Makefile). Run `make run` or simply `make`. If Make is unavailable, use the [direct command](#start-from-a-terminal) below or install [Apple's Command Line Tools](https://developer.apple.com/documentation/xcode/installing-the-command-line-tools) with `xcode-select --install`.
3. Allow internet access for the first setup. Your default browser opens when KaasLens is ready. If it doesn't, copy the address from Terminal. Try `tests/fixtures/axis_reversed_columns.csv`.
4. Keep Terminal open while using KaasLens. Press **Control+C** there to stop the server. Closing the tab alone leaves it running.

### Start from a terminal

Run this from the project directory for the same experience on Windows, macOS or Linux.

```sh
uv run --locked --no-dev python -m app --open
```

The launcher chooses an available port on `127.0.0.1`. Add `--port 8765` for a fixed port. Keep the server on your computer. There is no user authentication. Use a browser profile you trust with financial data.

**Where your data lives.** The launcher and `--open` use `%LOCALAPPDATA%\KaasLens` on Windows, `~/Library/Application Support/KaasLens` on macOS and `$XDG_DATA_HOME/KaasLens` (default `~/.local/share/KaasLens`) on Linux. This reuses the earlier Windows app's profile. Stop any previous instance before starting another one. Upgrading the source folder leaves this profile in place.

**Existing command-line users.** `uv run python -m app` still uses the project folder and [http://127.0.0.1:8000](http://127.0.0.1:8000). No files are migrated. To use an existing profile with either launcher, set `KAASLENS_DATA_DIR` to the absolute path of a trusted folder containing `data/`, `reports/` and `sessions/`. See [automatic reload](#run-with-automatic-reload) for development.

### Verify a release

Download `KaasLens-<version>-source.zip` and `SHA256SUMS` together. Substitute the actual version in the commands below.

- In PowerShell, run `Get-FileHash .\KaasLens-<version>-source.zip -Algorithm SHA256` and compare the hash to the matching line in `SHA256SUMS`.
- In macOS Terminal, run `shasum -a 256 -c SHA256SUMS` from the download folder and check that the named ZIP shows `OK`.

With the GitHub CLI, verify provenance using `gh attestation verify KaasLens-<version>-source.zip --repo HariprasadPoojary/KaasLens --source-digest <full-commit-sha>`. Use the commit linked in the release notes. The checksum covers the named asset only. Stop if verification fails or the OS blocks the file.

## Analyze statements

![Import screen with two synthetic statements and hidden totals in Recent reports](docs/kaaslens-import.jpg)

1. Select **Choose files** or drop one or more CSV, Excel (`.xlsx`, `.xls`), or selectable-text PDF statements.
2. Keep **Standard** to save locally or choose **Private** for a temporary, memory-only report. **Date range** defaults to all dates.
3. Preview the import, review mappings and warnings, correct or skip flagged rows, and resolve possible overlaps. Optionally assign registered accounts and review transfers.
4. Select **Confirm and open report** to open the dashboard. Explore financial and cash flow summaries, charts and transactions; correct categories or financial treatment as needed.

**Edit rule** opens Settings in this window. Use Back within 15 minutes to restore the Standard report's filters, position and valid period selections. Leaving a dashboard hides amounts again. Expired Private reports cannot be reopened.

The transaction table shows 50 rows per page. Search, filters and sorting apply across all pages. On small screens, open **Filters** for date, category, direction and treatment. Editing transactions requires the running application. Accounts and categorization rules can be managed from the navigation bar.

### Import a digital PDF

Use the original bank download. Try selecting a transaction in the PDF viewer first. Printing a statement to another PDF can turn its text into outlines. If even one page needs OCR, KaasLens rejects that file. Replace it with a selectable-text PDF, CSV or workbook.

In Preview, enter the password only beside the locked file. An incorrect password can be retried without reselecting other statements. After unlocking, check the posting dates, debit and credit columns, running balances and page locations. Correct or explicitly skip uncertain entries before confirming. A resumed unlocked preview does not need the password again.

Native checks cover a ruled Axis layout and a seven-column SBI layout with a final summary. SBI exports with outlined headings require matching borders and printed debit and credit counts and totals. Layouts can vary by channel. See [bank coverage](roadmap.md#phase-9-digital-pdf-coverage) for the synthetic examples and limits.

### Resume an import

During preview, open **Accounts**, **Settings** or **Reports** in the same tab. Select **Import** to return to the same position and expanded sections. Newly registered accounts are available when you return. Refreshing the page also restores the review.

KaasLens keeps pending corrections, date filters, column mappings and transfer or overlap selections temporarily in memory. Apply visible edits before confirmation or select **Undo pending edits**. Unchecking a worksheet keeps its pending corrections and mappings for when you reselect it. Removing or replacing the file clears them. Wait for saving to finish before refreshing. PDF passwords and unsubmitted file selections are excluded.

If a worksheet or account change fails, the last confirmed selection stays visible. Choose **Retry selection** to try again or **Reload preview** to check the saved state. When the draft is full, apply corrections individually until saving resumes. Keep the tab open while any edits are unsaved.

If KaasLens can't restore your preview, check that the app is running and choose **Retry**. After two failed attempts, you can also choose **Start a new import**. Confirming gives up the current preview even if the app is offline. Choose **Discard preview** to start over during a review.

Both modes clear the preview after confirmation, 15 minutes of inactivity or an app restart. With two minutes left, choose **Keep reviewing** on Import or **Return to Import** from another page in the same tab. The warning alone doesn't reset the timer. Closing the tab loses its link to the review.

### Find and review reports

- **Show amounts** and **Hide amounts** control Recent reports, the Reports page and each dashboard independently. Amounts start hidden. Transaction rows remain visible on screen.
- Import shows the three most recent Standard reports. Open **Reports** or **View all reports** to compare income, net expenses and net savings or delete a saved report. The ten most recent appear first. Search by filename, displayed date or session ID to include older reports, or choose **Show all reports**. Private reports never appear here.
- Open **Review uncategorized** on a dashboard to assign categories. Search descriptions and move between pages of 50 transactions. **Save categories** applies all pending changes, including those hidden by your search. Save before leaving the page.
- Select an underlined amount or a chart item to see matching transactions. Charts load as you scroll.

### Choose a reporting cycle

Use the controls above the dashboard totals to switch views without uploading again. Select a chart item or an underlined figure to inspect the transactions behind it. Cash flow and transaction dates always follow the bank statement.

| View | How it groups transactions |
| --- | --- |
| **Calendar Month** | The default. Income, purchases and refunds count in the month they were posted. |
| **Budget Month** | The primary salary funds the following month by default. Other income, purchases and refunds stay in their posting month. Pay allocated beyond the report appears separately and is excluded from current savings. |
| **Salary-to-Salary** | Each cycle includes the entire payday through the day before the next primary payday. This view needs activity in at least two months and at least one qualifying payday. |

Only positive **Salary** credits treated as income qualify. If a payment was missed, correct its category and check its treatment. The last qualifying credit each month is the default payday. Change **Primary** in either payday view to update both. In **Budget Month**, open **Paydays and allocations** to move additional credits forward or uncheck a credit to keep it in its bank month.

If an upload or date filter left out the pay that funds the first month, choose **Show amounts** and enter **Manual opening salary** under **Paydays and allocations**. Press Enter to apply it or clear the field to remove it. This adds income once to the first budget month without creating a bank transaction.

For example, a December-only report with ₹45,000 in expenses and ₹85,000 paid on December 31 shows ₹40,000 in calendar savings. With ₹80,000 in opening pay, Budget Month shows ₹35,000 in savings and sets aside ₹85,000 for January. Cash flow stays ₹40,000.

In **Salary-to-Salary**, activity before the first payday and the unfinished final cycle are **Partial**. A missing payday month between paydays makes a cycle **Extended**. Both stay visible and are excluded from the regular-cycle average. Under **Paydays and cycle boundaries**, enter a date in a missing month and select **Add boundary** to split the cycle without adding income. Activity dates alone cannot confirm full statement coverage.

Standard reports save these choices independently. Private reports keep them until the session ends or expires. After a category or treatment correction, check any warning about removed choices. If saving fails, use **Retry save** before downloading HTML or leaving the report.

### Browse and compare spending

Every report opens on **All periods** in its saved reporting view. Choose a month and year in Calendar Month or Budget Month, or an inclusive date range in Salary-to-Salary. **Previous** and **Next** step through the schedule, including quiet months. Selecting **All periods** restores the whole dashboard. Import checks always describe the original report.

Choose **Compare periods** to see the latest two eligible periods in this view. Change **Baseline** or **Comparison** to compare nonadjacent periods, or **Swap periods** to reverse the calculation. **Back to dashboard** returns to the period you were browsing. Navigation and comparison choices last only in the open tab. The transaction search and filters never change dashboard or comparison figures.

- Compare periods from one confirmed report. Upload overlapping statements together and resolve any duplicate questions in preview. Each period needs a confirmed transaction. An allocated salary counts, while a manual adjustment alone cannot qualify a month.
- **Partial** cycles require manual selection. **Extended** cycles can be compared. Check the dates after a correction. If a period no longer exists, the report explains the change.
- **Incomplete coverage** means a date cutoff, dated skip or partial cycle limits the available figures. Both sides remain visible but all changes are hidden. For example, a November 15 end filter cuts November short. If the last transaction simply happened on November 15, coverage remains **uncertain** and changes are shown. Quiet days, paydays and older reports without import bounds cannot establish continuous coverage.

Net spending equals purchases less refunds in the category and period where the refund was received. Savings equal income less net spending. Internal transfers affect cash flow only. An absent category counts as zero in an available period. Change equals the comparison value minus the baseline value. A dash in the percentage column means the baseline was zero or negative.

For example, October net spending of ₹5,000 followed by ₹2,000 of November purchases and ₹3,000 of refunds gives November net spending of −₹1,000. With no known cutoff or gap, the change is −₹6,000 (−120.0%). Reversing the comparison gives a ₹6,000 increase with no percentage.

Select an underlined figure on either side to replace the table filters with the contributing transactions. **Clear filters** restores posted rows. In the December example above, adding January transactions brings the ₹85,000 salary into January budget income. Inspect January income to see the December 31 credit with its original date. January cash flow still counts only January postings. Any manual opening amount is listed separately.

### Share or export a report

Choose the month or cycle to share, or select **All periods** for the whole report. Choose **Download PDF** or use the browser print command, then select **Save as PDF** on A4. Check the reporting cycle, visibility label and page count in print preview. Turn off browser headers and footers to avoid adding a local path or report URL. If chart preparation fails, retry **Download PDF**. Reload the report if the problem persists.

- With amounts hidden, choose **Download PDF · Masked** to share charts and category shares without monetary amounts or the transaction table. KaasLens masks common currency formats in merchant descriptions and notes. Check the preview for names, account labels and any sensitive free text, including amounts without currency markers, before sharing.
- Select **Show amounts** and then **Download PDF · Full** to include every posted transaction in the selected period across all pages, regardless of filters or drill-downs. Budget Month explains salary allocations and adjustments separately. **A Full PDF while comparing includes the entire report’s transaction list.** Return to the dashboard and select one period to limit the rows.
- **Download CSV** includes matching bank transactions across all pages with their signed amounts and original posting dates. Manual opening salary never creates a CSV row.
- **Download HTML** saves all periods with the reporting view and payday choices. **Anyone with the file can reveal every transaction and any manual opening salary**, even if amounts were hidden or the private session has expired. Open the file offline to switch views, inspect rows, print or export CSV. Changes stay in that open copy. Reopening the file restores the downloaded choices. To keep a change, make it in the original report and download a fresh copy.

## Import and calculations

- Imports recognize common date, description, debit, credit, signed amount, direction and balance headers. Ambiguous columns and unresolved rows require review. Running balances are reconciled before date filtering. Originals are not modified.
- Uploads are limited to 10 files, 10 MiB per file and 50 MiB per request. PDF imports require selectable text in a recognizable table; scanned PDFs need another export format. Locked PDFs can be unlocked in the preview.
- Excel supports up to 50 sheets, 100,000 rows per sheet and 128 columns. Encrypted workbooks and formulas without cached values may need a fresh export. Text PDFs support up to 200 pages, 500,000 characters, 50,000 physical lines and 128 columns. The local worker stops after 25 seconds. Each preview also has a combined limit of 100,000 source rows and 500,000 cells, so split very large imports into smaller batches.
- Duplicate removal requires reliable cross-source evidence; uncertain overlaps require a decision. Support varies by bank and export layout; see the [verification records](roadmap.md#bank-coverage).
- Axis and SBI layouts have been checked against local native exports. Synthetic examples also cover HDFC, ICICI, Kotak, IDFC FIRST, Canara and PNB workbook layouts. Exact native formats vary by bank and download channel.
- Cash flow follows transaction signs and includes transfers. Financial summaries exclude confirmed internal transfers. Net expenses equal gross purchases less refunds in the refund receipt period; savings equal income less net expenses. Amounts are rounded to paise, and dates default to day-first when ambiguous. Check source balances and warnings before relying on totals.

## Rules and privacy

Search **Settings → Category rules** by category or pattern. **Expand all** opens the matching rules. Search preserves the full priority order. Use the arrows to change priority, then open **Test a payment** to check a match before selecting **Save changes**. The unsaved indicator stays visible while your draft differs from the saved rules. **Reload** offers to discard pending edits.

Rules are evaluated in order; the first match wins. In Settings, use plain text for a case-insensitive literal, `case:` for a case-sensitive literal, `re:` for a case-insensitive regular expression, or `re:case:` for a case-sensitive regular expression. Rules can apply to credits, debits or both. Standard-mode merchant corrections can be remembered for future imports; private corrections are temporary.

Standard reports and sessions are stored locally and expire after 180 days by default; change retention or delete reports through the app. Private reports stay in memory, expire after 15 minutes of inactivity, and disappear when ended or when the server stops. Previews are also temporary. Explicit downloads remain wherever you save them, and a PDF password does not protect generated reports. Local rules, settings and account registrations live in the active profile's `data/` directory.

### Recover from an import or startup problem

| Problem | What to do |
| --- | --- |
| Cannot open localhost | Use the address in the current console. The automatic port can change on restart. If the original CLI's port 8000 is in use, stop the previous KaasLens instance or run `uv run python -m app --port 8765` and open [http://127.0.0.1:8765](http://127.0.0.1:8765). |
| Incorrect columns or ambiguous debit/credit | Open the column mapping in Preview, select the correct headers and direction, then apply and review the reconciliation. |
| Invalid or duplicate-looking transactions | Correct flagged rows, explicitly skip rows that should be excluded, or select only the confirmed overlap copies. Review the included count before confirming. |
| Locked, scanned or unreadable file | Retry the PDF password if prompted; otherwise request a CSV, Excel or selectable-text PDF export from the bank. Replace or remove the failed file in Preview. |
| Missing history after an upgrade | Check which profile you launched. Preserve the original `sessions/`, `reports/` and `data/` folders. Check retention and reopen from Reports. If a report is unavailable, re-import the original statement. Only restore pickle sessions created by your own local application. |
| Invalid categorization rule | Correct the reported pattern in Settings and save again. Use `re:` only for a raw regular expression. |

For implementation decisions, testing history, known limitations and planned work, see [roadmap.md](roadmap.md) and [docs/adr.md](docs/adr.md).

## Development

### Run with automatic reload

Automatic reload is off by default. To restart the server whenever a Python file changes, run this command from the project root in a terminal.

```sh
uv run python -m app --reload
```

To use a different port, add `--port`. This example serves KaasLens at [http://127.0.0.1:8765](http://127.0.0.1:8765).

```sh
uv run python -m app --reload --port 8765
```

Refresh the browser manually after the server restarts. Each restart clears unfinished import previews and private reports.

### Setup and checks

```powershell
uv sync --locked
uv run pre-commit install
uv run pytest
uv run ruff check .
uv run mypy
uv lock --check --offline
```

After each code change, format new and edited files before running tests. Substitute your changed paths in these examples.

```powershell
uv run ruff format app/const.py
uv run --locked pre-commit run prettier --files app/templates/index.html app/templates/css/base.css app/templates/js/preview.js
```

Pre-commit downloads and caches Node.js and Prettier on first use. The app itself runs without Node.js. Prettier skips the Jinja template `app/templates/report.html`. Its separate CSS and JavaScript files are still formatted. HTML formatting leaves embedded scripts and styles alone to preserve template placeholders.

Both formatters also run on staged files before linting and type checking. If either rewrites a file, review and re-stage the changes, then retry the commit.

The [browser regression suite](tests/browser/test_workflows.py) uses a temporary local server, isolated folders and synthetic statements. Run it separately with the optional Playwright dependency.

```powershell
uv run --locked --group browser playwright install --only-shell chromium
uv run --locked --group browser pytest tests/browser
```

To use an existing Microsoft Edge installation, skip the install command and set `$env:KAASLENS_BROWSER_CHANNEL = "msedge"` before running the browser tests. The [Checks workflow](.github/workflows/checks.yml) runs both test suites, Ruff, mypy and lockfile validation on pull requests and pushes to `main`.

To try KaasLens with synthetic data, upload `tests/fixtures/axis_reversed_columns.csv` on the Import page.

The Python modules are grouped into `app/statements/` (statement readers and import review), `app/categorization/` (rules and merchant matching), `app/analysis/` (financial summaries, accounts and treatments), and `app/web/` (page assets and report rendering). The server entry point is `app/fast_api.py`. See [AGENTS.md](AGENTS.md) for module responsibilities.

Install Git hooks per clone. Application changes require a version bump in `pyproject.toml` and matching `uv.lock`. Follow the [bank-format contribution guide](docs/bank-formats.md) to add or verify layouts using invented transactions.

## Contributing and security

Start with [the contribution guide](CONTRIBUTING.md). Only share synthetic examples. [Report vulnerabilities privately](SECURITY.md).

## License

Copyright 2026 Hariprasad Poojary. Licensed under the [Apache License, Version 2.0](LICENSE) (Apache-2.0). See the [notice](NOTICE) and [third-party terms](THIRD_PARTY.md).

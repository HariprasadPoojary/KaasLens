# LedgerLens implementation roadmap

**First priority — import Excel statements from Indian banks.**
Users should be able to upload an original `.xlsx` or `.xls` workbook, preview its transactions and generate an accurate report without converting it to CSV.

**Start with [Phase 1A](#phase-1a-excel-imports-for-indian-banks).** Keep CSV working while adding Excel. Broader CSV improvements follow in Phase 1B.
The [completed baseline](#completed-baseline) records the previous roadmap through item 3.3.
The [later backlog](#later-backlog) keeps additional ideas separate from this release.
Architectural decisions and their rationale are recorded in [docs/adr.md](docs/adr.md).

## How to track work in Git

- Keep each task ID stable. Reference it in the commit or pull request, for example `P2.4 Preserve genuine repeat payments`.
- Check a task in the same change as its implementation, tests and relevant documentation. Include the test names or a short verification note in the change.
- Check the final **Verify** item in each phase only after its tasks and examples pass. If a regression reopens a task, clear its box and record why.
- Keep the plan, implementation history and verification records here. Record significant architectural decisions in [docs/adr.md](docs/adr.md) and link the relevant ADR from its task. Never include customer records, account numbers, passwords or real statement files in Git.

| Phase | What the user can do | Requires |
| --- | --- | --- |
| [1A. Excel first](#phase-1a-excel-imports-for-indian-banks) | Import `.xlsx` and `.xls` statements from Indian banks | Existing upload, preview and report flow |
| [1B. CSV accuracy](#phase-1b-reliable-csv-imports-and-totals) | Trust signs, dates, row counts and totals across CSV and Excel | 1A |
| [2. Import review](#phase-2-review-and-confirm-transactions) | Fix, skip and reconcile rows before analysis | 1A and 1B |
| [3. Privacy](#phase-3-standard-and-private-modes) | Choose saved or temporary analysis | 2 |
| [4. Text PDFs](#phase-4-text-pdf-imports) | Combine text PDFs with Excel and CSV | 2 and 3 |
| [5. Financial analysis](#phase-5-accounts-transfers-and-refunds) | Separate personal spending from cash movement | 2 and 3 |
| [6. Interface](#phase-6-dashboard-and-application-redesign) | Explore totals and correct transactions from the dashboard | 3, 4 and 5 |
| [7. Release](#phase-7-compatibility-and-release-checks) | See tested layouts, limitations and usage guidance | 1–6 |

Excel tasks P4.1–P4.3 moved to the front of the queue and retain their original Git IDs. Phases 4 and 5 can proceed independently after phase 3.
The application architecture is documented in [ADR-001](docs/adr.md#adr-001--local-deterministic-application-architecture).

## Phase 1A. Excel imports for Indian banks

Related decisions — [ADR-002](docs/adr.md#adr-002--bounded-excel-readers), [ADR-003](docs/adr.md#adr-003--shared-statement-normalization-and-layout-detection).

Build one importer that recognizes transaction layouts by their headers and values. A workbook from an unlisted bank should work when its columns can be identified.
Include all eight banks in the [initial coverage record](#excel-verification-record) during Phase 1A. Use the list to track test coverage.

The user has sample exports from Axis Bank and State Bank of India (SBI). Check those layouts locally when the files arrive.
Use public documentation and synthetic workbooks for other banks. Work on those layouts can proceed without additional user samples.
Keep original files and any generated reports local, outside Git. Commit only synthetic fixtures with invented values.

- [x] **P4.1** Record the existing test results. Choose local readers for both modern `.xlsx` and legacy `.xls` files. Check Python 3.14 compatibility, licensing, maintenance, security and memory use. Manage dependencies with `uv`.
  - Baseline on Python 3.14.2: 170 passed, two pre-existing report test failures caused by case-sensitive HTML assertions (`test_is_valid_html`, `test_contains_kpi_values`). Corrected the assertions; the complete suite with the first synthetic workbook tests passed (180 tests).
  - Selected and tested openpyxl 3.1.5 and xlrd 2.0.2 on Python 3.14.2. Library evaluation, alternatives, resource limits and configuration are recorded in [ADR-002](docs/adr.md#adr-002--bounded-excel-readers).
- [x] **P4.2** Accept both extensions case-insensitively in the file picker, drag-and-drop, `POST /preview` and `POST /analyze`. Inspect file contents, apply upload limits and explain damaged, mislabeled or unsupported files. Keep CSV and mixed uploads working.
  - `test_excel_mixed_preview_sheet_selection_and_real_report`, `test_reject_invalid_workbooks`, and the existing upload limit and cleanup tests exercise both formats, uppercase suffixes and mixed CSV/Excel uploads.
- [x] **P4.3** Detect transaction sheets and header rows. Show sheet names, status and counts, preselect transaction sheets and honor user changes. Handle Excel dates, text dates, blank cells, formatted amounts and repeated totals. Preserve source sheet and row, reuse aliases in `app/const.py` and normalize to `date`, `description`, `amount` and `type`. Report uncertain dates or debit and credit direction before including them in totals.
  - Generic import tests exercise native dates, Indian day-first text dates, metadata and repeated headers, separated columns, signed amounts, Dr/Cr markers, invalid direction exclusion, optional balances, physical sheet/row provenance and sheet selection. Numeric amounts are rounded to paise and running balance discrepancies are surfaced in warnings. Preview recalculates counts and totals after sheet changes.
- [x] **EX.0** Research the Excel layouts of all eight initial banks. Record sources and gaps per layout. Build synthetic `.xlsx` and `.xls` tests for separate debit and credit columns, signed amounts, direction indicators, alternate date headers and missing balances. Use generic examples when exact bank headers are unknown.
  - See the coverage and source table below. `test_researched_layout_examples`, `test_signed_amount_with_no_balance` and `test_workbook_detection_and_preselection` generate all workbooks from invented data in the test temporary directory.
- [x] **EX.1** Check the Axis Bank sample locally. Identify metadata, headers, transaction references, dates, amount direction, balances and footer rows. Reproduce the layout with invented data and test the expected rows and warnings.
  - Two native XLS statements have the transaction header at row 17 (`SRL NO`, `Tran Date`, `CHQNO`, `PARTICULARS`, `DR`, `CR`, `BAL`, `SOL`). DR is outgoing and CR incoming in the supplied XLS layout. Reference and branch columns are optional for analysis. Text dates and all running balance changes reconciled independently, with 528 and 127 valid transactions and no warnings. The supplied CSV layout has separate historical alias handling, covered in Phase 1B. The synthetic Axis tests reproduce the header and both money directions.
- [x] **EX.2** Repeat independently for the SBI sample. Check transaction dates against value dates where both exist, and ensure headings, opening balances and summaries never become transactions.
  - Two native XLSX statements have the transaction header at row 18 (`Date`, `Details`, `Ref No/Cheque No`, `Debit`, `Credit`, `Balance`). Neither contains a separate value-date field. The post-transaction debit/credit count summary and explanatory notes are excluded. Independent date, signed amount and running balance checks matched 239 and 75 imported transactions, respectively, with no warnings. Synthetic SBI examples include the count/total footer, and HDFC/ICICI/IDFC examples test precedence of transaction date over value date.
- [x] **EX.3 Verify** both formats through upload, preview, sheet selection, analysis and the rendered report. Cover the researched layouts, the supplied samples and a workbook with no recognizable bank name. Compare dates, row counts and debit and credit totals to the paise. Reconcile balances where available. Test corrupt files, mixed CSV and Excel uploads, and different sheet selections. Re-run the CSV suite and document unverified layouts and limitations.
  - Verified all four supplied native Excel workbooks through `/preview`, explicit worksheet selection, `/analyze`, saved normalized session and the actual HTML report using isolated local directories. Independent row/date/amount and balance comparisons matched to the paise. All test reports and temporary inputs were removed.
  - All 16 synthetic bank/format combinations passed real preview and rendered dashboard checks. The unbranded multi-sheet workbook, corrupt and mislabeled workbooks, mixed CSV/Excel inputs, modified sheet selections, and existing CSV tests passed. Each synthetic bank example has two transactions (1–2 Feb 2024), a ₹60,000.25 credit, ₹1,250.15 debit and ₹58,750.10 net, with matching balances where supplied and no warnings.
  - Local Brave browser smoke test passed with an invented multi-sheet XLSX workbook: file picker, automatic sheet selection, disabled summary sheet, deselect salary, refresh preview, confirm, and dashboard with one ₹1,250.15 debit and zero credits. Report charts rendered. JavaScript syntax validation passed.
  - Sample validation exposed two report defects: custom-category credits were omitted from cash totals, and dates spanning May and September could fail HTML generation. Fixed direction-based cash totals and explicit chronological date handling. Report display and chart labels now retain two decimal places. Regression tests: `test_cash_direction_independent_of_custom_categories`, `test_report_dates_include_may_and_september`.
  - Final verification on Python 3.14.2: **206 pytest tests passed** including CSV regressions, Ruff passed, mypy passed, and pre-commit hooks installed. Native layouts without samples remain unverified. Encrypted workbooks, multi-line/split headers, unformatted numeric date serials and missing formula caches may require a different workbook export. Balance mismatches are reported, and broader mapping, row corrections and overlapping-file reconciliation remain scheduled for Phases 1B and 2.

### Excel verification record

| Bank | Layout evidence and research gap | `.xlsx` | `.xls` |
| --- | --- | --- | --- |
| Axis Bank | Local native XLS samples; [official download guide](https://application.axis.bank.in/webforms/axis-support/sub-issues/sub-issues/Bank-SB-statement-1.aspx). | Synthetic layout only | Verified locally on two native exports |
| State Bank of India (SBI) | Local native XLSX samples. No native XLS example supplied. | Verified locally on two native exports | Synthetic layout only |
| HDFC Bank | [Official Excel download FAQ](https://www.hdfc.bank.in/need-help/net-banking-faqs) and [secondary PDF layout description](https://convertfin.com/bank-statement-examples/hdfc); date, value date, narration, withdrawal, deposit and balance. Native Excel headings unverified. | Synthetic layout only | Synthetic layout only |
| ICICI Bank | [Official statement guide](https://www.icici.bank.in/personal-banking/accounts/savings-account/statements) describes components; [secondary PDF layout guide](https://statementtoxl.com/banks/icici-bank-statement-to-excel/) suggests value and transaction dates, remarks, withdrawal, deposit and balance. Native Excel headings unverified. | Synthetic layout only | Synthetic layout only |
| Kotak Mahindra Bank | [Official download guide](https://www.kotak.bank.in/en/stories-in-focus/accounts-deposits/savings-account/how-to-get-a-bank-statement-online.html.html) mentions Excel; [secondary PDF layout guide](https://statementtoxl.com/banks/kotak-bank-statement-to-excel/) describes split and Dr/Cr-marked amount variants. Native Excel headings unverified. | Synthetic layout only | Synthetic layout only |
| IDFC FIRST Bank | [Official statement guide](https://www.idfcfirst.bank.in/customer-care-sr/categories/accounts/statement-of-account-request) describes format choice; [secondary PDF layout guide](https://credilens.baseworks.in/convert/idfc-first-bank-statement-to-excel) describes transaction/value dates and split columns. Native Excel headings unverified. | Synthetic layout only | Synthetic layout only |
| Canara Bank | [Public PDF parser project](https://github.com/iambalaji-k/bankstatementparser) describes a split-amount ledger layout. Native Excel headings and download format unverified; generic split-amount example without balance. | Generic synthetic layout only | Generic synthetic layout only |
| Punjab National Bank | [Official e-statement guide](https://www.pnb.bank.in/PNB-E-Statement.html) describes statement access, not Excel headers. Generic direction-indicator example. Native Excel layout and download format unverified. | Generic synthetic layout only | Generic synthetic layout only |

Update only the cells covered by evidence. A converted or synthetic workbook tests the reader but cannot verify a bank's native export in another format.

## Phase 1B. Reliable CSV imports and totals

Related decisions — [ADR-003](docs/adr.md#adr-003--shared-statement-normalization-and-layout-detection), [ADR-004](docs/adr.md#adr-004--signed-money-paise-precision-and-full-statement-reconciliation).

Work in [parser.py](app/parser.py), [const.py](app/const.py), [analyzer.py](app/analyzer.py) and the [existing tests](tests/).

- [x] **P1.1** Compare CSV results with the baseline recorded in Phase 1A. Add a regression test using the first two rows of the [synthetic Axis example](tests/fixtures/axis_reversed_columns.csv). Repeat with descending dates and missing balances.
  - Phase 1A baseline reproduced: 206 tests passed. Both native Axis CSV files previously failed while parsing a header on line 19 and a malformed quoted footer. The two-row fixture now uses conventional CR/DR semantics in ascending and descending order, with and without balances. See `test_short_axis_fixture_preserves_directions` and `test_two_rows_can_detect_reversed_bank_labels`.
- [x] **P1.2** Use consistent encoding and delimiter detection throughout parsing. Match headers case-insensitively, keep aliases in `app/const.py` and handle introductory text, repeated headers and trailing summaries.
  - CSV now uses a single detected delimiter and decoded text, with UTF-8 BOM, UTF-16 BOM, Windows-1252 and Latin-1 coverage. CSV and Excel share header aliases and row normalization in `app/statement_rows.py`. `test_encoding_delimiter_and_case_insensitive_headers` covers 16 encoding/delimiter combinations; irregular-record and malformed-footer tests cover metadata and repeated headers.
- [x] **P1.3** Read separate debit and credit columns, signed amounts, and amounts with a direction indicator. Check ambiguous directions against balances in statement order. Flag uncertainty before reporting a total.
  - Conventional DR/CR labels work without a balance; consistent contrary balance evidence can reverse both split columns, including two-row statements. Missing/unknown direction indicators can be resolved by an exact balance change. Contradictory or unresolved signs require review, withhold preview totals and block direct analysis before date filtering. Tests cover split, signed and indicator formats and unresolved directions in CSV and Excel.
- [x] **P1.4** Handle day-first dates, ambiguous dates, Indian digit grouping, rupee symbols, parentheses and paise. Preserve precision through calculations, display and export. Sort using dates before formatting them.
  - Date and money normalization decisions are recorded in [ADR-003](docs/adr.md#adr-003--shared-statement-normalization-and-layout-detection) and [ADR-004](docs/adr.md#adr-004--signed-money-paise-precision-and-full-statement-reconciliation). `test_signed_amount_and_accounting_formats`, `test_month_first_evidence_applies_consistently_to_ambiguous_dates`, `test_mixed_date_conventions_warn_about_ambiguous_dates` and the analyzer and report tests cover these behaviors.
- [x] **P1.5** Account for every candidate transaction. Capture its source position and all issues once. Distinguish malformed lines and missing values from metadata, opening balances and closing totals.
  - Candidate counts, file and physical row/line ranges, aggregated row issues and exclusion status are returned in the preview. Malformed quoted records are flagged and later recognizable records recovered; introductory content, blank lines, notes, repeated headers and balance/total rows are handled separately. `test_repeated_headers_multiline_records_and_row_accounting`, malformed quote and footer tests verify provenance and counts.
- [x] **P1.6** Preserve `date`, `description`, `amount`, `type` and the later `category` field. Keep cash direction independent of category names. Test a salary credit assigned to a custom category.
  - Retained the normalized transaction and categorizer schema. The analyzer sums inflows and outflows by sign in integer paise; `test_cash_direction_independent_of_custom_categories` and the short Axis fixture tests confirm a custom-category salary still counts as income.
- [x] **P1.7 Verify** that a ₹60,000 credit and ₹1,250 debit produce ₹58,750 net movement. If direction is unresolved, require review. Where balances exist, compare opening balance plus movements with closing balance before date filtering and explain discrepancies.
  - The short Axis regression verifies ₹60,000 credit, ₹1,250 debit and ₹58,750 net. `test_full_statement_reconciliation_before_date_filter` verifies the paise-level version (₹60,000.25 credit, ₹1,250.15 debit, ₹58,750.10 net) through preview, date filtering and rendered reports for CSV, XLS and XLSX. `test_preview_requires_direction_review_and_analyze_cannot_bypass_it`, `test_excel_uncertain_sheet_requires_review_until_deselected` and `test_reconciliation_discrepancy_is_reported_before_filter` verify the review gate and discrepancy reporting.
  - Independently checked each native local statement against source rows using decimal arithmetic, including transaction dates, signed amounts, running balances, opening plus movements versus closing, preview/API totals, saved sessions and generated HTML reports. Axis CSV: 527 and 127 transactions; Axis XLS: 528 and 127 transactions; SBI XLSX: 239 and 75 transactions. All six reconcile to the paise. The two CSV exports contain a malformed quoted explanatory footer, which is reported without losing candidate transactions. No native SBI CSV sample was supplied; its CSV layout remains covered by synthetic fixtures. Native validation artifacts were isolated and removed.
  - Verified JavaScript preview review gating, currency formatting, and CSV export of ISO dates and signed two-decimal amounts. Final verification on Python 3.14.2: **252 pytest tests passed** (46 additional cases over the Phase 1A baseline), Ruff passed, mypy passed, and the pre-commit hook remains installed. Full in-app transaction corrections and overlap reconciliation continue in Phase 2; until then, unresolved directions require source correction or deselecting the affected worksheet.

## Phase 2. Review and confirm transactions

Related decisions — [ADR-005](docs/adr.md#adr-005--revisioned-memory-backed-import-review), [ADR-006](docs/adr.md#adr-006--evidence-based-overlap-removal).

Extend [the upload page](app/templates/index.html), [FastAPI routes](app/fast_api.py) and the parser. Keep direct CSV analysis available for existing callers.

- [x] **P2.1** Parse uploads once. Return a temporary preview ID, revision, per-file counts, detected fields, sample rows and warnings from `POST /preview`. Keep source rows and pending edits in bounded local memory only.
  - Implemented the revisioned, memory-backed review in `app/import_review.py`, described in [ADR-005](docs/adr.md#adr-005--revisioned-memory-backed-import-review). `test_import_review_250_candidates_and_rendered_skips`, `test_review_sheet_selection_uses_cached_workbook` and the preview capacity tests exercise the flow.
- [x] **P2.2** Accept recognized layouts automatically. Request confirmation for uncertain column assignments. Recalculate the sample, totals and warnings when the user changes a mapping.
  - Recognized CSV and Excel layouts use existing aliases. Unrecognized or competing fields require an explicit header and mapping. Changes recalculate normalized rows, counts, balance reconciliation and preview totals. `test_manual_mapping_and_correction_across_date_boundary` covers CSV, XLS and XLSX; `test_recognized_but_competing_columns_require_mapping` exercises ambiguous recognized headers and prevents direct analysis from bypassing review.
- [x] **P2.3** Identify flagged transactions by source file and record, sheet and row, or PDF page and position. Allow individual corrections or explicit skips without changing the original. Revalidate before applying date filters. List skipped entries in the report.
  - Each candidate has a stable source file/table/physical row identity. The upload review supports date, description, signed amount and optional running balance corrections, explicit skips and restoration of the original. The report retains the reviewed counts and skipped entry list. Tests include the 250-candidate example, mixed date/running-balance correction, invalid edits and date-boundary corrections. PDF source positions will be exercised when Phase 4 introduces the PDF importer.
- [x] **P2.4** Remove confirmed copies using reliable account and transaction evidence. Compare matching references, direction and amount. Preserve genuine repeated purchases and both sides of transfers. Ask the user about uncertain matches. Never discard a file solely because its name and size match another.
  - Implemented the overlap evidence rules in [ADR-006](docs/adr.md#adr-006--evidence-based-overlap-removal). The picker accepts same-name/same-size files. `test_import_confirmed_overlap_preserves_repeat_and_transfer` and `test_uncertain_overlap_user_decision_same_names_and_sizes` verify these rules; the merge regression preserves rows with unresolved overlap evidence.
- [x] **P2.5** Show how imported, corrected, skipped, filtered and duplicate rows lead to the final count. A corrected row counts once. Confirm the exact reviewed revision through `POST /analyze`. Reject stale confirmations and explain when another upload is needed.
  - Preview and report show the row accounting equation, with deduplication and date filtering after corrections. Confirmation uses the preview ID and revision only. The routes return HTTP 409 for stale revisions and HTTP 410 for cleared or expired previews. Invalid edits leave the revision intact, and confirmation failure leaves the preview available for retry. Tests cover stale edits and confirmations, invalid mapping/correction submissions and report-generation failure.
- [x] **P2.6** Clear previews on cancellation, successful confirmation, idle expiry or server restart. Keep successful files available when one file needs correction or removal.
  - Implemented preview expiry, cleanup and partial failure recovery as documented in [ADR-005](docs/adr.md#adr-005--revisioned-memory-backed-import-review). Tests exercise cancellation, expiry, capacity, partial failure recovery and startup/shutdown; no intermediate session or report is created.
- [x] **P2.7 Verify** that 247 valid rows plus two corrections and one skip from 250 candidates produce 249 included rows before other exclusions. Two genuine ₹250 purchases plus one overlapping copy must produce ₹500. Test a correction across a date boundary and a stale preview.
  - The 250-candidate end-to-end test produced 247 imported, two corrected, one skipped and 249 included, with ₹316.75 total debits and the skipped entry listed in the actual HTML report. The overlapping-copy regression retained both ₹250 purchases for ₹500. The manual mapping tests exercised date-boundary corrections in CSV, XLS and XLSX, and stale confirmations returned HTTP 409.
  - Rechecked all six local Axis and SBI statements through the new memory-backed preview. Axis CSV retained 527 and 127 rows, Axis XLS retained 528 and 127, and SBI XLSX retained 239 and 75. All six were confirmable with reconciled balances. Original statements and identifying values remained local.
  - Verified the browser upload, row correction, explicit skip, overlap selection and confirmation workflow using two synthetic files on an isolated localhost server. The rendered report showed four candidates, one correction, one skip, one excluded copy and two included transactions, with ₹1,000 credits, ₹250 debits and ₹750 net movement. All four charts rendered; temporary test artifacts were removed.
  - Final verification on Python 3.14.2: **267 pytest tests passed** (15 additional cases over Phase 1B), Ruff passed, mypy passed, JavaScript syntax checks passed, and the Git diff whitespace check passed. The existing pre-commit hook remains installed.
  - Follow-up footer validation: the short native Axis CSV contains 127 transactions on lines 20–146 and a non-transaction footer on lines 148–186. An unclosed quote begins at line 166. The preview and report now identify the full footer range for CSV, XLS and XLSX, while the CSV warning identifies the malformed record that consumed lines 166–186. The longer Axis CSV has the same layout and a footer at lines 548–586. Both native Axis XLS and both native SBI XLSX footers are now reported with worksheet row ranges and no parser warnings. All six native files were independently compared against source transaction dates, signed amounts and balances, confirmed through the HTTP preview and analysis workflow, and checked in the generated report.
  - A malformed CSV note now resumes reading at a subsequent transaction-shaped record even if its date is invalid. Excel worksheets containing only invalid candidates stay selected for review and cannot be silently omitted during direct analysis. Added regressions for CSV/Excel footer ranges, malformed quote recovery and all-invalid XLS/XLSX worksheets. Follow-up verification: **273 pytest tests passed**, Ruff and mypy passed.
  - Browser follow-up on an isolated localhost server: uploaded and confirmed all six native statements individually using the actual file picker and review page. All previews displayed the correct transaction counts and reconciled balances, and all generated reports included the correct footer ranges and rendered four charts. The short and long Axis CSV footer ranges were 148–186 and 548–586, with malformed quoting reported from lines 166 and 566 respectively. Both Axis XLS and SBI XLSX pairs showed their worksheet footer ranges without warnings. A separate synthetic XLSX with an invalid-only sheet stayed selected and blocked confirmation until the date was corrected; its report included both transactions, the footer and the expected ₹750 net movement. Browser test sessions and reports were removed.

## Phase 3. Standard and private modes

Related decisions — [ADR-007](docs/adr.md#adr-007--standard-and-private-analysis-lifecycles).

Choose the mode before upload. Separate rendering HTML in [report_builder.py](app/report_builder.py) from writing it to disk.

| Behaviour | Standard by default | Private |
| --- | --- | --- |
| Unfinished review | Memory only | Memory only |
| Confirmed analysis | Local report, session and recent history | Temporary analysis in memory |
| Category corrections | Remember specific rules for future imports | Current analysis only |
| Register an account from an import | Optional | No saved registration |
| Save a PDF password | Never | Never |
| Download a report explicitly | Yes | Yes |

- [x] **P3.1** Explain the mode before processing. Warn that the original PDF password does not protect report data or downloaded copies. Never log statement contents, credentials or sensitive parser errors.
  - The upload page offers Standard by default and Private before any import, explains local retention, rule corrections, temporary reviews and downloaded copies, and includes the PDF-password warning for Phase 4. The preview fixes and displays the selected mode through confirmation. Statement-processing exceptions are handled with local error responses and generic unexpected-error messages, and Excel reader diagnostics and rule-loading errors no longer expose raw data in logs. Removed external font requests from app pages.
- [x] **P3.2** Keep standard report history, reopening and manual deletion. Expose configurable retention in Settings, starting from the existing 180-day setting. Respect expiry during normal use and startup. Delete only app-owned artifacts.
  - Implemented local retention and cleanup according to [ADR-007](docs/adr.md#adr-007--standard-and-private-analysis-lifecycles). At this phase, Standard corrections could optionally remember exact descriptions with transaction direction; Phase 6 refined this behavior ([ADR-011](docs/adr.md#adr-011--ordered-direction-scoped-merchant-rules-and-individual-corrections)). Tests: `test_retention_settings_apply_to_live_reports_and_startup`, `test_standard_remember_rules_matches_exact_description_and_direction` and the existing history, report refresh and retention tests.
- [x] **P3.3** Serve private reports and edits from memory with browser caching disabled. Support explicit exit and idle expiry. Leave no report, session, recent entry, automatic rule or account registration after a private analysis.
  - Implemented in-memory Private sessions, no-store responses, explicit exit and downloads as documented in [ADR-007](docs/adr.md#adr-007--standard-and-private-analysis-lifecycles). Account registration was scheduled for Phase 5. Tests: `test_private_review_edit_exit_and_expiry_leave_rules_and_standard_intact`, `test_private_capacity_and_idle_access`, `test_private_mode_cannot_be_changed_during_confirmation_and_cancel_clears_preview` and `test_failed_private_confirmation_does_not_persist_and_can_retry`.
- [x] **P3.4** Clean temporary uploads after success, rejection, cancellation and failure. Check temporary files used by larger uploads and recovery after interruption. Exclude local rules and account settings from version control without overwriting user files.
  - Both import paths now parse directly from bounded memory. Multipart files stay in memory within the existing total request limit and are closed on completion, rejection, or interrupted parsing. Startup removes only legacy app-named uploads. Git ignores local JSON settings and rules under `data/`; remove the formerly tracked rules file from the Git index using `git rm --cached -- data/rules.json`, preserving the working copy. Tests: `test_large_upload_never_rolls_to_disk_even_when_rejected`, `test_incomplete_multipart_closes_memory_upload`, and the isolated restart, cleanup and cancellation tests.
- [x] **P3.5 Verify** identical totals in both modes. Test restart, expiry, deletion, retention changes, edits and explicit downloads in isolated folders. Confirm ended private sessions cannot be reopened and that existing rules and reports survive unrelated cleanup.
  - `test_private_and_standard_reports_have_equal_totals_and_explicit_downloads` verifies ₹60,000.25 income, ₹1,250.15 expenses and ₹58,750.10 net in both rendered reports and their standalone HTML exports. Isolated HTTP tests confirm private edit, exit, expiry and restart behavior, preserved standard history and rules, retention changes, explicit deletion, invalid modes, and large-upload cleanup over success and failure. Existing CSV, XLS and XLSX regressions pass.
  - Final verification on Python 3.14.2: **285 pytest tests passed** (12 additional cases over the Phase 2 follow-up baseline), Ruff and mypy passed, JavaScript syntax validation passed for the three app pages and rendered standard, private and downloaded reports. The private timeout measures requests to the server for the session; a downloaded copy persists at its chosen destination.
  - Real-browser verification passed using the ChatGPT in-app browser and Microsoft Edge on an isolated local server with invented CSV, XLS and XLSX statements. Exercised mode selection, preview and confirmation, chart rendering, the same paise-accurate totals in both modes, Standard review and remembered-rule reuse, Private review and subsequent import without remembered corrections, explicit exit and reopening rejection, recent history, persisted retention settings, invalid-file rejection and preview cancellation. Verified Private loss on server restart and idle expiry with a shortened eight-second test-only timeout, Standard reopening after restart, expiry after reducing retention, and manual deletion of the remaining report. Downloaded and checked HTML and CSV in both modes. Edge rendered a three-page PDF print preview with charts and transaction totals and saved a valid PDF through Microsoft Print to PDF. No raw upload, report or session artifacts remained after the tested deletions, and the saved rule survived. Browser verification is now required for each new feature or sub-phase in `AGENTS.md`.

## Phase 4. Text PDF imports

Related decisions — [ADR-008](docs/adr.md#adr-008--local-text-pdf-extraction-and-password-handling).

Reuse the [Excel and CSV import flow](#phase-1a-excel-imports-for-indian-banks). Scanned documents requiring OCR remain outside this release.

- [x] **P4.4** Evaluate a local PDF reader using the criteria in P4.1 and check password support. Extend file validation and limits to PDFs. Extract selectable text across pages, preserve source positions and handle repeated headers, footers, split descriptions and page breaks. Flag missing or ambiguous rows. Explain how to provide another export if the PDF is image-only.
  - Baseline on Python 3.14.2 was 285 passing tests. Selected and tested pdfplumber 0.11.11 with pdfminer.six 20260107. The library evaluation, security considerations, worker design and extraction limits are recorded in [ADR-008](docs/adr.md#adr-008--local-text-pdf-extraction-and-password-handling).
  - The case-insensitive upload picker, drag-and-drop, preview, direct analysis and individual replacement routes support `.pdf`. Coordinate-based column detection shares the existing aliases, normalization, candidate accounting and balance reconciliation. Repeated headers and recognizable summary rows are handled across pages, including wrapped descriptions. Physical PDF page and line ranges appear in preview samples, corrections, warnings and skipped entries. Mislabeled, truncated, inconsistent-page-count, unreadable and image-dominated pages reject the entire affected file; uncertain records block confirmation until reviewed. Unsupported layouts and scans direct users to a selectable-text, CSV or Excel bank export.
  - In-app Codex browser verification on an isolated local server imported a two-page invented PDF with a repeated header and description split across pages. It displayed the three correct candidates and reconciled balances, then generated the report with four inline charts. An undated transaction on page 2 blocked confirmation, showed the physical location, accepted a date correction and produced the correct report. Image-only and mixed text/scan PDFs were rejected with actionable messages. All affected PDF browser checks were repeated after the worker and page-count validation were added.
- [x] **P4.5** Prompt only for locked files. Unlock locally, discard the password after extraction and avoid saving decrypted copies. Retry or remove just the affected file. Never request the password again when confirming a valid preview.
  - Implemented the password prompt, local extraction, retry and cleanup lifecycle documented in [ADR-008](docs/adr.md#adr-008--local-text-pdf-extraction-and-password-handling).
  - In the in-app Codex browser a mixed preview showed a password control only for the locked PDF. An incorrect password produced an actionable error, left confirmation disabled and preserved the other uploaded statements. The correct password unlocked that file, and the final report was generated without another password prompt after resolving the other review items. API tests also cover replacement by a locked file, retry, stored-session inspection and absence of original/decrypted upload artifacts. Synthetic password testing used 128-bit RC4 encryption; the reader also supports AES, but native bank AES examples were unavailable.
- [x] **P4.6 Verify** equal dates, signs, counts and totals for equivalent CSV, XLS, XLSX, text PDF and protected PDF examples. Test a mixed upload, sheet deselection, wrong password followed by retry, corrupt files and an unsupported scan. Never present partial results as complete.
  - In-app Codex browser parity verified the same three transactions dated 1–6 January 2024 in CSV, XLS, XLSX, unprotected and protected PDFs: credit ₹1,000.25, debits ₹125.25 and net ₹875.00. All descriptions and signed amounts matched, including the cross-page description. In a mixed PDF/Excel/CSV upload, sheet deselection, password retry and removal of corrupt and scanned PDFs yielded five transactions, credits ₹1,050.50 and debits ₹145.35, as shown in the generated report. HTML and CSV download controls returned files; the downloaded CSV contained the five expected ISO dates and signed two-decimal amounts. The print-to-PDF control was exercised in the in-app browser, which did not expose a saved print artifact. Browser console checks reported no errors or warnings. Final browser verification used synthetic statements and isolated app state.
  - Final verification on Python 3.14.2: **296 pytest tests passed** (11 added over Phase 3), Ruff and mypy passed, and Git diff whitespace validation passed. The existing pre-commit hook remains installed. PDF layouts with unsupported or changing column headers require another export, OCR remains out of scope, and native bank PDF layouts have yet to be verified against real samples.
  - Native Axis Bank follow-up: a local five-page PDF initially yielded 230 candidates and 133 unresolved rows because descriptions began above the vertically centered date/amount cells. The importer now prefers a recognized ruled table's physical cells and row boundaries, matches continuation tables by column borders even without repeated headers, and handles merged opening, total and closing rows. Wrapped descriptions retain their physical line ranges. Potential transactions outside the table and missing dates still block confirmation.
  - Verified the native statement locally against all 127 original table rows, including their dates, descriptions, signed amounts and balances. Both debit and credit totals matched the bank's printed totals, and all 127 running-balance transitions reconciled. The private preview in the in-app browser showed 127 imported, zero unresolved, and an enabled confirmation control. The preview was canceled without creating a saved report. Synthetic browser checks included a completed ruled-table report and HTML/CSV downloads, a genuinely missing date and its correction, rejection of a possible transaction outside the table, and the existing unruled layout. Browser console checks reported no errors or warnings. Final follow-up verification: **299 pytest tests passed**, Ruff, mypy and Git diff whitespace checks passed. Other native bank PDF layouts remain to be verified.

## Phase 5. Accounts, transfers and refunds

Related decisions — [ADR-009](docs/adr.md#adr-009--explicit-ownership-and-internal-transfers), [ADR-010](docs/adr.md#adr-010--separate-cash-flow-and-financial-treatment).

This phase covers the previous item 4.4. Use one set of confirmed transactions for two summaries.

- [x] **P5.1** Allow optional local account registration with nickname, bank and masked number. Let users edit or remove registrations independently of report deletion and rule resets. Allow analysis without registration.
  - Implemented optional account registration and explicit ownership assignment as documented in [ADR-009](docs/adr.md#adr-009--explicit-ownership-and-internal-transfers). In the isolated in-app browser, created two accounts sharing a masked suffix, rejected a full number, edited and removed registrations, reopened a saved report after removal, and generated unassigned analyses. API coverage: `test_phase5_account_registration_independent_of_rules_and_history`.
- [x] **P5.2** Detect internal transfers between known owned accounts using references, opposite directions and matching amounts. Ask about uncertain matches. An amount or masked suffix alone cannot establish ownership. Allow users to mark or undo a transfer even with one account imported.
  - Implemented the transfer matching and reversible treatment rules documented in [ADR-009](docs/adr.md#adr-009--explicit-ownership-and-internal-transfers). In the browser, tested a reference match between HDFC and SBI, rejected an unrelated equal-amount receipt, selected two entries from a three-entry repeated-reference group, and marked and undid a one-sided transfer in Private mode. Automated coverage: `test_phase5_registered_reference_transfer_and_date_selection`, `test_phase5_uncertain_transfer_and_reversible_private_treatment`, and `test_phase5_repeated_reference_is_uncertain_across_posting_dates`.
- [x] **P5.3** Keep both sides of a transfer in the transaction list. Show all included credits and debits by account and in total in the cash flow summary. Count only entries present in the selection.
  - Implemented per-account, total and monthly cash flow according to [ADR-010](docs/adr.md#adr-010--separate-cash-flow-and-financial-treatment). Browser results for the roadmap example with both accounts: ₹70,000 in, ₹30,000 out, ₹40,000 net cash flow and ₹40,000 savings. With HDFC only (manually marked, and separately with the SBI side outside the date filter): ₹60,000 in, ₹30,000 out, ₹30,000 net cash flow and ₹40,000 savings. Both transfer entries remain visible when included.
- [x] **P5.4** Exclude internal transfers from financial income and expenses. Show gross expenses, refunds and net expenses separately. Apply refunds and reversals on receipt, preserve the original purchase and allow correction of uncertain classifications.
  - Implemented editable financial treatment and refund categorization according to [ADR-010](docs/adr.md#adr-010--separate-cash-flow-and-financial-treatment). Browser results: January ₹2,000 purchase, February ₹500 refund, zero income, ₹2,000 gross expense, ₹500 refund and ₹1,500 net expense. Tested restoring the refund to income, reverting it and assigning another expense category. Automated coverage: `test_phase5_refund_category_correction` and the updated signed-amount parser test.
- [x] **P5.5** Calculate savings as income less net expenses. Calculate the savings rate when income is positive. Handle zero income, months containing only transfers and refunds greater than purchases. Keep charts consistent with signed values.
  - Implemented financial metrics and chart semantics according to [ADR-010](docs/adr.md#adr-010--separate-cash-flow-and-financial-treatment). Browser checks covered 66.7% savings with positive income, a transfer-only selection (₹10,000 cash in and out, zero income, net expense and savings), and refund-only February/March (₹800 receipts, ₹−800 net expense, ₹800 savings). An isolated single-day ₹500 refund displayed a marker on the negative chart axis. Automated coverage: `test_phase5_transfer_only_month_and_refunds_exceed_purchases` and the zero-income savings-rate test.
- [x] **P5.6 Verify** the examples below in monthly summaries, category breakdowns, transaction details and exports. Test partial refunds, missing purchase history and transfers with just one side present.
  - Both roadmap examples matched in monthly summaries, category breakdowns and transaction details. Synthetic fixtures exercised optional registration, partial refunds, missing purchase history, repeated references, private correction and exit, and date-filtered and manually confirmed one-sided transfers. In-app browser downloads contained signed two-decimal amounts, account labels and treatment in the filtered transfer CSV and refund-only CSV, and the standalone HTML retained inline Plotly and all report sections. Microsoft Edge print verification exposed clipped monthly columns on A4; separated monthly financial and cash flow tables and tightened print cell spacing. Reran the browser workflow and saved a three-page PDF with Microsoft Print to PDF; inspected rendered pages containing the financial and cash flow summaries, charts, category totals and all three transaction rows. No browser console errors or warnings were observed during the successful checks. All tests used invented data and isolated server directories.
  - Final verification on Python 3.14.2: **305 pytest tests passed** (six added over Phase 4), Ruff and mypy passed, and Git diff whitespace validation passed. The existing pre-commit hook remains installed.

With ₹60,000 salary and ₹20,000 purchases in HDFC, the user transfers ₹10,000 to their own SBI account.

| Included accounts | Cash in | Cash out | Net cash flow | Financial savings |
| --- | ---: | ---: | ---: | ---: |
| HDFC and SBI | ₹70,000 | ₹30,000 | ₹40,000 | ₹40,000 |
| HDFC only, transfer confirmed | ₹60,000 | ₹30,000 | ₹30,000 | ₹40,000 |

A ₹2,000 purchase in January and a ₹500 refund in February give ₹2,000 and −₹500 net expenses respectively.
The two-month view shows ₹2,000 gross expenses, ₹500 refunds and ₹1,500 net expenses. The refund adds no income.

## Phase 6. Dashboard and application redesign

Related decisions — [ADR-001](docs/adr.md#adr-001--local-deterministic-application-architecture), [ADR-011](docs/adr.md#adr-011--ordered-direction-scoped-merchant-rules-and-individual-corrections), [ADR-012](docs/adr.md#adr-012--offline-and-filtered-report-exports).

Preserve the existing [HTML pages](app/templates/), browser API calls, Jinja2 report rendering and inline Plotly charts.
The earlier item 3.4 now uses automatic rules in standard mode and temporary corrections in private mode.

- [x] **P6.1** Give upload, preview, transaction review, reports, accounts and settings consistent navigation and responsive layouts. Make errors actionable and provide a clear way back without losing confirmed work.
- [x] **P6.2** Open each analysis on a dashboard with financial and cash flow summaries, selected accounts, dates and spending insights. Preserve monthly and daily views, category totals, merchants and UPI breakdowns. Select a figure to inspect the transactions behind it.
- [x] **P6.3** Preserve search, chronological sorting, date and category filters. Separate money direction from treatment as income, purchase, transfer or refund. Display signed amounts to the paise. Explain empty results and allow clearing filters.
- [x] **P6.4** Let users correct any individual category in the local app, including existing matches. Update totals and return to the same filters and position. Leave other current rows unchanged and retain validation and HTML escaping.
- [x] **P6.5** In standard mode, remember a specific merchant and payment direction for future imports. Show the new rule with undo, edit and delete actions. If only a generic token such as UPI is available, keep the correction and request a more specific match. Avoid saving full descriptions or personal identifiers.
- [x] **P6.6** Preserve first-match priority across built-in and saved rules, the API and Settings. Show conflicts with existing rules. Test literal, case-sensitive, regex and case-sensitive regex patterns with credit, debit and both scopes. Preserve unsaved edits on validation errors.
- [x] **P6.7** Keep filtered CSV export safe for spreadsheets. Retain full-report printing to PDF and offline HTML with inline charts. Label the selection each export covers. Make clear which editing actions require the running app.
- [x] **P6.8 Verify** that selecting ₹20,000 net expenses reveals ₹20,500 in purchases and a ₹500 refund. Check that a Swiggy debit correction affects one current row and future matching debits only. Test a refund, a rule conflict, private mode, keyboard use, narrow screens, printing and offline viewing.

### Phase 6 verification record

Verified on 20 December 2026 in Microsoft Edge through Playwright against the running FastAPI app. Used synthetic statements and separate upload, session, report and settings directories. Checks used the real report generator.

- **P6.1** Tested the shared navigation at desktop width and 375 px. Recovered from an invalid masked account number, registered and edited an account, assigned it during preview, canceled and restarted an import, skipped an invalid amount, checked the skipped row on the dashboard and reopened a recent report. Confirmed the review route uses `review.html`.
- **P6.2–P6.3** Checked a one-month report and a 156-row year across eleven purchase categories. Inspected monthly and category bars, the remaining purchase categories and the peak spending date. Checked wrapped labels, mobile layout, search, date ordering, direction and treatment together, empty results and clearing filters. Used Enter on net expenses to reveal five purchases totaling ₹20,500.00 and a ₹500.00 refund, giving ₹20,000.00.
- **P6.4–P6.5** Changed one of two Swiggy debits while filtered and sorted. Checked the other row, updated dashboard, rule feedback, edit, undo and delete controls. A later import with a different reference matched the debit only. Confirmed that a remembered debit no longer changes a later credit refund through fallback categorization. Edited a refund separately. A generic UPI correction stayed on its row and prompted for a specific merchant. Tested private category edits, bulk review, transfer treatment, recalculated expenses, explicit exit and absence from history.
- **P6.6** Confirmed rule ordering and conflict messages in Settings. Checked literal, case-sensitive literal, regex and case-sensitive regex examples with both directions. An invalid regex left the draft editable and a corrected save succeeded. Automated tests cover all four syntaxes across credit, debit and both scopes. Conflict warnings use examples and identical patterns, with a draft payment check for more complex overlaps.
- **P6.7** Downloaded a one-row filtered CSV and verified formula escaping and a signed two-decimal amount. The PDF control prepared four chart images before the intercepted print call. Edge print emulation produced a four-page PDF containing all seven transactions while the screen retained its one-row filter. Opened the downloaded HTML from disk with networking disabled and verified interactive charts, drill-downs and absence of editing controls.
- **Settings layout follow-up** Verified in Edge at 1354, 375 and 320 px. The retention heading, description, label and input share a left edge. The save button wraps at 320 px. Rule expansion and direction selection worked without horizontal page overflow or script errors. No changes were saved.
- **Rule column alignment follow-up** Verified all 12 rows in the in-app browser at the default desktop viewport and 320 px. Rule numbers, category inputs, direction selectors and pattern counts had matching column positions and widths, including singular and double-digit labels. Both expansion buttons worked, with no horizontal overflow at 320 px or console errors or warnings. No rule changes were saved.
- **P6.8** All 321 pytest tests passed, including `test_dashboard_edit_preserves_row_identity_and_does_not_reclassify_peers`, `test_generic_review_does_not_save_narrations` and `test_settings_check_uses_categorizer_order_and_syntax`. Ruff and mypy passed. Browser logs showed the expected HTTP 400 responses for the two deliberate validation failures. No unexpected application console errors or external requests were observed.

## Phase 7. Compatibility and release checks

- [ ] **P7.1** Complete the [bank coverage record](#bank-coverage). Report how many documented layouts passed, which required manual mapping and which remain unverified. Record unsupported cases and known limitations.
- [ ] **P7.2** Exercise the real FastAPI and browser flow with isolated synthetic data, including overlapping files, corrections, report generation, reviews, exports, reopening and deletion. Verify actual rendered reports without replacing report generation with a test stub.
- [ ] **P7.3** Check compatibility with prior session files and existing local rules. Handle missing new fields gracefully. Confirm local operation without external requests for transaction processing or report viewing.
- [ ] **P7.4** Refresh [README.md](README.md) and project guidance (previous 3.5). Document Python, `uv`, localhost startup, upload limits, bank formats, privacy, rule syntax, report semantics and recovery from common errors. Verify all sample paths and commands.
- [ ] **P7.5** Write a bank-format contribution guide (previous 5.2). Show where to add aliases, how to create synthetic fixtures, how to specify expected results and how to run the checks without sharing real financial records.
- [ ] **P7.6 Verify** a clean local setup through first report and an upgrade with existing history. Record the results of automated and browser checks. Resolve silent row loss, incorrect totals and private data persistence before release.
- [ ] **P7.7** Simplify startup and the README, add a consistent favicon, and include a synthetic application screenshot. Verify the launcher and application pages, including an offline report, in a real browser. See [ADR-013](docs/adr.md#adr-013--local-application-launcher).
  - Implemented the localhost launcher, embedded SVG favicon and shorter README. On 21 December 2026, **321 pytest tests passed**; Ruff and mypy passed. In the user's running app, verified the import screen, Standard/Private selection, Settings navigation and embedded favicons, with no browser errors or warnings. Captured the import screenshot without recent reports. Full isolated browser verification of the launcher, synthetic report and offline report remains outstanding: the in-app browser could not reach the isolated localhost server, local-file access was blocked by browser policy, and the Playwright CLI could not be installed because network access was unavailable.

### Bank coverage

Use the [Phase 1A Excel verification record](#excel-verification-record) for all eight initial banks. Add other Indian banks and export layouts as evidence becomes available.
Use public documentation and invented transactions alongside local sample checks. Track each bank, download channel, format and layout separately.

| Evidence | What it establishes |
| --- | --- |
| Unverified | The layout has no passing end-to-end example. Bank documentation alone belongs here. |
| Tested with synthetic data | An invented example matches independent expectations through preview and dashboard. |
| Verified on an anonymized export | A representative, anonymized bank export has also been checked locally. Keep the export out of Git. |

For each layout record the source, assumptions, fixture and test names, expected dates, counts, signs, balances, totals, warnings and manual steps.
Do not infer support for an entire bank or a percentage of customer statements from synthetic tests.

The [existing CSV fixtures](tests/fixtures/README.md) are synthetic parser examples.
[ICICI Bank's statement guide](https://www.icici.bank.in/personal-banking/accounts/savings-account/statements) describes Excel and PDF downloads.
[Axis Bank's narration guide](https://application.axis.bank.in/webforms/axis-support/sub-issues/Bank-SB-statement-3.aspx) provides examples for categorization tests.
Neither source establishes all file layouts or proves import accuracy.

### Checks for every change

Use the existing Python 3.14+ environment. Install hooks with `uv run pre-commit install`.
Run the full suite after each code change. Run Ruff and mypy before committing.

```powershell
.\.venv\Scripts\pytest.exe
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe
```

For local browser checks, run `uvicorn app.fast_api:app --reload --host 127.0.0.1 --port 8000`.
Use isolated upload, session, report and settings directories for tests. Cover success, failure and recovery.

## Later backlog

These items retain their original IDs. They can be scheduled separately after the reliability and redesign work.

- [ ] **4.1 Spending comparisons.** Compare months or selected periods for income, spending, savings and categories. Flag incomplete periods, handle missing categories and zero denominators, and link changes to transactions.
- [ ] **4.2 Recurring payments and subscriptions.** Show likely merchant, cadence and next date as estimates. Test weekly, monthly, irregular and one-off examples. Let users inspect the underlying transactions.
- [ ] **4.3 Monthly category budgets.** Store local, editable budgets with reset support. Show actual, remaining and overspent amounts even for empty categories. Keep budget values out of transaction totals.
- [ ] **4.5 Merchant grouping.** Let users group name variations while preserving original descriptions. Persist mappings locally, provide drill-down and restore the original groups on removal.
- [ ] **5.1 Rule backup and restore.** Round-trip ordered rules between installations as versioned JSON. Validate before replacement, preserve working rules after errors and keep reset available.
- [ ] **5.3 Open-source readiness.** Publish contribution, setup, testing, pull request and private vulnerability reporting guidance. Reconcile the README's MIT declaration with the repository license file.
- [ ] **5.4 OFX evaluation.** Document use cases, sample availability, maintenance, privacy and dependency risks. Record a decision and require fixtures and regression tests before claiming support. Excel is the first priority in Phase 1A.

## Development maintenance

- [x] **M3 Organize page assets.** Keep CSS and JavaScript in separate folders while preserving embedded page behavior and offline reports ([ADR-001](docs/adr.md#adr-001--local-deterministic-application-architecture)). Preview, settings, shared and report assets have been moved and their loaders updated. Verification: 326 pytest tests passed after the moves, including page asset embedding and offline Plotly coverage; `uv lock --check --offline` passed. A synthetic private preview, settings conflict check and generated report were exercised in the browser with no console errors; the HTML download succeeded. The user confirmed the downloaded report looked good after the offline viewing check.

- [x] **M2 Import and settings readability.** Present preview totals, detected columns and balance reconciliation as labeled figures; simplify row accounting and improve sample table separation. Separate rule conflicts into readable list items. Verification: 326 pytest tests and `uv lock --check --offline` passed after the asset changes. Browser checks covered synthetic private CSV preview, row breakdown, mapping controls, date filtering, invalid date feedback, cancellation, settings conflict results, narrow preview and settings layouts, and a generated private report; no console errors.

- [x] **M1 Version bump enforcement.** The local pre-commit hook compares staged changes under `app/` and `main.py` with `HEAD`, requires a higher project version, and checks that staged `uv.lock` matches. Documentation and test-only changes do not trigger a bump. The hook requires installation per clone and can be bypassed. Verification: **324 pytest tests passed**, including temporary-Git-index regressions for missing and unstaged bumps, mismatched lockfiles, decreases and deletions; pre-commit `--all-files`, Ruff and mypy passed. No application browser workflow changed.

## Completed baseline

These checks preserve the previous roadmap's recorded progress. Commit references identify the original changes.
The new phases test and extend that baseline.

- [x] **1.1** Serve the transaction review template, fill placeholders and regenerate reports after edits (`1f95110`).
- [x] **1.2** Validate CSV uploads and date ranges and clean up temporary files on failure (`1f95110`).
- [x] **1.3** Escape review values and validate transaction indexes and active categories (`3941929`).
- [x] **1.4** Test FastAPI uploads, reports, sessions, reviews and rule routes with isolated paths (`5a60047`).
- [x] **1.5** Link reports back to the home page (`b41355e`).
- [x] **1.6** List recent sessions with links and deletion controls (`b41355e`).
- [x] **2.1** Document localhost startup and network exposure (`c78534d`).
- [x] **2.2** Configure limits for file count, individual file size and total request size (`c78534d`).
- [x] **2.3** Clean expired local sessions and reports at startup using configurable retention (`3e16459`).
- [x] **2.4** Validate rules and display actionable pattern errors before saving (`3e16459`).
- [x] **2.5** Add synthetic Indian bank CSV examples, expected results and provenance notes (`227e43c`).
- [x] **3.1** Preview detected CSV columns, dates, counts, sample rows and warnings (`ff30854`).
- [x] **3.2** Filter and sort the report transaction table (`5e0d3ee`).
- [x] **3.3** Export filtered transactions as CSV and print reports to PDF (`f22ce86`).

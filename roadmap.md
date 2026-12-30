# KaasLens implementation roadmap

**Next priority — [Phase 10. Spending comparisons](#phase-10-spending-comparisons).**
Users will upload all relevant statements together, compare two calendar months and inspect the transactions behind each change.

[Phase 11. Merchant grouping](#phase-11-merchant-grouping) follows Phase 10. Users will see one spending total per merchant while retaining original bank descriptions.

[Phase 12. Recurring payments and subscriptions](#phase-12-recurring-payments-and-subscriptions) uses those merchant names and statement coverage to help users identify regular charges and estimate when they may recur.

[Phase 13. Retrospective category budgets](#phase-13-retrospective-category-budgets) compares one report's spending with current limits in Settings. Users can review past statements without keeping a budget history.

[Phase 14. Rule backup and restore](#phase-14-rule-backup-and-restore) lets users move selected preferences between installations and preview what a restore will replace.

[Phase 15. Open-source readiness and public launch](#phase-15-open-source-readiness-and-public-launch) prepares the public GitHub repository and the first desktop downloads for Windows, macOS and Linux.

[Phase 16. Flexible reporting cycles](#phase-16-flexible-reporting-cycles) lets users switch a generated report between calendar months, budget months and payday cycles.

Phases 1A–8 are complete. [Phase 8](#phase-8-resumable-imports-and-reports) added resumable statement reviews and a dedicated Reports page. Verification records appear below.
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
| [8. Resumable imports and reports](#phase-8-resumable-imports-and-reports) | Resume temporary statement reviews and browse saved reports | 2, 3, 5 and 6 |
| [9. PDF processing](#phase-9-pdf-processing) | Import digital bank PDFs and export readable reports | 4 and 8 |
| [10. Spending comparisons](#phase-10-spending-comparisons) | Compare two calendar months within one report | 2, 3, 5, 6 and 7 |
| [11. Merchant grouping](#phase-11-merchant-grouping) | Group merchant names, inspect spending by category and refresh saved reports on request | 3, 5 and 6, with Phase 10 regression checks |
| [12. Recurring payments and subscriptions](#phase-12-recurring-payments-and-subscriptions) | Review fixed charges, track variable bills and inspect estimated payment dates | 3, 5, 6, 10 and 11 |
| [13. Retrospective category budgets](#phase-13-retrospective-category-budgets) | Compare spending with limits | 10 |
| [14. Rule backup and restore](#phase-14-rule-backup-and-restore) | Move selected settings between installations | 11–13 |
| [15. Open-source readiness and public launch](#phase-15-open-source-readiness-and-public-launch) | Install a desktop release | 7 and 8 |
| [16. Flexible reporting cycles](#phase-16-flexible-reporting-cycles) | Match spending to the salary that funds it while retaining bank dates | 3, 5, 6 and 8, with Phase 9 export and Phase 10 comparison checks |

### Historical task IDs

Use the phase prefix shown in the task list for new references. For older commits and pull requests, match the task by subject before translating its ID. Some prefixes were reused when phases moved.

| Subject | Previous IDs | Current IDs |
| --- | --- | --- |
| Excel imports | P4.1–P4.3 | P1A.1–P1A.3 |
| CSV accuracy | P1.1–P1.7 | P1B.1–P1B.7 |
| Text PDF imports | P4.4–P4.6 | P4.1–P4.3 |
| Phases 10–16 | P9–P15 | P10–P16 respectively, with the same task suffix |

Phase 9 keeps P9A for digital imports and P9B for PDF exports. Phases 4 and 5 can proceed independently after Phase 3.
The application architecture is documented in [ADR-001](docs/adr.md#adr-001--local-deterministic-application-architecture).

## Phase 1A. Excel imports for Indian banks

Related decisions — [ADR-002](docs/adr.md#adr-002--bounded-excel-readers), [ADR-003](docs/adr.md#adr-003--shared-statement-normalization-and-layout-detection).

Build one importer that recognizes transaction layouts by their headers and values. A workbook from an unlisted bank should work when its columns can be identified.
Include all eight banks in the [initial coverage record](#excel-verification-record) during Phase 1A. Use the list to track test coverage.

The user has sample exports from Axis Bank and State Bank of India (SBI). Check those layouts locally when the files arrive.
Use public documentation and synthetic workbooks for other banks. Work on those layouts can proceed without additional user samples.
Keep original files and any generated reports local, outside Git. Commit only synthetic fixtures with invented values.

- [x] **P1A.1** Record the existing test results. Choose local readers for both modern `.xlsx` and legacy `.xls` files. Check Python 3.14 compatibility, licensing, maintenance, security and memory use. Manage dependencies with `uv`.
  - Baseline on Python 3.14.2: 170 passed, two pre-existing report test failures caused by case-sensitive HTML assertions (`test_is_valid_html`, `test_contains_kpi_values`). Corrected the assertions; the complete suite with the first synthetic workbook tests passed (180 tests).
  - Selected and tested openpyxl 3.1.5 and xlrd 2.0.2 on Python 3.14.2. Library evaluation, alternatives, resource limits and configuration are recorded in [ADR-002](docs/adr.md#adr-002--bounded-excel-readers).
- [x] **P1A.2** Accept both extensions case-insensitively in the file picker, drag-and-drop, `POST /preview` and `POST /analyze`. Inspect file contents, apply upload limits and explain damaged, mislabeled or unsupported files. Keep CSV and mixed uploads working.
  - `test_excel_mixed_preview_sheet_selection_and_real_report`, `test_reject_invalid_workbooks`, and the existing upload limit and cleanup tests exercise both formats, uppercase suffixes and mixed CSV/Excel uploads.
- [x] **P1A.3** Detect transaction sheets and header rows. Show sheet names, status and counts, preselect transaction sheets and honor user changes. Handle Excel dates, text dates, blank cells, formatted amounts and repeated totals. Preserve source sheet and row, reuse aliases in `app/const.py` and normalize to `date`, `description`, `amount` and `type`. Report uncertain dates or debit and credit direction before including them in totals.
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

Work in [parser.py](app/statements/parser.py), [const.py](app/const.py), [analyzer.py](app/analysis/analyzer.py) and the [existing tests](tests/).

- [x] **P1B.1** Compare CSV results with the baseline recorded in Phase 1A. Add a regression test using the first two rows of the [synthetic Axis example](tests/fixtures/axis_reversed_columns.csv). Repeat with descending dates and missing balances.
  - Phase 1A baseline reproduced: 206 tests passed. Both native Axis CSV files previously failed while parsing a header on line 19 and a malformed quoted footer. The two-row fixture now uses conventional CR/DR semantics in ascending and descending order, with and without balances. See `test_short_axis_fixture_preserves_directions` and `test_two_rows_can_detect_reversed_bank_labels`.
- [x] **P1B.2** Use consistent encoding and delimiter detection throughout parsing. Match headers case-insensitively, keep aliases in `app/const.py` and handle introductory text, repeated headers and trailing summaries.
  - CSV now uses a single detected delimiter and decoded text, with UTF-8 BOM, UTF-16 BOM, Windows-1252 and Latin-1 coverage. CSV and Excel share header aliases and row normalization in `app/statements/statement_rows.py`. `test_encoding_delimiter_and_case_insensitive_headers` covers 16 encoding/delimiter combinations; irregular-record and malformed-footer tests cover metadata and repeated headers.
- [x] **P1B.3** Read separate debit and credit columns, signed amounts, and amounts with a direction indicator. Check ambiguous directions against balances in statement order. Flag uncertainty before reporting a total.
  - Conventional DR/CR labels work without a balance; consistent contrary balance evidence can reverse both split columns, including two-row statements. Missing/unknown direction indicators can be resolved by an exact balance change. Contradictory or unresolved signs require review, withhold preview totals and block direct analysis before date filtering. Tests cover split, signed and indicator formats and unresolved directions in CSV and Excel.
- [x] **P1B.4** Handle day-first dates, ambiguous dates, Indian digit grouping, rupee symbols, parentheses and paise. Preserve precision through calculations, display and export. Sort using dates before formatting them.
  - Date and money normalization decisions are recorded in [ADR-003](docs/adr.md#adr-003--shared-statement-normalization-and-layout-detection) and [ADR-004](docs/adr.md#adr-004--signed-money-paise-precision-and-full-statement-reconciliation). `test_signed_amount_and_accounting_formats`, `test_month_first_evidence_applies_consistently_to_ambiguous_dates`, `test_mixed_date_conventions_warn_about_ambiguous_dates` and the analyzer and report tests cover these behaviors.
- [x] **P1B.5** Account for every candidate transaction. Capture its source position and all issues once. Distinguish malformed lines and missing values from metadata, opening balances and closing totals.
  - Candidate counts, file and physical row/line ranges, aggregated row issues and exclusion status are returned in the preview. Malformed quoted records are flagged and later recognizable records recovered; introductory content, blank lines, notes, repeated headers and balance/total rows are handled separately. `test_repeated_headers_multiline_records_and_row_accounting`, malformed quote and footer tests verify provenance and counts.
- [x] **P1B.6** Preserve `date`, `description`, `amount`, `type` and the later `category` field. Keep cash direction independent of category names. Test a salary credit assigned to a custom category.
  - Retained the normalized transaction and categorizer schema. The analyzer sums inflows and outflows by sign in integer paise; `test_cash_direction_independent_of_custom_categories` and the short Axis fixture tests confirm a custom-category salary still counts as income.
- [x] **P1B.7 Verify** that a ₹60,000 credit and ₹1,250 debit produce ₹58,750 net movement. If direction is unresolved, require review. Where balances exist, compare opening balance plus movements with closing balance before date filtering and explain discrepancies.
  - The short Axis regression verifies ₹60,000 credit, ₹1,250 debit and ₹58,750 net. `test_full_statement_reconciliation_before_date_filter` verifies the paise-level version (₹60,000.25 credit, ₹1,250.15 debit, ₹58,750.10 net) through preview, date filtering and rendered reports for CSV, XLS and XLSX. `test_preview_requires_direction_review_and_analyze_cannot_bypass_it`, `test_excel_uncertain_sheet_requires_review_until_deselected` and `test_reconciliation_discrepancy_is_reported_before_filter` verify the review gate and discrepancy reporting.
  - Independently checked each native local statement against source rows using decimal arithmetic, including transaction dates, signed amounts, running balances, opening plus movements versus closing, preview/API totals, saved sessions and generated HTML reports. Axis CSV: 527 and 127 transactions; Axis XLS: 528 and 127 transactions; SBI XLSX: 239 and 75 transactions. All six reconcile to the paise. The two CSV exports contain a malformed quoted explanatory footer, which is reported without losing candidate transactions. No native SBI CSV sample was supplied; its CSV layout remains covered by synthetic fixtures. Native validation artifacts were isolated and removed.
  - Verified JavaScript preview review gating, currency formatting, and CSV export of ISO dates and signed two-decimal amounts. Final verification on Python 3.14.2: **252 pytest tests passed** (46 additional cases over the Phase 1A baseline), Ruff passed, mypy passed, and the pre-commit hook remains installed. Full in-app transaction corrections and overlap reconciliation continue in Phase 2; until then, unresolved directions require source correction or deselecting the affected worksheet.

## Phase 2. Review and confirm transactions

Related decisions — [ADR-005](docs/adr.md#adr-005--revisioned-memory-backed-import-review), [ADR-006](docs/adr.md#adr-006--evidence-based-overlap-removal).

Extend [the upload page](app/templates/index.html), [FastAPI routes](app/fast_api.py) and the parser. Keep direct CSV analysis available for existing callers.

- [x] **P2.1** Parse uploads once. Return a temporary preview ID, revision, per-file counts, detected fields, sample rows and warnings from `POST /preview`. Keep source rows and pending edits in bounded local memory only.
  - Implemented the revisioned, memory-backed review in `app/statements/import_review.py`, described in [ADR-005](docs/adr.md#adr-005--revisioned-memory-backed-import-review). `test_import_review_250_candidates_and_rendered_skips`, `test_review_sheet_selection_uses_cached_workbook` and the preview capacity tests exercise the flow.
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

Choose the mode before upload. Separate rendering HTML in [report_builder.py](app/web/report_builder.py) from writing it to disk.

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

- [x] **P4.1** Evaluate a local PDF reader using the criteria in P1A.1 and check password support. Extend file validation and limits to PDFs. Extract selectable text across pages, preserve source positions and handle repeated headers, footers, split descriptions and page breaks. Flag missing or ambiguous rows. Explain how to provide another export if the PDF is image-only.
  - Baseline on Python 3.14.2 was 285 passing tests. Selected and tested pdfplumber 0.11.11 with pdfminer.six 20260107. The library evaluation, security considerations, worker design and extraction limits are recorded in [ADR-008](docs/adr.md#adr-008--local-text-pdf-extraction-and-password-handling).
  - The case-insensitive upload picker, drag-and-drop, preview, direct analysis and individual replacement routes support `.pdf`. Coordinate-based column detection shares the existing aliases, normalization, candidate accounting and balance reconciliation. Repeated headers and recognizable summary rows are handled across pages, including wrapped descriptions. Physical PDF page and line ranges appear in preview samples, corrections, warnings and skipped entries. Mislabeled, truncated, inconsistent-page-count, unreadable and image-dominated pages reject the entire affected file; uncertain records block confirmation until reviewed. Unsupported layouts and scans direct users to a selectable-text, CSV or Excel bank export.
  - In-app Codex browser verification on an isolated local server imported a two-page invented PDF with a repeated header and description split across pages. It displayed the three correct candidates and reconciled balances, then generated the report with four inline charts. An undated transaction on page 2 blocked confirmation, showed the physical location, accepted a date correction and produced the correct report. Image-only and mixed text/scan PDFs were rejected with actionable messages. All affected PDF browser checks were repeated after the worker and page-count validation were added.
- [x] **P4.2** Prompt only for locked files. Unlock locally, discard the password after extraction and avoid saving decrypted copies. Retry or remove just the affected file. Never request the password again when confirming a valid preview.
  - Implemented the password prompt, local extraction, retry and cleanup lifecycle documented in [ADR-008](docs/adr.md#adr-008--local-text-pdf-extraction-and-password-handling).
  - In the in-app Codex browser a mixed preview showed a password control only for the locked PDF. An incorrect password produced an actionable error, left confirmation disabled and preserved the other uploaded statements. The correct password unlocked that file, and the final report was generated without another password prompt after resolving the other review items. API tests also cover replacement by a locked file, retry, stored-session inspection and absence of original/decrypted upload artifacts. Synthetic password testing used 128-bit RC4 encryption; the reader also supports AES, but native bank AES examples were unavailable.
- [x] **P4.3 Verify** equal dates, signs, counts and totals for equivalent CSV, XLS, XLSX, text PDF and protected PDF examples. Test a mixed upload, sheet deselection, wrong password followed by retry, corrupt files and an unsupported scan. Never present partial results as complete.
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
- **P6.1 Settings rule and pattern deletion** Verified in Edge at 1280, 390 and 320 px that each rule and pattern × matches the background, border and icon color of Delete on Reports when hovered. Moving away restored the original colors. Checked arrow hover, keyboard focus, both rule deletion confirmation choices and adding and removing a pattern with isolated data. No console errors or horizontal overflow. All 377 pytest tests, Ruff, mypy, Prettier and the lockfile check passed.
- **P6.6 Deletion confirmation** The Settings dialog identifies the selected pattern and category. The whole-rule dialog warns that all its patterns will be removed. In Edge, checked Cancel and OK for edited and empty patterns and whole rules. Cancel preserved unsaved edits. Confirming a pattern removal kept its siblings and changed only the draft until Save changes. Verified persistence after reload. All 377 pytest tests, two targeted browser tests including `test_settings_confirm_pattern_removal`, Ruff, mypy, Prettier and the lockfile check passed.
- **P6.8** All 321 pytest tests passed, including `test_dashboard_edit_preserves_row_identity_and_does_not_reclassify_peers`, `test_generic_review_does_not_save_narrations` and `test_settings_check_uses_categorizer_order_and_syntax`. Ruff and mypy passed. Browser logs showed the expected HTTP 400 responses for the two deliberate validation failures. No unexpected application console errors or external requests were observed.

## Phase 7. Compatibility and release checks

- [x] **P7.1** Complete the [bank coverage record](#bank-coverage). Report how many documented layouts passed, which required manual mapping and which remain unverified. Record unsupported cases and known limitations.
  - Reconfirmed all 16 synthetic Excel bank/format combinations and all three named CSV fixtures by confirming their previews and reading real generated reports. None required manual column mapping; the SBI-style CSV required explicit disposition of two invalid rows. Generic unfamiliar CSV, XLS and XLSX headers passed manual mapping and correction tests. The native-export evidence and limitations are retained below.
- [x] **P7.2** Exercise the real FastAPI and browser flow with isolated synthetic data, including overlapping files, corrections, report generation, reviews, exports, reopening and deletion. Verify actual rendered reports without replacing report generation with a test stub.
  - Microsoft Edge, driven through Playwright against a real localhost server in a clean isolated directory, previewed two synthetic CSVs with five candidate rows, blocked confirmation until an invalid date was corrected and a duplicate was selected for exclusion, and rendered four rows with ₹1,000.25 income, ₹41.00 expenses and ₹959.25 net. All four charts rendered. An individual category correction persisted after reopening from Recent reports. The filtered CSV contained the expected single signed two-decimal amount and ISO date. The full-report PDF control prepared four chart images; Edge's print emulation produced a PDF with all four transactions despite the screen's active filter. The downloaded HTML opened from disk with network access disabled and retained charts, a three-row expense drill-down and the favicon. Deleting a saved report removed its history entry, session and generated HTML. A Private import required manual field mapping, yielded the expected ₹12.50 debit, allowed an individual category correction and exited with no saved uploads, reports, sessions or new rules.
- [x] **P7.3** Check compatibility with prior session files and existing local rules. Handle missing new fields gracefully. Confirm local operation without external requests for transaction processing or report viewing.
  - Added `test_release_legacy_history_and_rules` using pre-Phase-5 session dictionaries and normalized frames without account, treatment, provenance or source file fields. Both missing and present warning-list cases refresh existing HTML while preserving its age and session bytes, support downloads and edits, honor existing ordered rules and support deletion. Missing warning metadata now defaults to an empty list when loading a saved session. Legacy rule entries without direction default to `both`; no rewrite of the rule file is required.
  - Restarted the isolated server with a synthetic old-format session, stale HTML and existing rule file. The browser listed the filename fallback, regenerated the report with correct totals and enabled current category editing. Existing rules remained byte-identical. Inspection of application network call sites found only local application routes; browser request monitoring observed no external requests, and downloaded HTML worked with networking disabled.
- [x] **P7.4** Refresh [README.md](README.md) and project guidance (previous 3.5). Document Python, `uv`, localhost startup, upload limits, bank formats, privacy, rule syntax, report semantics and recovery from common errors. Verify all sample paths and commands.
  - Documented locked installation, processing limits, known export coverage, report semantics, common recovery steps and local upgrade guidance. Corrected the two root example scripts to use an existing synthetic fixture and generate a named example report. Updated [AGENTS.md](AGENTS.md) to reflect the current launcher, page loader and example paths.
  - Executed both example scripts in the new environment against the documented fixture. The first printed four normalized and categorized transactions, and the second generated `reports/synthetic-example.html` with ₹65,000.00 income and ₹3,250.00 expenses. Automated browser opening was intercepted during the CLI check; standalone HTML viewing was verified in the browser workflow above.
- [x] **P7.5** Write a bank-format contribution guide (previous 5.2). Show where to add aliases, how to create synthetic fixtures, how to specify expected results and how to run the checks without sharing real financial records.
  - Added [docs/bank-formats.md](docs/bank-formats.md) covering source and layout identification, privacy-preserving invented inputs, shared aliases, CSV/XLS/XLSX/PDF fixture examples, independent expected values, preview and report assertions, browser checks and coverage documentation.
- [x] **P7.6 Verify** a clean local setup through first report and an upgrade with existing history. Record the results of automated and browser checks. Resolve silent row loss, incorrect totals and private data persistence before release.
  - `uv sync --locked` installed the 63 locked runtime/development dependencies into a fresh Python 3.14.2 environment. The initial offline sync needed uncached packages; the normal locked setup downloaded them successfully. The clean environment completed the first report, isolated history restart and private data checks described in P7.2–P7.3. No unexpected browser console errors were observed. The Python Playwright driver was installed only in the disposable verification environment after locked setup; project dependencies did not change.
  - Final release verification on 22 December 2026: **333 pytest tests passed** (seven additional cases over the 326-test baseline), Ruff passed, mypy passed across 32 source files, `uv lock --check --offline` passed and Git diff whitespace checks passed. Version increased to **1.5.5** and `uv.lock` matches. The bank coverage record retains the outstanding native-layout limitations.
  - Follow-up static typing fix: category review now uses scalar DataFrame cell access with explicit amount and treatment types. Pyright 1.1.414 using the installed Pylance pandas stubs reported zero diagnostics in `app/fast_api.py`. All 333 pytest tests, Ruff, mypy and offline lockfile validation passed again. The project and lockfile version increased to **1.5.6**.
- [x] **P7.7** Simplify startup and the README, add a consistent favicon, and include a synthetic application screenshot. Verify the launcher and application pages, including an offline report, in a real browser. See [ADR-013](docs/adr.md#adr-013--local-application-launcher).
  - Implemented the localhost launcher, embedded SVG favicon and shorter README. On 21 December 2026, **321 pytest tests passed**; Ruff and mypy passed. In the user's running app, verified the import screen, Standard/Private selection, Settings navigation and embedded favicons, with no browser errors or warnings. Captured the import screenshot without recent reports. Full isolated browser verification of the launcher, synthetic report and offline report remains outstanding: the in-app browser could not reach the isolated localhost server, local-file access was blocked by browser policy, and the Playwright CLI could not be installed because network access was unavailable.
  - On 22 December 2026, added the optional `--port` launcher argument because the default port was occupied. Tests verify the default 8000 and alternate 8765 both bind only to localhost. Ran the real launcher via `uv run --locked --no-sync python -m app --port 8765` in the fresh installation and verified Import, Settings, Accounts, the generated live report and the downloaded offline report in Edge. All used the same embedded favicon. Replaced the README screenshot with the clean test installation's empty-history import screen. This completes the earlier outstanding isolated verification.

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

#### Release coverage results

The bank sources and header assumptions for the eight Excel layouts are in the [Excel verification record](#excel-verification-record). The release rerun uses synthetic fixtures only. Earlier native-export results remain documented for each format; the download channel of the supplied native files was not recorded.

| Bank | CSV | XLS | XLSX | Text PDF |
| --- | --- | --- | --- | --- |
| Axis | Native export previously checked; synthetic regression passed | Native export previously checked; synthetic passed | Synthetic passed | Native ruled export and paired fixture verified |
| SBI | Synthetic metadata/split layout passed, after skipping two invalid rows | Synthetic passed | Native export previously checked; synthetic passed | Native summarized ledger and paired fixture verified |
| HDFC | Unverified | Synthetic passed | Synthetic passed | Unverified native layout |
| ICICI | Unverified | Synthetic passed | Synthetic passed | Unverified native layout |
| Kotak | Unverified | Synthetic passed | Synthetic passed | Unverified native layout |
| IDFC FIRST | Unverified | Synthetic passed | Synthetic passed | Unverified native layout |
| Canara | Unverified | Generic synthetic passed | Generic synthetic passed | Unverified native layout |
| PNB | Unverified | Generic synthetic passed | Generic synthetic passed | Unverified native layout |

**16 of 16** synthetic Excel layout/format combinations passed, including four generic Canara and PNB combinations. Each `test_researched_layout_examples` has two transactions (1–2 February 2024), credit ₹60,000.25, debit ₹1,250.15 and net ₹58,750.10. Running balances matched where present; Canara and PNB examples omit balances. There were no warnings or manual mappings. Twelve workbook format/layout combinations still have unverified native headings for HDFC through PNB, plus Axis XLSX and SBI XLS. Earlier native checks cover Axis CSV, XLS and ruled PDF and SBI XLSX (four bank/format layout entries); individual download channels and further bank formats remain unverified.

| Synthetic CSV layout | Expected dates and signed values | Expected counts and net movement | Review / balance |
| --- | --- | --- | --- |
| `axis_reversed_columns.csv` | 1–4 Apr 2024: +60,000, −1,250, +5,000, −2,000 | 4 candidates and included; ₹61,750.00 net | All balances match; no warnings |
| `sbi_metadata_split.csv` | 1, 2 and 5 Jan 2024: +50,000, −450, +1,200 | 5 candidates, 3 included, 2 explicitly skipped; ₹50,750.00 net | Metadata skipped, invalid date and missing amount flagged, one balance discrepancy |
| `debit_credit_aliases.csv` (generic) | 10–12 May 2024: −2,450, +100,000, −3,200 | 3 candidates and included; ₹94,350.00 net | Available balance transition agrees; first balance missing; no warnings |

All three CSV fixtures passed `test_anonymized_bank_fixtures` and `test_release_csv_layouts_through_review_and_report` with automatic column detection. The provenance and header details are in the [fixture README](tests/fixtures/README.md). Generic unfamiliar headers (`When`, `What`, `Money`, `Code`) required manual mapping in CSV/XLS/XLSX and passed `test_manual_mapping_and_correction_across_date_boundary`, with one direction correction and a final ₹375.00 debit across two rows. Competing date/description aliases also require review when ambiguous.

### Phase 9 digital PDF coverage

Sources are the supplied local samples and the layout references in the Phase 1 table above. Channels are unknown. All paired fixtures use invented day-first dates, balances, no leading metadata or footer, and a repeated header shifted on page 2. The additional ruled and locked fixtures cover metadata, summary rows, page notes and continuation text. See [independent expectations](tests/fixtures/README.md#phase-9-paired-statements) and `test_paired_ledger`.

| Target | PDF evidence and paired model | Native limits |
| --- | --- | --- |
| Axis | Local ruled export with Tran Date, Particulars, Debit, Credit, Balance, branch and cheque fields, opening and closing rows and headerless continuation grids. Paired fixture uses the five financial fields. | Checked this ruled layout only |
| SBI | Local ruled export with a cover, repeated Value Date, Post Date, Details, cheque, debit, credit and balance fields, then a statement summary. Synthetic split Txn Date layout is a separate hypothesis. | Verified selectable export with six outlined heading labels. A copy without a text layer was rejected |
| HDFC | Documented synthetic model with Date, Narration, Value Date, withdrawal and deposit amounts and closing balance | Native headings and page breaks unverified |
| ICICI | Documented synthetic model with value date before transaction date, remarks, withdrawal and deposit | Native headings and page breaks unverified |
| Kotak | Documented synthetic model with Date, Narration and DR/CR amount | Native headings and page breaks unverified |
| IDFC FIRST | Synthetic model of documented split amounts, posting and value dates, details and running balance. Split heading geometry is hypothetical | Native headings and page breaks unverified |
| Canara | Generic hypothesis with Date, Particulars and credit before debit | Native format unverified |
| PNB | Generic hypothesis with Transaction Date, Description, debit and credit | Native format unverified |
| Unnamed | Generic split Posting Date, Details, Amount, Dr/Cr and Ledger Balance | No bank attribution |

PDF coverage includes generic ruled and unruled multi-page text fixtures and an RC4 password-protected unruled variant. `test_ruled_pdf_centered_dates_and_continuation_without_headers`, `test_pdf_spatial_rows_and_page_break`, `test_pdf_format_parity_and_locked_replacement` and `test_pdf_mixed_upload_unlock_retry_remove_and_confirm` cover 1–6 January 2024, three transactions, credit ₹1,000.25, debit ₹125.25, net ₹875.00 and three matching balance transitions, including continuation text. The locked variant requires a password; mapping is automatic. See the Phase 4 record for the earlier native and browser checks. Beyond the Axis and SBI checks above, native PDF layouts and bank AES encryption remain unverified.

[ICICI Bank's statement guide](https://www.icici.bank.in/personal-banking/accounts/savings-account/statements) describes Excel and PDF downloads. [Axis Bank's narration guide](https://application.axis.bank.in/webforms/axis-support/sub-issues/Bank-SB-statement-3.aspx) provides examples for categorization tests. These sources establish download options or narration examples; direct layout coverage is recorded above.

**Known limitations:** scanned or image-dominated PDFs, corrupted or mislabeled files, encrypted Excel workbooks and files exceeding documented size/processing limits are unsupported. Split/multi-line or changing headers, missing cached formula values, unformatted date serials and ambiguous directions can need manual correction or another export. Unsupported bank-specific structures must be verified before claiming coverage. Running-balance discrepancies and uncertain duplicate matches require inspection. Reports depend on the quality and completeness of the supplied statements.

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

## Phase 8. Resumable imports and reports

**Completed in 1.6.0 with follow-up improvements through 1.6.4.** Follow [ADR-028](docs/adr.md#adr-028--resumable-imports-and-reports). Keep a single active review per tab. Persistent drafts across restarts are out of scope.

- [x] **P8.1 Resume statement reviews.** Restore the current revision after navigation, Back and refresh. Show progress in Import, refresh available accounts and distinguish expiration from a retryable error. Keep Standard and Private previews in memory for 15 idle minutes.
- [x] **P8.2 Protect work in progress.** Protect unapplied fields, restore scroll position and expanded sections, confirm discard and clear the preview on successful confirmation. Preserve work on failed requests.
- [x] **P8.3 Give Reports a permanent home.** Link Reports to a searchable saved-report library at /report. Highlight Reports on dashboards and related review pages. Keep the latest three on Import with a View all reports link. Preserve masking, deletion, Private exclusions and offline downloads.
- [x] **P8.4 Verify and document Phase 8.** Exercise navigation, account creation, corrections, refresh, discard, expiry, confirmation, search, deletion, exports and privacy with synthetic statements. Record automated checks and browser results here.
- [x] **P8.5 Harden preview recovery, report privacy and save consistency.** Follow [ADR-029](docs/adr.md#adr-029--protect-temporary-edits-and-masked-exports). Reproduce the five issues from PR #12 with synthetic data, add regression tests and verify the fixes in a browser.
  - **B1** Mask currency amounts embedded in merchant descriptions, skipped rows and notes. Verify masked and full PDF text.
  - **B2** Roll back failed worksheet and account changes. Require successful retry or reconciliation before confirming.
  - **B3** Preserve corrections and mappings on deselected worksheets during unrelated saves. Clear obsolete drafts when removing or replacing a file.
  - **B4** Prevent edits and duplicate submissions during treatment saves. Recover from failures and warn before abandoning changes.
  - **B5** Warn before draft limits are reached. Allow individual corrections to reduce an oversized draft without losing other edits.
- [x] **P8.6 Improve preview recovery and automate regression checks.** Follow [ADR-030](docs/adr.md#adr-030--preview-recovery-and-browser-regression-tests).
  - [x] **I1 · Medium** Offer **Start a new import** alongside Retry after two failed restore attempts. Confirm before giving up the preview.
  - [x] **I2 · Medium** Warn two minutes before expiry. Offer **Keep reviewing** on Import and **Return to Import** elsewhere. The warning makes no background requests.
  - [x] **I3 · Medium** Automate browser checks for draft recovery and privacy controls using isolated synthetic data.
  - [x] **I4 · Medium** Track changed treatment rows incrementally. Completed with P8.5. Verified the pending count when changing and reverting rows.
  - [x] **I5 · Low** Move inline review and treatment scripts into dedicated JavaScript files.
  - [x] **I6 · Medium** Configure [GitHub Actions](.github/workflows/checks.yml) to run pytest, Ruff, mypy, lockfile validation and browser tests on pull requests and pushes to main.

### Phase 8 verification record

- **P8.1** In Edge with isolated synthetic data, left Import for Accounts, registered an account and resumed the same preview. Checked Settings, Reports, Back and refresh. A simulated 503 offered a retry and a cleared preview returned to file selection. Automated tests cover 15-minute expiry, removed accounts and both modes.
- **P8.2** Returning through the original menu lost the scroll position because reaching it required scrolling to the top. Kept navigation visible during review and verified exact vertical position and open sections after navigation and refresh. Restored a partially typed correction and simultaneous mapping and date edits. Tested an interrupted save, retry, undo, discard cancellation, discard, stale revisions and confirmation. A request with pending edits returned 422. Confirmation cleared the preview.
- **P8.3** Created twelve Standard reports. Verified three on Import, ten initially on Reports, older search matches, no matches, full history, deletion, masking and Private exclusion. Checked Reports selection on the dashboard and both review pages. Downloaded standalone HTML omitted the application menu and tab state. Checked the menu and review controls at 390 px.
- **P8.3 (1.6.1)** Aligned the red Delete button beside the filename on mobile. Tested long filenames and button placement in Edge at 320, 390, 453, 620, 621 and 1200 px. Verified cancellation and keyboard confirmation with synthetic reports. All 347 tests passed.
- **P8.3 (1.6.2)** Softened the default Delete button color. Verified the pale red background, darker hover, solid red press and return to the default state in Edge at 453 and 1200 px. The button stayed 44 px tall on mobile and 40 px on desktop.
- **P8.4** All 347 pytest cases passed using a fresh temporary directory. Ruff, mypy, JavaScript syntax, offline lockfile validation and Git whitespace checks passed. No unexpected application console errors. Refreshed the README workflow and screenshots using synthetic statements. Verified the phase links and task references in the roadmap and ADRs.
- **P8.5 (1.6.3, template 24)** All 355 tests passed, including eight new cases for masking, hidden worksheet edits, combined limits, source removal and replacement, and individual corrections. Ruff, mypy, JavaScript syntax, offline lockfile validation and Git whitespace checks passed.
  - **B1** Generated four PDFs in Edge with isolated synthetic data. Extracted text confirmed that masked Standard and Private PDFs omitted the test amounts and transaction table. Both full PDFs retained every transaction despite an active filter. Verified four chart images per export.
  - **B2–B3** Simulated worksheet and account update failures. Verified rollback, disabled confirmation, retry, reload and the final account and transaction count. Recovered a pending correction after deselecting a worksheet, saving another field, navigating away and reselecting the sheet.
  - **B4** At 390 px, simulated a failed save and a delayed retry. Verified that controls unlocked on failure and blocked edits during submission. Checked the unsaved-change warning, a filtered refund change and pending counts after reverting edits.
  - **B5** Verified the near-limit warning and applied two individual corrections from an oversized draft. All 13 remaining edits survived navigation. No unexpected console or page errors.
- **P8.6 (1.6.4, template 25)** All 355 regular pytest cases passed. All 10 [browser cases](tests/browser/test_workflows.py) passed in both Edge and Playwright Chromium with isolated synthetic data. Ruff, mypy across 37 source files, JavaScript syntax, offline lockfile validation and Git whitespace checks passed.
  - **I1–I2** Simulated consecutive 503 responses, cancelled and confirmed a fresh start, retried successfully and verified the 410 path. Advanced the browser clock past the warning and expiry thresholds. Verified no automatic preview requests, explicit renewal and return from another page. Checked the warning at 320 and 390 px and with tab storage blocked.
  - **I3** Restored pending dates, expanded sections and scroll position after navigation in both modes. Retried a failed autosave. Verified dashboard and history masking, Private exclusion and PDF text with hidden and revealed amounts. A filtered full PDF retained both transactions.
  - **I4–I5** Saved category changes in Standard and Private reports. Verified the treatment change count after a reversal and saved a refund while its row was filtered out. No unexpected browser errors.
  - **I6** Parsed the workflow locally and verified the pinned action inputs. The Ubuntu runner reported a mypy error on the Windows-only PDF worker flag.
  - **I6 follow-up (1.6.5)** Reproduced the error locally with `mypy --platform linux`. Moved the flag lookup into an explicit Windows branch. Both Windows and Linux-targeted mypy checks passed across 35 files, along with all 355 regular tests, Ruff and offline lockfile validation.

## Phase 9. PDF processing

**Completed · 1.6.8.** Import digital bank statements with selectable text, including password-protected PDFs, through the same workflow as CSV and Excel. Equivalent statements must produce the same financial dashboard, charts and transaction list. Build on [Phase 4](#phase-4-text-pdf-imports).

Keep rejecting the affected file if any page requires optical character recognition (OCR). Explain how to supply a digital PDF, CSV or Excel export. [Backlog item 5.5](#later-backlog) covers OCR after Phase 9.

### Phase 9A. Digital statement imports

**Implementation.** [ADR-031](docs/adr.md#adr-031--positional-continuity-for-digital-statements) extends the existing local reader. A PDF contributes the same fields as a CSV or workbook, with page and line locations for review. For example, a payment description that wraps onto the next page should appear as one transaction with both source locations. A second line containing a new amount must be accounted for separately.

| Step | Component | Result |
| --- | --- | --- |
| Validate and extract | [PDF worker](app/statements/pdf_importer.py) | Ordered, immutable `SourceRow` records with physical locations, or a file error |
| Normalize | [Shared row parser](app/statements/statement_rows.py) | Date, description, signed amount and type, plus available balance, reference and account evidence |
| Review | [Import review](app/statements/import_review.py) and [API](app/fast_api.py) | Revisioned candidates, corrections, reconciliation and overlap decisions |
| Confirm | Existing categorizer, analyzer and [report builder](app/web/report_builder.py) | The same dashboard, charts, transactions and export controls for every format |

- [x] **P9A.1 Extend local extraction.** Start with a failing layout example and preserve working Phase 4 cases.
  - [x] **P9A.1a Establish coverage.** Track Axis, SBI, HDFC, ICICI, Kotak, IDFC FIRST, Canara and PNB individually in the bank coverage record. Follow the [bank format guide](docs/bank-formats.md). Record the source, channel, header structure, amount convention, page breaks and limitations for each target. Label generic hypotheses, documented synthetic layouts and verified native exports separately. Leave unsupported claims unverified.
  - [x] **P9A.1b Build paired fixtures.** Extend [ReportLab fixtures](tests/test_pdf_importer.py) with invented transactions and matching CSV, XLS and XLSX files. Record independent expected rows, page ranges, candidate counts, warnings and totals in the [fixture documentation](tests/fixtures/README.md). Include a locked PDF and an unfamiliar layout without a bank name. Keep real statements out of Git.
  - [x] **P9A.1c Detect columns.** Prefer ruled cell borders when the ledger is unambiguous. For unruled pages, group words by position and derive boundaries from recognized headers. Combine split headings only when the resulting mapping is unique. Use [shared aliases](app/const.py) for posting dates, descriptions, split debit/credit, signed amounts, direction, references and balances. Test competing value dates, centered values, wide descriptions and shifted columns.
  - [x] **P9A.1d Reconstruct rows across pages.** Match repeated headers by field meaning and rebuild positions for each recognized header. Accept a headerless continuation only with compatible geometry and field alignment. Join description fragments only with clear evidence. Preserve the start and end locations. Distinguish repeated page furniture and summary totals from transactions. Test genuine repeat payments, a missing date, a new amount near a footer and a transaction outside the detected table.
  - [x] **P9A.1e Bound failures.** Keep [ADR-008](docs/adr.md#adr-008--local-text-pdf-extraction-and-password-handling) limits of 10 MiB, 200 pages, 500,000 characters, 50,000 lines, 128 columns and a 25-second worker timeout. Test limits, worker failure, wrong signatures, corruption, inconsistent page counts, scans and mixed pages. Reject the affected file when the ledger cannot be recovered safely. Never return only the readable pages or log statement contents.
- [x] **P9A.2 Review extracted data.** Preserve the shared workflow and its existing API contracts.
  - [x] **P9A.2a Check financial values.** Apply [ADR-004](docs/adr.md#adr-004--signed-money-paise-precision-and-full-statement-reconciliation) before filtering dates. Test ascending and descending rows, Indian digit grouping, fractional rupees, DR/CR suffixes, reversed columns and missing or inconsistent balances. Flag discrepancies and block unresolved direction. Do not infer signs from categories.
  - [x] **P9A.2b Recover individual files.** Exercise upload, drag and drop, replacement, removal and password retry in a mixed batch. Prompt only for locked files. Unlock in the worker, discard the password and release encrypted bytes after success. Confirm or resume without another prompt. Verify that no passwords or original or decrypted PDFs reach logs, browser storage, sessions or reports.
  - [x] **P9A.2c Resolve uncertain rows.** Show page and line ranges in samples, warnings, corrections and skipped entries. Exercise correction, skip, restore and remapping from immutable rows. Check stale revisions (409), expired previews (410), cancellation, resume and confirmation under [ADR-028](docs/adr.md#adr-028--resumable-imports-and-reports). Check direct `/analyze` uploads enforce the same review rules as `/preview`.
  - [x] **P9A.2d Resolve mixed uploads.** Apply [ADR-006](docs/adr.md#adr-006--evidence-based-overlap-removal) to overlapping PDF and spreadsheet rows. Check one strong match counts once, masked account evidence alone requires review and two genuine repeat payments survive. Preserve unaffected files and review choices after a failed replacement.
- [x] **P9A.3 Verify parity before starting 9B.**
  - [x] **P9A.3a Compare formats.** Run paired fixtures across all eight targets plus a generic fallback. Check each against independent expectations and compare equivalent inputs under identical rules and review choices. Match dates, descriptions, signs, types, balances where supplied, categories, counts, cash movement, spending and chart data. Allow format-specific source locations. For a ₹1,000.25 credit and ₹25.15 debit from zero, expect two rows and ₹975.10 net.
  - [x] **P9A.3b Exercise the dashboard.** Extend [browser workflows](tests/browser/test_workflows.py) with isolated Standard and Private imports, a failed unlock followed by retry, a blocked ambiguous row, correction, resume, overlap review and date filtering. Confirm chart values and transaction drill-down, edit a category and check regenerated totals. Reopen a Standard report and verify Private leaves no history. Record evidence and remaining layout gaps per bank.

**P9A.1 verification.** The first SBI model failed on its two-line heading. A second run exposed a rejected value-date alias in SBI and IDFC FIRST. Both now preserve the posting date. A shifted headerless fixture exposed a date crossing the first column boundary. Added explicit alignment checks. Exercised limits, inconsistent page counts, corruption, worker failure, scans, genuine repeats, a footer amount, outside-table rows and cross-page narration. See [bank coverage](#phase-9-digital-pdf-coverage).

**P9A.2 verification.** Tested descending Indian-grouped balances, reversed columns, markers, worker password retry, immutable remapping, stale revisions, cancellation and direct analysis rejection. Strong cross-format evidence excludes one copy. Masked evidence requires a choice and both real payments survive. Existing shared tests cover expiry and balance discrepancies. In Edge a damaged replacement preserved the correction. Verified drag and drop, removal, replacement, skip, restore, password retry, reload without another prompt, overlap exclusion and filtering. Checked browser storage and saved artifacts for synthetic secrets and PDF data.

**P9A.3 verification.** Nine paired layouts across four formats matched independent rows, balances, categories, cash movement, expenses, savings and chart inputs. Standard and Private Edge workflows used isolated synthetic files. Checked daily values, chart drill-down, category correction, regenerated expenses, saved reopening and Private history exclusion. The first browser check flagged an intentional HTTP 422 for a broken upload. Restricted the allowance for deliberate 400/422 responses to this recovery test.

**9A release checks · 1.6.6.** 373 pytest tests and 12 Edge Playwright workflows passed with isolated temporary paths. Ruff, mypy and `uv lock --check` passed. No unexpected console errors. Independently compared every supplied Axis ledger row with the parsed date, description, signed amount and balance. All matched and the ledger reconciled. The first unlocked SBI copy had no selectable characters on any page and was rejected in full.

**P9A.1 and P9A.3 follow-up · 1.6.8.** The replacement SBI export had selectable transactions but only one selectable heading. The initial read stopped before a recognized header, then the top of a glyph fell outside its ruled row. Matched cells by glyph center and added [ADR-032](docs/adr.md#adr-032--outlined-sbi-headings-and-independent-summary-checks). Independently compared all dates, descriptions, signed amounts and balances in both native ledgers. Both previews allowed confirmation with no unresolved entries. All transitions reconciled, including the first SBI entry against the printed opening balance. SBI debit and credit counts, sums and closing balance matched its summary. No native reports were saved.

### Phase 9B. PDF report exports

**Implementation · 1.6.7.** Report template 26 keeps browser printing and the PDF button in both the app and standalone HTML. See [ADR-033](docs/adr.md#adr-033--browser-printing-and-chart-capture).

- [x] **P9B.1 Improve page layout and charts.**
  - [x] **P9B.1a Define the print layout.** Update [report markup](app/templates/report.html) and [print CSS](app/templates/css/report.css). Keep A4 margins, a compact report heading, visibility label and footer clear of content. Keep headings with the first item, hide controls and avoid blank pages. Test short and long reports, wide monthly summaries, long category names and empty sections.
  - [x] **P9B.1b Prepare charts.** In [report JavaScript](app/templates/js/report.js), finish lazy chart rendering before capturing Plotly images. Size images to the printable area, preserve aspect ratios and wait for decoding. Test dense axes, long legends, rupee glyphs and charts below the fold. Check direct printing before scrolling as well as the PDF button.
  - [x] **P9B.1c Protect visibility.** Follow [ADR-027](docs/adr.md#adr-027--masked-and-full-pdf-exports) and [ADR-029](docs/adr.md#adr-029--protect-temporary-edits-and-masked-exports). Hold the selected mode through capture. In masked output hide monetary values in summaries, chart axes and labels, currency-marked text and notes. Omit the transaction section. Preserve permitted dates, names and shares. Remind users that unmarked numbers can remain in free text.
  - [x] **P9B.1d Recover cleanly.** Simulate a chart conversion or image decoding failure. Explain how to retry and prevent partial output. After failure, cancellation or printing, remove temporary images and restore controls, visibility, filters and the current page. Repeat the export in the other mode to detect stale images.
- [x] **P9B.2 Paginate full transaction tables.**
  - [x] **P9B.2a Lay out rows.** Repeat table headings, align dates and two-decimal amounts, wrap long descriptions and unbroken references, and keep ordinary rows together. Allow an oversized row to continue without truncation. Check first, middle and last pages for collisions with headers or footers.
  - [x] **P9B.2b Verify completeness.** With a restrictive filter and a later screen page selected, export a multi-page fixture with unique markers and genuine repeats. Check every confirmed transaction appears exactly once in full output, including rows hidden on screen. Reconcile signed amounts to the dashboard. Confirm filtered CSV and complete offline HTML retain their existing behavior.
- [x] **P9B.3 Verify Phase 9.**
  - [x] **P9B.3a Inspect actual PDFs.** Extend Playwright coverage for PDF, CSV and Excel reports in both privacy modes. Test masked and full output through the PDF button and direct print. Use pdfplumber to check page text, table headings, row markers, amounts and page bounds. Visually inspect rendered pages for missing charts, exposed amounts in images, clipping and overlap. Repeat offline and verify saved reports regenerate with updated assets where session data is available.
  - [x] **P9B.3b Record release evidence.** Update usage and coverage documentation with verified layouts, recovery steps, scan limitations and export privacy. For both sub-phases run `.\.venv\Scripts\pytest.exe`, `uv run --locked --group browser pytest tests/browser`, Ruff, mypy and `uv lock --check`. Use synthetic data and isolated directories. Record results, browser console checks, failures and retests beside the affected tasks before checking them off.

**P9B.1 verification.** Checked Edge A4 output before scrolling and through the button. Tested a credit-only report, dense monthly labels, long category names, rupee glyphs and all four charts. Forced image decoding to fail, confirmed retry guidance and cleanup, then printed successfully and switched back to masked output. An initial stylesheet regression test failed on nested page margin syntax. Moved the page rule outside the print media block and reran it successfully.

**P9B.2 verification.** Chromium initially omitted the sortable headings after the first transaction page. Switched repeated headings to plain text and checked every continuation page. With 55 matches on screen and page two selected, the offline CSV contained 55 signed amounts. Both full print paths included all 112 unique credit markers exactly once and both identical debits, reconciling to ₹1,097.70 net. A 3,200-character unbroken reference continued to its end marker. The filtered five-row screen page returned after printing. Visually inspected the first, middle and last transaction pages of the nine-page export.

**P9B.3 and SBI follow-up release checks · 1.6.8.** 374 tests passed with `pytest.exe` and 21 passed with `uv run --locked --group browser pytest tests/browser` using Edge and unique temporary directories. Ruff, mypy, `uv lock --check` and Git whitespace checks passed. No unexpected page or console errors. A synthetic SBI summary mismatch blocked confirmation and replacing the file restored a reconciled report. Tested PDF, CSV and XLSX in both modes, masked and full, through direct printing and the PDF button. Playwright held the print call open to save the prepared pages with Chromium. Checked page bounds, visibility, headings and amounts with pdfplumber. Inspected rendered pages for missing charts, monetary labels, collisions and clipping. Repeated offline with networking disabled and checked saved report regeneration. System print dialogs and other browser engines remain unverified.

## Phase 10. Spending comparisons

**Planned · Backlog 4.1.** Compare two calendar months from one confirmed analysis. Users can upload one statement or several together and resolve overlaps during import. Custom periods and comparisons across separately saved reports are outside this phase.

Follow [ADR-016](docs/adr.md#adr-016--calendar-month-comparisons-within-one-report). Implement P10.1–P10.6 in order. Record automated and browser results under each task as work lands.

- [ ] **P10.1 Preserve month coverage.** Carry applied date bounds from preview confirmation and direct uploads through analysis, corrections and reopening. Preserve Private mode's in-memory lifecycle. Treat legacy reports without coverage evidence as uncertain.
  - If either month is known to be partial, show both totals with a warning and hide all amount and percentage changes, including category changes. Otherwise, show changes with a warning when coverage is uncertain.
  - **Verify** both upload paths, midmonth starts and ends, calendar boundaries and older sessions. Reopen a filtered Standard report. A filter ending November 15 must suppress changes. A last transaction on November 15 alone must not.

- [ ] **P10.2 Calculate monthly and category figures.** Aggregate confirmed rows in integer paise. Calculate income, purchases, refunds, net spending and savings. Exclude internal transfers and apply refunds to their financial category in the month received. Reconcile category spending to each monthly total.
  - Subtract the baseline from the comparison amount. Show percentages only for positive baselines and explain unavailable percentages. Apply P10.1 before displaying any changes. Treat an absent category in an available month as zero and a month without rows as unavailable.
  - **Verify** positive, zero and negative baselines, rounding, transfers, categories present in only one month and refunds exceeding purchases. With October net spending of ₹5,000 and November purchases of ₹2,000 less ₹3,000 in refunds, expect November net spending of −₹1,000 and a change of −₹6,000 when allowed.

- [ ] **P10.3 Compare two months in the report.** Label the baseline and comparison months with their years. Default to the latest two available months in chronological order. Allow nonadjacent months and prevent identical selections. Use the full confirmed report independently of transaction filters.
  - Show purchases, refunds and net spending for both months in the summary and every category without requiring expansion. Include income and savings in the summary and place warnings beside the figures. With fewer than two available months, explain how to upload statements together.
  - **Verify** one month, gaps, December to January, leap February, partial and uncertain months, keyboard navigation and narrow screens.

- [ ] **P10.4 Inspect and correct transactions.** Link each amount to its contributing transactions by month, category and treatment. Let users inspect both sides of each change. Replace conflicting table filters on selection. Include purchases and refunds in net spending.
  - **Verify** that filtered rows reconcile to each amount. Inspect purchases and refunds, clear filters and correct a category. Preserve the selected months when available and leave unrelated totals unchanged. Reopen the Standard report to check the correction. Confirm Private edits expire with the session.

- [ ] **P10.5 Preserve exports and privacy.** Embed the data needed to change months and inspect transactions in standalone HTML. Keep filtered CSV and full-report printing behavior.
  - **Verify** downloaded HTML with networking disabled. After a drill-down, check signed CSV values and confirm print output includes the selected comparison, warnings and the full transaction list. End a Private session and check isolated directories and history for unintended saved data.

- [ ] **P10.6 Verify and document Phase 10.** Document the single-session workflow, coverage limits and calculation examples. Run overlapping synthetic statements through preview, correction, confirmation, comparison and export. Confirm excluded duplicates stay excluded and genuine repeat payments remain.
  - **Release checks.** Follow [Checks for every change](#checks-for-every-change). Run the full suite after each code change and exercise affected success, failure and recovery paths in a real browser after each sub-phase. Check console errors, fix regressions and repeat affected checks. Synchronize the project version and lockfile for each completed app change, validate the lockfile and run Ruff and mypy before committing.

## Phase 11. Merchant grouping

**Planned · High priority · Backlog 4.5.** Review suggested names or group selected transactions in the report. Reuse approved names on future uploads. Keep original descriptions, transaction counts, categories, financial treatments and Phase 10 figures intact.

Follow [ADR-017](docs/adr.md#adr-017--merchant-grouping-and-saved-report-assignments). Implement P11.1–P11.7 in order. Record automated and browser results under each task as work lands.

- [ ] **P11.1 Match approved merchant names locally.** Store stable group IDs, display names and approved aliases separately from category rules. Match complete names after removing recognized payment prefixes and references. Suggest new variations for confirmation. Reject generic payment terms, personal identifiers and transaction references as reusable aliases.
  - **Verify** that an approved Swiggy name matches both `UPI/SWIGGY/12345` and `POS/SWIGGY/67890`. Keep `SWIGGY INSTAMART` separate pending approval. Test unknown names, generic terms and conflicting matches. Preserve genuine repeat payments.

- [ ] **P11.2 Preserve assignments in each report.** Retain each Standard report's group IDs, labels and manual choices by transaction. Reuse them on reopen, correction, regeneration and download. Open legacy sessions without mappings ungrouped. Start Private reports with saved groups and keep all changes in memory for that report.
  - **Verify** that changing saved aliases leaves earlier reports and their exports consistent. Check that Private edits never reach Settings, history, other sessions or disk. Exercise exit, expiry and restart with isolated data directories.

- [ ] **P11.3 Review suggestions and group selected transactions.** Make review optional in the running report. Let users adjust suggestions or select transactions to create or extend a group. Preview all affected rows, including matches hidden by filters. Confirm changes for the current report and future Standard imports or cancel without changes.
  - Leave ambiguous payments ungrouped and flag them for review. Allow a one-time assignment without changing future matches. Keep ungrouped payments in financial totals.
  - **Verify** acceptance, adjustment, cancellation, conflicting matches and failed saves. Check that a one-time choice affects only the selected row and that the next upload reuses only approved names.

- [ ] **P11.4 Manage groups and refresh older reports.** Let users rename groups, edit aliases and remove groups in Settings. Apply Settings changes to future uploads. Offer an explicit refresh for each saved report. Recalculate automatic matches, restore original grouping on removal and preserve manual choices across renames. Flag deleted manual targets for review.
  - **Verify** with two saved reports that refreshing one leaves the other and previous downloads unchanged. Test removals, stale edits and failed refreshes. Preserve the prior report on failure and its retention age on refresh.

- [ ] **P11.5 Rank merchants and inspect categories.** Aggregate purchases and refunds in integer paise across payment methods before ranking. Exclude income and internal transfers. Show one total per merchant with expandable categories. Default to descending net spending and sort the full list by purchases, refunds or net spending. Link each amount to exactly its contributing transactions.
  - **Verify** that purchases of ₹5,000, ₹2,000 and ₹800 in three categories with a ₹1,000 refund in the first yield ₹7,800 purchased, ₹1,000 refunded and ₹6,800 net. Check refund-only groups, sorting, drill-downs and corrections. Reconcile categories and confirm grouping alone leaves Phase 10 comparisons unchanged.

- [ ] **P11.6 Preserve merchant details in exports.** Show a searchable Merchant field alongside original descriptions. Append Merchant to filtered CSV with formula protection. Retain sorting and drill-downs in standalone HTML and print the full report. Exclude saved alias lists and editing controls from downloads.
  - **Verify** offline HTML with networking disabled. Check filtered CSV rows, signed amounts, formula-like names and original descriptions. Print with filters active and check the full transaction list. Repeat exports in Private mode.

- [ ] **P11.7 Verify and document Phase 11.** Document matching limits, manual choices, Settings, refresh behavior, Private mode and exports. Exercise the full workflow with synthetic overlapping statements, genuine repeats, mixed payment methods and refunds.
  - **Release checks.** Follow [Checks for every change](#checks-for-every-change). Run the full suite after each code change. Exercise affected success, failure and recovery paths in a real browser after each sub-phase. Check console errors, fix regressions and repeat affected checks. Synchronize and validate the version and lockfile for each completed app change. Run Ruff and mypy before committing.

## Phase 12. Recurring payments and subscriptions

**Planned · High priority · Backlog 4.2.** Suggest recurring fixed charges and let users set up variable bills. Show the merchant, frequency, estimated next date and supporting transactions. Keep estimates separate from recorded spending.

Follow [ADR-018](docs/adr.md#adr-018--recurring-payments-and-subscriptions). Implement P12.1–P12.8 in order. Record automated and browser results under each task as work lands.

- [ ] **P12.1 Identify eligible payments.** Use all confirmed purchases in one report, including UPI purchases, regardless of table filters or merchant ranking. Use Phase 11 assignments or reliable exact merchant names. Keep known accounts separate. Preserve distinct transaction identities for inspection.
  - **Verify** that approved aliases match across payment methods. Exclude ambiguous names from automatic matching. Test overlapping imports, genuine repeats, separate accounts, refunds, income and internal transfers. Reconcile transaction counts, financial totals, Phase 10 comparisons and Phase 11 summaries before and after detection.

- [ ] **P12.2 Detect fixed schedules.** Match exact amounts in integer paise on the six schedules in ADR-018. Label two matching occurrences **Possible** and three or more **Likely**. Count each scheduled occurrence once. Flag a different amount on schedule as a possible price change and require confirmation before including it.
  - **Verify** all six frequencies at and just outside both window boundaries. Test one-off and irregular purchases, same-day repeats, two plans at one merchant and competing matches. Three monthly ₹499 payments followed by ₹599 must retain three matches pending review.

- [ ] **P12.3 Estimate dates and explain gaps.** Anchor estimates to the original schedule. Use Phase 10 coverage for the entire payment window. Show Expected, Possibly stopped, Insufficient data or Resumed separately from confidence. Keep missed estimates visible with their status.
  - **Verify** January 31 through February 28 or 29 to March 31. A monthly payment due April 5 remains Expected through April 8. After that window, test complete, partial and unknown coverage, then a May match. Check late postings, windows spanning months and legacy sessions.

- [ ] **P12.4 Save confirmed and dismissed patterns locally.** Reuse decisions on future Standard uploads. Preserve each report's results and manual choices on reopen, correction and regeneration. Start Private reports with saved patterns and keep changes in memory only.
  - **Verify** that dismissing one series leaves another at the same merchant visible. A saved pattern can match a new upload without counting prior reports as evidence. Test restart, legacy sessions, failed saves and Private exit and expiry using isolated data directories.

- [ ] **P12.5 Review recurring payments in the report.** Show amounts, confidence, status and estimated dates with the exact supporting rows. Let users confirm or dismiss suggestions and review price changes. Start a variable bill from one payment, choose any supported frequency and approve suggested rows individually.
  - On future uploads, assign a matching variable payment automatically only when one payment matches one bill in its window. Leave competing matches for review and out-of-window payments unassigned.
  - **Verify** setup from one row, two bills at one provider, competing payments, confirmation, rejection and cancellation. Check that an approved price change preserves historical amounts. Correct a purchase to a transfer and verify it leaves the evidence. Never assign a row twice.

- [ ] **P12.6 Manage patterns and refresh saved reports.** In Settings, rename patterns, edit schedules, remove patterns and restore dismissed suggestions. Apply changes to future uploads. Offer explicit refresh of one older report, preserving manual choices and retention age.
  - **Verify** with two reports that refreshing one leaves the other and existing downloads intact. Test renamed and removed merchants, conflicting edits and failed refreshes. Keep the prior report usable on failure.

- [ ] **P12.7 Preserve recurring payment details in exports.** Include estimates, warnings and transaction inspection in standalone HTML. Print the full report with recurrence details. Keep filtered CSV limited to actual transactions. Exclude editable controls and the saved pattern collection from downloads.
  - **Verify** offline inspection with networking disabled. Print with a table filter active and compare CSV rows and signed amounts with the filtered transactions. Repeat in Private mode. Confirm no projected payment appears as a transaction.

- [ ] **P12.8 Verify and document Phase 12.** Explain confidence, schedule windows, coverage limits, price changes, variable bills, Settings, refresh and privacy. Exercise synthetic multi-statement uploads through review, a later upload, reopening and export.
  - **Release checks.** Follow [Checks for every change](#checks-for-every-change). Run the full suite after each code change. Exercise affected success, failure and recovery paths in a real browser after each sub-phase. Check console errors, fix regressions and repeat affected checks. Synchronize and validate the version and lockfile for each completed app change. Run Ruff and mypy before committing.

## Phase 13. Retrospective category budgets

**Planned · Medium priority · Backlog 4.3.** Let users set category limits in Settings and select **Compare budget** from a report to see how spending measured up over the dates covered.

Follow [ADR-019](docs/adr.md#adr-019--retrospective-category-budgets). Implement P13.1–P13.7 in order. Record automated and browser results under each task as work lands.

- [ ] **P13.1 Configure category limits in Settings.** Store only the current monthly, quarterly, half-yearly and yearly amounts for each category locally. Accept nonnegative amounts to two decimal places. Distinguish a zero limit from a blank field. Allow clearing individual values and resetting all limits after confirmation. Keep unmatched category names available for review after rule edits.
  - **Verify** independent limits across restarts. Test invalid amounts, failed saves, renamed categories and reset cancellation. Preserve prior values on failure. Confirm reset leaves rules, retention and reports unchanged.

- [ ] **P13.2 Establish the statement period.** Use one report's confirmed rows and Phase 10 coverage evidence within the import date restrictions. Ignore transaction table filters. If dates are missing, suggest the first and last transaction dates for confirmation or correction once per active report session. Identify known gaps even after confirmation.
  - **Verify** quiet days at both ends, legacy reports, overlaps and a missing February. Reject reversed dates and confirmation ranges that omit included rows. Allow narrower ranges for comparison. Distinguish a covered month without transactions from a missing statement.

- [ ] **P13.3 Build periods and prorate partial ranges.** Default to calendar months. When no full month fits, compare the whole short range once. Offer quarters, half years and years starting on the statement's first day, plus custom dates within the report. Use independent limits for complete standard periods. Show leftover dates separately. Apply the monthly proration rule in ADR-019 to partial and custom ranges.
  - **Verify** three monthly results and one independent quarterly result for April–June. At ₹6,000 per month, April 1–15 gets ₹3,000 and April 16–May 15 gets ₹5,903.23. Test leap days, month ends, year boundaries, inclusive endpoints and missing limits.

- [ ] **P13.4 Calculate category results.** Reuse Phase 10 spending rules. Show the limit, actual net spending, remaining amount, overspending and an under, met or over verdict. Include budgeted categories with no purchases. Cap remaining at the limit. For known gaps or unset limits, show available spending and the reason for withholding the balance and verdict.
  - **Verify** exact equality, zero limits, empty categories, refunds exceeding purchases and corrected transactions. Reconcile spending to the selected rows. Exclude income, internal transfers and Phase 12 estimates. Check that budgets never change financial totals.

- [ ] **P13.5 Connect reports to the Budgets page.** Open the selected report's comparison from **Compare budget** in the running app. Display dates, period controls, coverage warnings and category results. Link to Settings and recalculate on return. Explain missing limits and expired reports.
  - **Verify** switching periods, narrowing to a covered range, editing a limit and returning to the same report. Test keyboard navigation, narrow screens and expired sessions. Check that standalone HTML works offline without the app action and that print and filtered CSV remain unchanged.

- [ ] **P13.6 Preserve privacy and report isolation.** Calculate on demand without saving results or limit history. Read current limits in Private mode and discard temporary edits and date confirmations with the session. Keep settings out of exports. Preserve saved reports and retention age.
  - **Verify** two reports with different dates in isolated data directories. Reopen an older report after a Settings change and check the new verdict without rewriting the report. Test Private exit, expiry, restart and report deletion. Confirm temporary edits never affect Standard settings.

- [ ] **P13.7 Verify and document Phase 13.** Explain Settings, period boundaries, proration, refunds, missing coverage and how edits affect earlier statements. Exercise synthetic uploads through comparison, correction and repeat review.
  - **Release checks.** Follow [Checks for every change](#checks-for-every-change). Run the full suite after each code change. Exercise success, failure and recovery paths in a real browser after each sub-phase. Check console errors, fix regressions and repeat affected checks. Synchronize the version and validate the lockfile for each completed app change. Run Ruff and mypy before committing.

## Phase 14. Rule backup and restore

**Planned · Medium priority · Backlog 5.1.** Let users back up local settings and restore whole sections without changing unrelated preferences or rewriting saved reports.

Follow [ADR-020](docs/adr.md#adr-020--selective-local-backup-and-restore). Implement P14.1–P14.7 in order once the settings from Phases 11–13 are available. Record automated and browser results under each task as work lands.

- [ ] **P14.1 Define the portable backup format.** Use a versioned local JSON file with five optional sections. Preserve effective rule order, category, pattern syntax, direction and merchant origin, including defaults on a fresh installation.
  - **Verify** Round-trip overlapping rules between two isolated installations. Check first-match priority, refunds, merchant undo and reset. Distinguish absent, empty and unreadable data.

- [ ] **P14.2 Export selected settings.** Add **Backup and restore** in Settings. Preselect categorization rules, merchant groups, recurring payments and budgets. Leave registered accounts unchecked. Export only selected saved preferences and warn that readable JSON can contain personal text.
  - **Verify** Check each section alone and in combination. Require at least one selection. Preserve aliases, pattern decisions and zero limits. Exclude drafts, Private edits, reports, statements and credentials. Check that omitting accounts excludes account details even from pattern references.

- [ ] **P14.3 Validate before preview.** Bound file size and reject unreadable JSON or unsupported formats. Validate each section independently. Disable invalid sections with actionable errors and keep valid sections available.
  - **Verify** Test invalid directions, malformed patterns, duplicate IDs, bad limits and mixed valid and invalid sections. Never silently broaden a rule or apply part of an invalid section. Preview must make no changes.

- [ ] **P14.4 Preview the replacement.** Let users select valid sections for full replacement. Show current and incoming counts. Leave empty sections unchecked and warn how many entries would be cleared if selected. Recalculate missing links whenever selections change.
  - **Verify** Test absent, empty and disabled sections. Show effects on retained patterns as well as imported ones. Keep unmatched budget categories visible for review. Cancellation preserves saved settings and drafts.

- [ ] **P14.5 Confirm and recover safely.** Offer a download of the settings about to be replaced. Revalidate at confirmation and require a fresh confirmation if the impact changes. Apply all selected sections together with recovery for interrupted writes. Keep reset available.
  - **Verify** Test edits in another tab, including changes with unchanged counts. Unrelated edits must survive. Simulate failure after the first write and restart. Verify the original settings remain usable and the recovery file can be restored.

- [ ] **P14.6 Reconnect inactive entries.** In Settings, explain missing references and let users explicitly reconnect affected patterns. Preserve account scope and distinguish confirmed patterns from dismissals.
  - **Verify** Test missing groups and omitted accounts, including identical display names. Inactive patterns neither match nor suppress suggestions. Verify reconnection on a new upload and preserve saved report snapshots.

- [ ] **P14.7 Verify and document Phase 14.** Document the format, privacy warning, replacement rules and recovery steps. Test a complete move between isolated installations and a selective restore on an existing one.
  - **Release checks.** Follow [Checks for every change](#checks-for-every-change). Run the full suite after each code change. Record real browser checks with synthetic data per task, including error paths, keyboard use, console checks, restart, Private isolation and unchanged reports. Follow repository version, lockfile, Ruff and mypy checks.

## Phase 15. Open-source readiness and public launch

**Planned · Medium priority · Backlog 5.3.** Publish reviewed source history and the first standalone LedgerLens release for Windows x64, macOS on Apple Silicon and Linux x64.

Follow [ADR-021](docs/adr.md#adr-021--public-repository-and-private-reporting), [ADR-022](docs/adr.md#adr-022--standalone-desktop-application) and [ADR-023](docs/adr.md#adr-023--release-verification-and-publication). Prepare privately through P15.9. P15.8 can run alongside desktop work after P15.3. Record evidence under each task using [Checks for every change](#checks-for-every-change).

- [ ] **P15.1 Sanitize the public history.** Work in a separate copy. Inventory intended branches and tags. Remove local settings including tracked `data/rules.json`, temporary files, financial records and secrets from reachable history. Check the origin of fixtures and screenshots.
  - **Verify** Audit the proposed refs and their history in a fresh clone. Confirm built-in rules work, saving settings leaves Git clean and the original repository and local files remain intact.

- [ ] **P15.2 Confirm licensing and attribution.** Obtain the owner's choice of license and copyright notice before public access. Review third-party terms and notices for source and bundled components.
  - **Verify** Match the license file, README, project metadata and final packages. Keep publication blocked while licensing or attribution remains unresolved.

- [ ] **P15.3 Rehearse a first contribution.** Document Python and uv setup, hooks, testing, versioning, browser checks and pull requests. Add issue forms, update the PR template and write `SECURITY.md` with private reporting instructions.
  - **Verify** From a clean clone, install locked dependencies, launch locally, import a synthetic statement and rehearse a change. Check that templates request synthetic examples and direct vulnerabilities to private reporting.

- [ ] **P15.4 Validate the desktop runtime.** Test the embedded browser with the local app on all three targets before selecting packaging tools. Preserve the source launcher and its port option.
  - **Verify** Exercise startup without an external browser, a busy port, failed initialization and exit. Check that only loopback is used and closing the app stops its server.

- [ ] **P15.5 Separate packaged resources and user data.** Bundle templates, offline charts and the PDF worker. Keep writable settings, sessions and reports in per-user storage outside the installation.
  - **Verify** Use isolated profiles and a read-only installation. Exercise restart, upgrades, retention and Private cleanup. Confirm saved settings and eligible reports survive upgrades.

- [ ] **P15.6 Keep navigation in one window.** Open internal links in the desktop window. Restore filters and scroll position when returning from Edit rule with Back.
  - **Verify** Exercise Settings, file selection and cancellation, filtered CSV, offline HTML and printing. Back must never reopen expired Private data. Check the source browser workflow too.

- [ ] **P15.7 Package all three desktop builds.** After P15.4–P15.6, build from one revision. Document tested OS versions, runtime requirements and source setup for users without a matching build, including Intel Mac users.
  - **Verify** Launch each package without Python or uv installed. Exercise synthetic CSV, workbook and text PDF imports, report rendering and export. Inspect package contents for private files.

- [ ] **P15.8 Automate contributor checks.** Run pytest, Ruff, mypy, dependency and lockfile validation and sensitive file checks through GitHub Actions on pull requests and release candidates. Keep release permissions out of PR workflows.
  - **Verify** Confirm clean runs on all targets. Demonstrate that a failing test and a synthetic prohibited file each fail the required checks without exposing file contents.

- [ ] **P15.9 Rehearse the release workflow.** Combine P15.7 and P15.8 in a manually started workflow. Check the intended tag, revision, project version and lockfile. Stage all packages, SHA-256 checksums and release notes. Document download verification and possible OS warnings.
  - **Verify** Run packaged startup checks on every target. Test cancellation, missing artifacts and failed checks. A rehearsal publishes nothing. A tag push alone cannot start a release.

- [ ] **P15.10 Open the reviewed GitHub repository.** After P15.1–P15.9, repeat the history, privacy and licensing checks on the final candidate. Publish only reviewed branches and tags. Enable GitHub private vulnerability reporting.
  - **Verify** Check a fresh public clone, contributor workflows, private reporting link and maintainer notifications before releasing binaries.

- [ ] **P15.11 Publish the first official release.** Manually start GitHub Actions on the approved revision. Require all automated checks and three successful builds. Verify SHA-256 checksums and GitHub attestations for each final package against the official repository.
  - **Windows review.** Manually test the exact Windows package with isolated synthetic data. Record imports, reports, Back, exports, Settings, Private mode and shutdown results against its checksum. Repeat affected checks and approval after a rebuild.
  - **Release checks.** Block publication on failed or missing evidence. After explicit maintainer approval, publish the reviewed files on GitHub Releases. Download and verify them again and check source links and release notes.

## Phase 16. Flexible reporting cycles

**Complete in 1.6.12.** Choose Calendar Month, Budget Month or Salary-to-Salary inside a generated report. Calendar Month remains the default. Budget Month works independently of the category limits in Phase 13.

Follow [ADR-034](docs/adr.md#adr-034--reporting-periods-and-salary-allocation) and [ADR-035](docs/adr.md#adr-035--report-preferences-and-offline-copies). Phase 16A establishes salary eligibility and period totals. Phase 16B calculates allocations and cycle boundaries. Phase 16C adds dashboard controls and per-report preferences. Phase 16D preserves those choices in exports and verifies the complete workflow.

### 16A. Salary rules and financial checks

**Complete in 1.6.9.** The full suite passed on Python 3.14.2 with 375 pytest tests and 24 Playwright tests in Microsoft Edge. The shared pytest temporary directory denied access on the initial run. Both suites passed with fresh isolated directories and no unexpected browser console errors. Ruff formatting and lint, Prettier, mypy, JavaScript syntax and `uv lock --check` passed.

- [x] **P16.1 Define reporting periods and reconciliation tests.** Encode the financial rules in ADR-034 as independent synthetic examples. Keep one confirmed transaction set and calculate in integer paise.
  - **Verify** Across the report, budget income plus the next-month allocation equals actual income plus manual opening salary. Each income credit counts once. Check transfers, refunds, zero income and the example below.
  - **P16.1 verification.** Template 27 retains each row's reference, order and posting date. Filtered totals and period summaries use the same integer-paise arithmetic. In Edge, `test_salary_and_reconciliation` uploaded the December example and supplied explicit period memberships independently of the 16B allocation rules. It verified ₹40,000 calendar savings and cash flow, ₹35,000 budget savings and ₹85,000 allocated to January. Mixed rows reconciled to the paise with each reference counted once. Also checked a payday split, refunds, transfers and an unavailable savings rate for zero income.
- [x] **P16.2 Recognize Salary credits.** Requires P16.1. Match explicit salary descriptions before broad built-in Income rules. Preserve custom rule order and make Salary available for manual review even with older rules. Only positive Salary credits treated as income qualify.
  - **Verify** Exercise Settings, review and regeneration with default and custom rules. Check ordinary income, debits, refunds and transfers. Preserve classifications in existing reports until edited.
  - **P16.2 verification.** Categorizer tests cover ordinary NEFT income, explicit salary credits, debits and reversals. The paired bank fixtures now expect Salary for explicit payroll credits. In Edge, `test_legacy_salary_review` changed priority in Settings and confirmed that resetting rules left an existing report unchanged. Inline correction survived regeneration and reopening without rewriting custom rules. `test_salary_review_with_missing_rule` assigned Salary through uncategorized review with an empty rule set. Changing treatment to transfer or refund removed eligibility. The server rejected Salary as a refund category.

### 16B. Period calculations

**Complete in 1.6.10.** On Python 3.14.2, all 375 pytest tests and 30 Playwright tests in Microsoft Edge passed in isolated directories with no unexpected console errors. Two browser checks initially ran before the report scripts finished loading. Both now wait for the first transaction row, and both full suites passed on rerun. Ruff formatting and lint, Prettier, mypy, JavaScript syntax and `uv lock --check` passed. A separate run with 500 synthetic ledgers checked row membership, allocation and inclusive cycle dates.

Template 28 embeds both calculations in the report. They share the same primary payday for each month. Only Budget Month applies individual allocation choices and manual opening salary. Browser checks use the upload, date filter, confirmation and table controls, then exercise the calculations directly in the generated report. The view switcher and saved choices belong to 16C.

- [x] **P16.3 Allocate Budget Month income.** Select the last eligible credit each month by default, breaking same-day ties by confirmed row order. Allow a different primary payday and individual choices for additional credits. Move selected credits forward one month. Keep expenses on bank dates. Offer a labelled opening salary when prior pay is missing. Show amounts beyond the report in a separate next-month summary.
  - **Verify** Test a December-only upload and an import filtered to December, year rollover, split pay, changing the primary credit and reversing allocations. Reject negative, malformed and sub-paise opening amounts. Check P16.1 after every edit.
  - **P16.3 verification.** Both paths in `test_december_budget` produced ₹35,000 December budget savings and ₹85,000 allocated to January, with calendar savings unchanged at ₹40,000. `test_split_salary_allocations` checked confirmed row order after table sorting, primary changes, individual moves and reversals, refunds, invalid choices and opening amounts. Each edit reconciled income to the paise and preserved every row reference, amount and bank date.
- [x] **P16.4 Calculate Salary-to-Salary periods.** Include the full payday through the day before the next primary payday. Label leading and trailing fragments Partial and exclude them from averages and comparisons by default. Flag a skipped payday month as an extended cycle and exclude it from regular averages. Allow a date correction inside the gap without adding income.
  - **Verify** Cover early paydays, same-day purchases, leap years, missing paydays, duplicate or out-of-range corrections and uncertain coverage. Show partial figures even when no complete cycle exists.
  - **P16.4 verification.** `test_payday_boundaries_and_corrections` checked same-day purchases, early pay, refunds, a skipped February, average and comparison eligibility, and a leap-day correction without added income. Invalid dates, duplicate months and corrections outside a gap were rejected. `test_partial_payday_figures` retained both fragments when only one payday was present and disabled cycles without a payday. `test_quiet_months_between_paydays` split two missing months across a year boundary without inventing transactions or assuming full coverage.

### 16C. Dashboard and saved reports

**Complete in 1.6.11.** On Python 3.14.2, all 377 pytest tests and 35 Playwright tests in Microsoft Edge passed with isolated directories and no unexpected console errors. The first full browser run timed out waiting for the private PDF password prompt during concurrent testing. The full browser suite passed on its own with the same timeout. Ruff formatting and lint, Prettier, mypy, JavaScript syntax and `uv lock --check` passed.

Template 29 keeps Calendar Month as the default. The controls above the totals switch the existing report without another upload. Paydays and allocations expand in Budget Month. Show amounts to enter or clear a manual opening salary. Salary-to-Salary shows the actual date range and status of each cycle, with an option to split an extended cycle.

Standard reports save revisioned preferences with the session, preserving its retention date. Private reports use only session memory. A category or treatment change removes invalid choices, retains independent choices and warns the user. Reopening a legacy report starts in Calendar Month.

- [x] **P16.5 Switch views in the report.** Requires P16.3 and P16.4. Enable Salary-to-Salary for multi-month reports with a qualifying payday. Explain unavailable options. Update income, net expenses, savings, savings rates, charts, tables and drill-downs together. Retain actual cash flow by bank date.
  - **Verify** Switch repeatedly without re-uploading. December budget income includes the allocated November salary without November purchases. Show manual adjustments separately. Check zero-income rates, no empty future month and unchanged Calendar Month results for businesses without salaries.
  - **P16.5 verification.** In Edge, `test_period_dashboard_and_drill_downs` selected the December income bar and found only the November salary. The savings drill-down included December rent, excluded November purchases and kept bank dates. The table showed ₹35,000 savings and a 43.8% rate. The allocation to January stayed outside the chart and table. The December-only example in `test_period_opening_and_retry` showed ₹35,000 savings, ₹40,000 cash flow and a separate opening adjustment with no fabricated bank row. Also checked zero income, masking, mobile layout and invalid opening amounts. The chart test now clicks through Plotly’s pointer layer. A business report without salary exposed a minus-sign formatting difference. After aligning the signs, switching back restored the exact Calendar Month table.
  - **P16.5 follow-up (1.6.16).** Report template 31 explains each missing Salary-to-Salary requirement on hover or keyboard focus and keeps the existing inline hint. Edge verified one month, no qualifying payday, both conditions together, Escape dismissal and immediate activation after a category correction. A 320 px check caught clipping below the control. The tooltip now opens above it when needed, also verified in a 320 × 550 offline copy. All nine reporting-cycle browser tests passed. All 377 default tests, Ruff, mypy, Prettier, JavaScript syntax and the lockfile check passed.
- [x] **P16.6 Autosave choices per report.** Requires P16.5. Restore the mode, primary paydays, individual allocations, opening amount and corrected boundaries. Revalidate after review. Warn on stale choices or failed saves. Keep private choices in memory only.
  - **Verify** Reopen after restart, compare two reports, edit a Salary category, retry a failed save, expire a private session and open an older report. Check isolation and absence of private files.
  - **P16.6 verification.** A separate Edge run stopped and restarted the local server, restored all five choices and retained the final view after nine rapid switches. Browser tests covered a failed save and retry, primary and split pay, leap-day correction and removal, inline reclassification, isolation between reports, legacy template regeneration and private expiry without saved files or financial preferences in browser storage. API tests covered restart, treatment changes, stale revisions, invalid inputs, interrupted replacement, retention and deletion.

### 16D. Exports and release checks

**Complete in 1.6.12.** All 377 pytest tests and 37 Playwright tests in Microsoft Edge passed on Python 3.14.2 with isolated directories and no unexpected console errors. Ruff formatting and lint, Prettier, mypy (36 source files), JavaScript syntax and `uv lock --check` passed.

Template 30 includes the selected cycle in the print header and holds the cycle and visibility controls steady during PDF preparation. Download HTML waits for autosave and checks the report revision before exporting. A failed save or conflicting edit stops the download. Standalone copies contain the reporting choices and calculations without the session ID or revision. Offline changes last until the copy closes or reloads.

- [x] **P16.7 Preserve the selected view in exports.** Requires P16.6. Embed the current preferences and offline calculations in standalone HTML. Print the selected view with existing visibility controls. Keep original dates in filtered CSV exports.
  - **Verify** Switch views and inspect rows offline. Compare printed totals with the dashboard. Check masked charts, labels, adjustments and allocation summaries for leaks. Verify full exports and CSV dates.
  - **P16.7 verification.** In Edge, `test_period_budget_print_and_pending_download` filtered an upload to December and downloaded during an opening salary save. The full PDF matched the example below, including the 43.8% savings rate and both transactions despite an active filter. Direct printing and Download PDF hid monetary labels, adjustments, allocations, rates and transactions when masked. Visual inspection confirmed that the chart retained its bars without currency ticks. The API tests rejected stale revisions and verified the exported choices after restart and treatment review. A separate two-tab Edge check confirmed that a stale download returned HTTP 409 and prompted a reload. The new download then opened in Salary-to-Salary. The dashboard and offline copy fit a 390 px viewport.
- [x] **P16.8 Exercise the complete workflow.** Requires P16.7. Automate synthetic uploads, filtering, review, cycle changes, reopening, private expiry and exports in isolated directories.
  - **Verify** Compare results with independently calculated examples. Run the full pytest and browser suites and exercise affected controls in a real browser. Check console errors, fix regressions and repeat affected checks.
  - **P16.8 verification.** `test_period_offline_snapshot_and_csv` reclassified a credit, changed the primary payday, allocated split pay, entered opening pay and added a leap-day boundary. After reopening and downloading, all three views worked offline without HTTP requests. The corrected schedule showed ₹460.03 in savings for the cycle starting January 28. February budget income exported as two January credits totalling ₹500.03 with their original dates. Reloading discarded offline edits and the original report remained unchanged. `test_period_private_expiry` verified that expiry removed access and left no app files while an explicit download remained usable.
- [x] **P16.9 Document and verify the release.** Requires P16.8. Explain the three views, opening pay, partial periods and offline limitations in the README.
  - **Verify** Review task evidence, version and lockfile consistency, formatting, lint and type checks. Record outcomes before marking the phase complete.
  - **P16.9 verification.** The [reporting cycle guide](README.md#choose-a-reporting-cycle) covers paydays, missing pay, partial and extended cycles, saving, export privacy and offline limits. `pyproject.toml` and `uv.lock` both specify 1.6.12.

**Synthetic December example.** A December-only report has ₹80,000 manual opening salary, ₹45,000 net expenses and a ₹85,000 salary on December 31. With no other transactions, Budget Month shows ₹35,000 savings and ₹85,000 allocated to January. Calendar Month shows ₹40,000 savings. Net cash flow stays ₹40,000 in both views.

## Later backlog

These items retain their original IDs. They can be scheduled separately after the reliability and redesign work.

Item **4.1** moved to [Phase 10](#phase-10-spending-comparisons) as P10.1–P10.6.

Item **4.5** moved to [Phase 11](#phase-11-merchant-grouping) as P11.1–P11.7.

Item **4.2** moved to [Phase 12](#phase-12-recurring-payments-and-subscriptions) as P12.1–P12.8.

Item **4.3** (monthly category budgets) moved to [Phase 13](#phase-13-retrospective-category-budgets) as P13.1–P13.7.

Item **5.1** moved to [Phase 14](#phase-14-rule-backup-and-restore) as P14.1–P14.7.

Item **5.3** moved to [Phase 15](#phase-15-open-source-readiness-and-public-launch) as P15.1–P15.11.

- [ ] **5.4 OFX evaluation.** Document use cases, sample availability, maintenance, privacy and dependency risks. Record a decision and require fixtures and regression tests before claiming support. Excel is the first priority in Phase 1A.

- [ ] **5.5 Local OCR for bank statements.** After Phase 9, revisit [ADR-008](docs/adr.md#adr-008--local-text-pdf-extraction-and-password-handling) for scanned and mixed-page PDFs. Evaluate recognition errors in amounts and signs and how users can verify uncertain rows before analysis.

## Development maintenance

- [x] **M4 Organize application modules.** Group Python modules by responsibility and preserve the application launcher, storage locations, template hierarchy and PDF subprocess behavior. See [ADR-014](docs/adr.md#adr-014--application-package-organization).
  - Moved fourteen modules into `app/statements/`, `app/categorization/`, `app/analysis/` and `app/web/`. Updated internal imports, tests, example scripts, contribution guidance and shared project paths. Retained `app.fast_api:app` and `python -m app`. Added a regression test for the root data, upload, report, session and template paths.
  - Verification: **334 pytest tests passed**, Ruff passed, mypy passed across 36 source files, and offline lockfile validation passed. The test run emitted an existing invalid-escape warning in a regex test. Project and lockfile version increased to **1.5.7**.
  - Both example scripts ran against the documented synthetic fixture in the isolated copy. The report example completed with UTF-8 output enabled for the redirected Windows terminal and generated the expected ₹65,000.00 income and ₹3,250.00 expenses.
  - Microsoft Edge through Playwright ran the actual launcher in an isolated copy. The mixed synthetic CSV, XLSX and PDF preview included nine transactions and a date filter that excluded every row disabled confirmation. Clearing the filter restored confirmation. The report rendered four charts and the expected ₹66,100.25 income, ₹3,385.25 expenses and ₹62,715.00 net. Category correction, filtered CSV export, offline HTML, saving rules and registering accounts, reopening and deleting a Standard report, and importing and ending a Private PDF report all passed. Local rules and sessions used the isolated project directories, and Private mode left no saved artifacts. No browser console or page errors were observed.

- [x] **M3 Organize page assets.** Keep CSS and JavaScript in separate folders while preserving embedded page behavior and offline reports ([ADR-001](docs/adr.md#adr-001--local-deterministic-application-architecture)). Preview, settings, shared and report assets have been moved and their loaders updated. Verification: 326 pytest tests passed after the moves, including page asset embedding and offline Plotly coverage; `uv lock --check --offline` passed. A synthetic private preview, settings conflict check and generated report were exercised in the browser with no console errors; the HTML download succeeded. The user confirmed the downloaded report looked good after the offline viewing check.

- [x] **M2 Import and settings readability.** Present preview totals, detected columns and balance reconciliation as labeled figures; simplify row accounting and improve sample table separation. Separate rule conflicts into readable list items. Verification: 326 pytest tests and `uv lock --check --offline` passed after the asset changes. Browser checks covered synthetic private CSV preview, row breakdown, mapping controls, date filtering, invalid date feedback, cancellation, settings conflict results, narrow preview and settings layouts, and a generated private report; no console errors.

- [x] **M1 Version bump enforcement.** The local pre-commit hook compares staged changes under `app/` with `HEAD`, requires a higher project version, and checks that staged `uv.lock` matches. Documentation and test-only changes do not trigger a bump. The hook requires installation per clone and can be bypassed. Verification: **324 pytest tests passed**, including temporary-Git-index regressions for missing and unstaged bumps, mismatched lockfiles, decreases and deletions; pre-commit `--all-files`, Ruff and mypy passed. No application browser workflow changed.

- [x] **M5 Rebrand the analyzer as KaasLens.** Use KaasLens across the launcher, API, pages, reports, project metadata and documentation. Preserve local storage and refresh cached reports from saved sessions without extending retention. See [ADR-015](docs/adr.md#adr-015--kaaslens-branding-and-report-compatibility).
  - Version **1.5.8**. All 334 pytest tests passed with one existing invalid-escape warning. Ruff, mypy (36 files) and uv lock validation passed.
  - Playwright in Edge against an isolated copy confirmed that invalid synthetic rows blocked confirmation. A clean CSV opened the branded dashboard. Verified titles on import, report, review, treatment, accounts and settings, refreshed the import screenshot and opened the downloaded `kaaslens-report.html` offline. No console or page errors observed.

- [x] **M6 Refresh the KaasLens logo and shared navigation.** Version **1.5.9** uses the same chart and lens for the header and favicon. Template 15 refreshes saved reports through the existing [ADR-015](docs/adr.md#adr-015--kaaslens-branding-and-report-compatibility) mechanism.
  - All 334 tests passed with a fresh pytest temporary directory. Ruff, mypy and uv lock validation passed.
  - Playwright in Edge checked widths from 320 to 1340 px, keyboard focus, Back, unsupported files, selection retention between Import and Recent reports, a synthetic CSV preview, report reopening, review, treatment, accounts, settings and offline HTML. No console or page errors.

- [x] **M7 Support development reload in the launcher.** Version **1.5.10** adds optional `--reload` with either the default port or `--port`. Normal startup remains unchanged.
  - 336 pytest tests passed. Ruff, mypy and uv lock checks passed. Background runs detected edits but stalled on restart. In a PowerShell terminal, changing a Python file in an isolated copy restarted the worker on the selected port. Edge opened Import and Accounts after restart without console or page errors.

- [x] **M8 Speed up transaction exploration.** Version **1.5.11** and report template 16 show 50 rows per page with page selection, compact mobile filters and a summary of all matches. Sort, search and CSV span pages. Print includes every transaction per [ADR-012](docs/adr.md#adr-012--offline-and-filtered-report-exports).
  - 337 tests passed, including preservation of nonzero source indices. Ruff, mypy and uv lock checks passed. Edge with an isolated synthetic import verified empty results, category correction on page two, dashboard drill-down, 62 filtered CSV rows, all 63 rows at print time, restored pagination, offline HTML and 320–1280 px layouts without console or page errors.
  - Local 5,000-row synthetic standalone report, three Edge runs, measuring handler time through synchronous layout. Description sort fell from 313–405 ms to 11–18 ms and clearing a search from 256–337 ms to 11–15 ms. Warm Python rendering fell from about 1.0 s to 0.25 s. These measurements exclude import and analysis.
- [x] **M9 Keep Settings drafts when reset fails.** Version **1.5.12** checks the reset response before replacing edits, distinguishes a reload failure and removes a duplicate conflict check.
  - 337 tests passed. Ruff, mypy and uv lock checks passed. Isolated Edge testing reproduced false success on a simulated HTTP 500, then verified draft retention and a successful retry with one conflict check.

### Review, reporting and settings

- [x] **M10 Profile large review queues.** Version **1.5.121** shares category options, pages 50 transactions at a time and keeps pending edits across page and description changes. With 2,000 invented uncategorized rows, HTML fell from 2,219,895 to 276,275 bytes in the initial comparison. Median route rendering with session loading excluded fell from 914 ms to 25 ms over three local runs per version.
  - Verified 116 uncategorized rows in Edge, including edits on two pages, empty search, failed save, retry and both corrections on the dashboard.
- [x] **M11 Profile offline report startup.** Versions **1.5.122–1.5.123** defer chart creation until near the viewport and build transaction cells on demand. Report template 18 retains [offline and filtered exports](docs/adr.md#adr-012--offline-and-filtered-report-exports).
  - Three offline Edge loads per version at 1280 × 850 with 5,000 synthetic transactions. Median navigation load event fell from 908 ms to 229 ms. Median time until the monthly plot was detected fell from 968 ms to 331 ms. Two of four charts rendered initially. File size fell from 7.37 MB to 6.58 MB. These local measurements exclude import and analysis.
  - Verified offline chart selection and preparation of all chart images for PDF, CSV with all 62 matching rows, native print with all 63 rows, filter restoration, category edits and offline paging.
- [x] **M12 Improve the rule editor.** Version **1.5.124** adds category and pattern search, expansion of matching rules, draft indicators, discard warnings and stale check protection. Verified successful and failed saves, additions, search with no matches, cancelled and confirmed reload, and failed and successful reset.
- [x] **M13 Search saved reports.** Version **1.5.125** shows statement periods, transaction counts and dashboard totals. Search includes older reports on demand. See [ADR-024](docs/adr.md#adr-024--saved-report-summaries). Verified search beyond ten entries, failed load and retry, deletion, exclusion of Private reports, legacy sessions and updated treatment totals.

**Verification for M10–M13.** 339 pytest tests passed. Ruff, mypy and offline lock validation passed. Browser checks used isolated synthetic data in Edge at widths from 320 to 1280 px with no unexpected console or page errors.

- [x] **M14 Simplify import and report review.** Version **1.5.126** highlights the next available import action, keeps privacy choices visible and groups optional settings and routine checks under expandable headings. Report template 19 marks selectable totals. Transaction reviews adapt to small screens and enable saving after a change. See [ADR-007](docs/adr.md#adr-007--standard-and-private-analysis-lifecycles) and [ADR-012](docs/adr.md#adr-012--offline-and-filtered-report-exports).
  - Verified 339 pytest tests with a fresh temporary directory, Ruff, mypy and offline lock validation.
  - Checked isolated synthetic statements in Edge at 320, 390, 820 and 1280 px. Verified file and date errors, blocked confirmation and skipping a flagged row, private session closure, saved history search and reopening, account and rule edits, conflict details, retention, category and refund changes, dashboard filters, filtered CSV and offline HTML chart selection. The print preparation check intercepted the print dialog and confirmed all four charts and ten rows with a filter active. No unexpected browser errors.

- [x] **M15 Hide report totals by default.** Version **1.5.127** and report template 20 show dots for recent report amounts and dashboard summary figures. Each page has a Show totals / Hide totals button. See [ADR-025](docs/adr.md#adr-025--on-screen-summary-privacy).
  - Verified 341 pytest tests, Ruff, mypy, offline lock validation and whitespace checks.
  - Checked isolated synthetic reports in Edge at 320, 390, 820 and 1280 px. Verified empty history, search and loading all 12 reports while hidden and revealed, keyboard toggling, the accessibility tree, zero income, transaction drill-down, reload, reopening and Back, Private reports, offline HTML and print media styles.

- [x] **M16 Mask amounts across the report.** Version **1.5.128** and report template 21 extend the toggle to all report amounts outside the transaction table. Chart shapes, category shares, dates and counts remain visible. Print follows the toggle. See [ADR-026](docs/adr.md#adr-026--report-amount-visibility).
  - Passed 342 pytest tests, Ruff, mypy, offline lock validation and whitespace checks.
  - Checked synthetic data in Edge at 320, 390, 820 and 1280 px. Verified Recent reports, Standard, Private and offline dashboards, keyboard reveal, chart labels and hovers, drill-down, filtered totals, category correction, reload and CSV. Checked both print states with four chart images and ten rows. Verified generated PDFs kept the ten transaction amounts and masked dashboard amounts when hidden.

- [x] **M17 Omit transactions from masked PDFs.** Version **1.5.129** and report template 22 label the PDF as Masked or Full. Hidden amounts exclude the entire transaction section from print. Full PDFs include all rows regardless of the on-screen filter. Updated the README dashboard and import screenshots with synthetic data. See [ADR-027](docs/adr.md#adr-027--masked-and-full-pdf-exports).
  - Passed 343 pytest tests, Ruff, mypy, offline lock validation and whitespace checks.
  - Checked Edge at 320, 390, 820 and 1280 px. Extracted text from Standard, re-masked, Private and offline PDFs and found no transaction table or currency amounts. The full PDF included all 60 synthetic rows with one row selected by search. Verified four print images, control locking, failed chart preparation and retry, and restoration of the filtered screen.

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

# KaasLens architecture decision records

These records capture architectural decisions for planned and completed work. The [roadmap](../roadmap.md) retains task status, acceptance criteria, implementation history, and verification evidence.

Use stable ADR identifiers. Add a record for a significant new decision or change to an existing one. Record its status (Proposed, Accepted, or Superseded), related roadmap tasks, context, decision, rationale, alternatives considered when known, and consequences. When a decision changes, link the replacement and mark the original Superseded. Historical decisions use the phase in which they were recorded instead of an invented decision date.

## ADR-001 — Local, deterministic application architecture

- Status: Accepted
- Related work: [Roadmap overview](../roadmap.md), [Phase 6](../roadmap.md#phase-6-dashboard-and-application-redesign)

**Context and decision.** KaasLens analyzes personal financial data on the user's computer. Keep processing local and categorization deterministic and rule based. Retain static HTML application pages with browser-side FastAPI calls, Jinja2 report rendering, and inline Plotly charts.

**Rationale and alternatives.** The existing local stack supports the required workflow and offline reporting. Hosted accounts, remote analysis, paid APIs and LLMs are outside the chosen architecture.

**Consequences.** Reports can be viewed offline. Editing requires the running application. Financial data and identifiers remain local.

## ADR-002 — Bounded Excel readers

- Status: Accepted
- Related tasks: [P1A.1–P1A.3](../roadmap.md#phase-1a-excel-imports-for-indian-banks)

**Context and decision.** Support native `.xlsx` and legacy `.xls` statements, including those from previously unlisted banks. Select [openpyxl 3.1.5](https://pypi.org/project/openpyxl/) (MIT, 2024 release) and [xlrd 2.0.2](https://pypi.org/project/xlrd/) (BSD, 2025 release). Both are established pure-Python packages with infrequent releases and were tested on Python 3.14.2. Manage and lock dependencies with `uv`.

**Rationale and alternatives.** The readers provide control over workbook traversal and resource consumption. Calamine was considered, but its [dense range allocation issue](https://github.com/tafia/calamine/issues/693) favored bounded Python readers.

**Consequences.** Use openpyxl read-only cached-value loading, disable external links and enable `defusedxml` for XML protection. Load xlrd workbooks one sheet at a time with ragged rows and ignore macros. Enforce upload, sheet, row and cell limits, plus expanded ZIP limits for XLSX. Encrypted workbooks are unsupported. The legacy `xlwt` writer is restricted to synthetic test fixtures. [Openpyxl memory guidance](https://openpyxl.readthedocs.io/en/stable/optimized.html).

## ADR-003 — Shared statement normalization and layout detection

- Status: Accepted
- Related tasks: [P1A.3](../roadmap.md#phase-1a-excel-imports-for-indian-banks), [P1B.2–P1B.5](../roadmap.md#phase-1b-reliable-csv-imports-and-totals), [P2.2–P2.3](../roadmap.md#phase-2-review-and-confirm-transactions), [P4.1](../roadmap.md#phase-4-text-pdf-imports)

**Context and decision.** Different banks and file formats need consistent transaction semantics. Detect layouts using shared column aliases in `app/const.py` and normalize through `app/statements/statement_rows.py`. Preserve date, description, signed amount and type, plus source provenance. Apply one detected encoding and delimiter per CSV. Recognize metadata, repeated headers, opening balances and footer rows. Account for every candidate and collect its issues and physical source position.

**Rationale.** Shared normalization supports previously unseen layouts and reduces format-specific inconsistencies. Recognized structures can be accepted automatically, while uncertain or competing fields require explicit user mapping.

**Consequences.** CSV, Excel and text PDF use common normalization, reconciliation and review semantics. Day-first is the default for ambiguous numeric dates. Consistent unambiguous month-first evidence overrides it, mixed conventions are flagged, and explicit year-first dates and common timestamp forms are supported. Malformed CSV records can resume at later transaction-shaped records; invalid-only Excel worksheets remain available for review.

## ADR-004 — Signed money, paise precision and full-statement reconciliation

- Status: Accepted
- Related tasks: [P1B.3–P1B.7](../roadmap.md#phase-1b-reliable-csv-imports-and-totals)

**Context and decision.** Statement labels and category names can be misleading. Signed amounts determine cash direction independently of categorization. Use decimal normalization and integer paise arithmetic, render monetary values to two decimal places, and sort actual dates before formatting. Reconcile complete statements before filtering by date.

**Rationale.** Reliable balance evidence can resolve uncertain direction and identify reversed debit/credit labels. Unresolved direction could otherwise produce incorrect totals.

**Consequences.** Accept conventional DR/CR semantics without balances, reverse both split columns when consistent contrary balance evidence warrants it, and resolve missing direction indicators using exact balance transitions where possible. Contradictory or unresolved signs require review and block totals. Balance discrepancies are reported. Exports use signed two-decimal amounts and ISO dates.

## ADR-005 — Revisioned, memory-backed import review

- Status: Accepted
- Related tasks: [P2.1–P2.3, P2.5–P2.6](../roadmap.md#phase-2-review-and-confirm-transactions)

**Context and decision.** Imports may contain uncertain mappings, invalid rows or overlaps. Keep immutable source rows, normalized candidates and pending changes in bounded process memory through `app/statements/import_review.py`. Use a preview ID and exact revision for every edit and confirmation. Keep direct upload analysis available for existing callers, with the same review gates.

**Rationale.** Parsing once enables correction and sheet selection without rereading the source. Revision checks ensure the confirmed data matches the reviewed data.

**Consequences.** Stable source identities permit corrections, skips and restoration. Revalidate and deduplicate before date filtering and count corrected rows once. Reports retain reviewed counts and skipped entries. Allow four active previews, 100,000 source rows, 500,000 cells and 20 million text characters per preview. Expire previews after 15 minutes idle, and clear them on cancellation, successful confirmation, startup and shutdown. Invalid edits preserve the revision, stale requests return HTTP 409, expired previews return HTTP 410, and failed confirmation remains retryable. Individual failed files can be replaced or removed without losing successful files.

## ADR-006 — Evidence-based overlap removal

- Status: Accepted
- Related tasks: [P2.4](../roadmap.md#phase-2-review-and-confirm-transactions)

**Context and decision.** Overlapping statements may contain copies as well as genuine repeated payments. Automatically remove copies only with explicit institution and full account evidence, matching reference, date and signed amount, compatible known running balances, and at most one matching entry per source.

**Rationale and alternatives.** File name, size or equal amount alone provides insufficient identity evidence. Weaker evidence calls for a user decision.

**Consequences.** Same-name and same-size files can be imported. Preserve genuine repeated payments and both sides of transfers. Keep unresolved overlaps available until the user explicitly chooses which entries to retain.

## ADR-007 — Standard and Private analysis lifecycles

- Status: Accepted
- Related tasks: [P3.1–P3.5](../roadmap.md#phase-3-standard-and-private-modes), [P6.5](../roadmap.md#phase-6-dashboard-and-application-redesign)

**Context and decision.** Give users a choice between saved and temporary analysis before upload. Standard is the default and retains local reports, sessions and recent history. Private holds confirmed data and rendered HTML in process memory. Separate report rendering from disk writing. Both modes parse bounded uploads in memory and permit explicit HTML, CSV and printable PDF downloads.

**Rationale.** Users can choose retention while using the same analysis and report generation logic.

**Consequences.** Standard retention is configurable in `data/settings.json`, defaulting to 180 days and enforced during startup and normal access using session modification time. Refreshing a report template preserves its age. Cleanup targets app-owned artifacts only. Private responses use `Cache-Control: no-store`, have a four-report capacity and expire after 15 minutes of server-request inactivity. Explicit exit and restart release memory; Private creates no saved report, session, history, automatic rule or account registration. Explicit downloads persist at the chosen destination. Local JSON settings and rules are excluded from Git. Statement content, credentials and sensitive parser diagnostics stay out of logs.

## ADR-008 — Local text PDF extraction and password handling

- Status: Accepted
- Related tasks: [P4.1–P4.3](../roadmap.md#phase-4-text-pdf-imports)

**Context and decision.** Select [pdfplumber 0.11.11](https://pypi.org/project/pdfplumber/) (MIT, November 2026, tested on Python 3.14), using [pdfminer.six 20260107](https://github.com/pdfminer/pdfminer.six/releases/tag/20260107). Extract selectable text and coordinates locally in a disposable child process with a 25-second timeout and suppressed reader diagnostics. Use shared normalization. Prefer recognized ruled-table physical cell boundaries and match continuation tables by column borders, including tables without repeated headers; coordinate-based detection covers unruled layouts.

**Rationale.** Word coordinates support page and line provenance, split descriptions and variable column layouts. The selected reader supports local password unlocking. The pdfminer release fixes earlier unsafe CMap deserialization advisories, though [LZW](https://github.com/advisories/GHSA-92fw-5x7q-93gm) and [ASCII85](https://github.com/advisories/GHSA-vm9j-rg47-hq76) denial-of-service advisories were documented at selection time.

**Consequences.** Limit inputs to 10 MiB, 200 pages, 500,000 extracted characters, 50,000 physical text lines and 128 columns. Expanded stream memory consumption before extraction limits remains a reader limitation. ReportLab is a development dependency for invented fixtures. Reject corrupt, unreadable, inconsistent-page-count and image-dominated inputs. OCR is outside this release. Potential transactions outside a recognized table and ambiguous records require review. Prompt only for locked PDFs; retain encrypted bytes temporarily for retries, send the password to the worker through stdin and discard it after extraction. Release encrypted input after successful unlock; removal, replacement, expiry and cancellation also clear it. Confirmation uses the preview ID and revision without requesting the password again. Neither mode saves original or decrypted PDFs or passwords.

## ADR-009 — Explicit ownership and internal transfers

- Status: Accepted
- Related tasks: [P5.1–P5.3](../roadmap.md#phase-5-accounts-transfers-and-refunds)

**Context and decision.** Users can register owned accounts optionally in local `data/accounts.json`, using stable IDs, nicknames, banks and masked numbers. Require explicit statement or worksheet assignment. Recognize a transfer before date filtering when unique references and equal opposite amounts match across explicitly assigned distinct owned accounts within three days.

**Rationale.** Account registration enables ownership evidence. An amount or masked number alone cannot establish ownership or identity. Same-day amount matches without reliable references and repeated nearby references require user confirmation.

**Consequences.** Analysis works without registration, using an Unassigned group. Registrations can be edited and removed independently of saved reports and rules, while historical reports retain selected account labels. Both selected transfer entries remain visible. Manual treatment and undo support a transfer with one side present or without registration.

## ADR-010 — Separate cash flow and financial treatment

- Status: Accepted
- Related tasks: [P5.3–P5.6](../roadmap.md#phase-5-accounts-transfers-and-refunds)

**Context and decision.** Use one confirmed transaction set for cash flow and financial summaries. Cash flow includes all selected signed entries, grouped by account and in total. Financial treatment is independent of cash direction and ordinary category. Exclude internal transfers from income and expense. Apply refunds and reversals in their receipt month and retain original purchase rows.

**Rationale.** Account-to-account movement is part of cash flow, while financial savings should reflect income and net expenses. Refund timing matters for period-based reporting.

**Consequences.** Show gross expenses, refunds and signed net expenses separately. Explicit refund or reversal terms on a credit suggest refund treatment, merchant rules suggest an expense category, and unmatched refunds use Unallocated refunds. Treatment and refund category are editable. Savings equals income less net expenses; savings rate requires positive income. Transfer-only months retain zero financial totals, and refund-only months may have negative net expense. The expense pie chart uses gross expenses, while category bars, daily trend and monthly expenses use signed net amounts. Transactions and exports retain account and treatment.

## ADR-011 — Ordered, direction-scoped merchant rules and individual corrections

- Status: Accepted
- Related tasks: [P3.2–P3.3](../roadmap.md#phase-3-standard-and-private-modes), [P6.4–P6.6](../roadmap.md#phase-6-dashboard-and-application-redesign)

**Context and decision.** Allow correction of any individual category and retain the current row identity, filters and position. In Standard mode, remember a specific merchant and payment direction with rule edit, undo and delete support. Private corrections remain temporary. Preserve first-match priority and all four pattern syntaxes (literal, case-sensitive literal, regex, case-sensitive regex) with credit, debit and both scopes.

**Rationale and alternatives.** Phase 3 initially allowed remembering exact descriptions. Phase 6 refined the approach to merchant-specific, direction-scoped rules to avoid storing full descriptions or personal identifiers and to prevent unrelated payments in the opposite direction from being reclassified.

**Consequences.** A row correction does not reclassify peer rows in the current report. Generic tokens such as UPI require a more specific merchant for a saved rule while the row correction is preserved. Show conflicts through examples and identical patterns, with draft payment checking for more complex overlaps. Preserve unsaved changes on validation errors.

## ADR-012 — Offline and filtered report exports

- Status: Superseded for printing by [ADR-027](#adr-027--masked-and-full-pdf-exports)
- Related tasks: [P5.6](../roadmap.md#phase-5-accounts-transfers-and-refunds), [P6.7](../roadmap.md#phase-6-dashboard-and-application-redesign)

**Context and decision.** Support filtered CSV, standalone interactive HTML with inline Plotly, and full-report print-to-PDF. CSV retains signed two-decimal amounts and escapes spreadsheet formulas. Standalone reports retain charts and drill-downs. Printing covers the full report even when the on-screen transaction table is filtered.

**Rationale.** CSV supports selected transaction analysis, and HTML and printed reports support review away from the running server.

**Consequences.** Clearly label the selection covered by each export. Editing controls require the running app. Prepare chart images for printing and use separate monthly cash flow and financial tables to fit printed pages.

## ADR-013 — Local application launcher

- Status: Accepted
- Related tasks: [P7.7](../roadmap.md#phase-7-compatibility-and-release-checks)

**Context.** Starting the application previously required a long Uvicorn command. Users already need Python and uv, and reports and settings are local files.

**Decision.** Provide `uv run python -m app` as the standard launcher, listening on `127.0.0.1:8000` without development reload. Phase 7 release verification added an optional `--port` argument to use another localhost port when 8000 is occupied.

**Rationale and alternatives.** The existing dependency manager prepares the environment without activation or a container. Docker would add installation and volume management for a single-user local application.

**Consequences.** Startup remains local and uses existing data directories. Development reload remains available through Uvicorn. The launcher does not add network authentication.

## ADR-014 — Application package organization

- Status: Accepted
- Related task: [M4](../roadmap.md#development-maintenance)

**Context.** Statement readers, transaction rules, financial summaries and page rendering grew into fourteen adjacent modules at the application root. The PDF reader also launches a child process, and several modules resolve data or template paths relative to their own file locations.

**Decision.** Organize the modules by responsibility in `app/statements/`, `app/categorization/`, `app/analysis/` and `app/web/`. Retain `app/fast_api.py` as the composition and server entry point, `app/__main__.py` as the launcher, and `app/const.py` for shared limits, aliases, rules and project resource paths. Retain the existing `app/templates/` hierarchy. Resolve local storage paths, template assets and the PDF worker's working directory using the shared project paths.

**Rationale and alternatives.** Responsibility-based packages make the import and report pipeline easier to follow as formats and features expand. Keeping the existing server entry point preserves the documented startup commands. A flat layout becomes harder to navigate as new modules appear; splitting the API into separate routers would also require restructuring its shared state and route logic.

**Consequences.** Internal Python imports and the PDF worker's module name use the new package paths. The application and examples are updated to use them. Saved sessions contain pandas dataframes and ordinary Python metadata, so the session format and existing rules, accounts and history locations are compatible with this relocation. No data migration or additional application dependency is needed.

## ADR-015 — KaasLens branding and report compatibility

- Status: Accepted
- Related task: [M5](../roadmap.md#development-maintenance)

**Context.** The previous name overlaps with other software. Saved HTML embeds the product name and users may retain reports across upgrades.

**Decision.** Use KaasLens for the product and kaaslens for package and download names. Increment the report template version to 14 and retain the existing version marker, session format, storage paths relative to the project and launcher.

**Rationale and alternatives.** Reusing the existing refresh mechanism avoids a bulk rewrite of private reports and preserves expiry times.

**Consequences.** Reopening a stale report with a usable session refreshes its branding. Previously downloaded files remain unchanged.

## ADR-016 — Calendar month comparisons within one report

- Status: Superseded by [ADR-036](#adr-036--spending-comparisons-by-reporting-view)
- Related tasks: [Phase 10, P10.1–P10.6](../roadmap.md#phase-10-spending-comparisons) (backlog 4.1)

**Context.** Users need to understand why spending changed between months. The first and last transactions describe activity, but they cannot establish statement coverage. A date filter can explicitly exclude part of a month. Reports must retain that distinction after corrections, reopening and offline download.

**Decision.** Compare two distinct calendar months from one confirmed transaction set. Import all relevant statements together and use the existing review and [overlap checks](#adr-006--evidence-based-overlap-removal). Keep the comparison independent of transaction table filters. Let users inspect the rows behind each monthly figure.

Carry applied date bounds from both import paths with the analysis. Retain only the coverage evidence needed for the comparison. Do not retain extra source rows or identifiers. Apply the following rules in order to the summary and every category.

| Evidence | Report behavior |
| --- | --- |
| A month has no confirmed rows | Make it unavailable for selection. If fewer than two months remain, explain how to upload statements together. |
| Either month is known to be incomplete, including an explicit midmonth cutoff | Show both months' figures and a warning. Hide all amount and percentage changes, even if the other month has uncertain coverage. |
| Neither month is known to be incomplete, but coverage is uncertain | Show figures and eligible changes with a warning. This includes older sessions without coverage evidence. |
| Both months have established full coverage | Show figures and eligible changes without a coverage warning. |

Follow [ADR-004](#adr-004--signed-money-paise-precision-and-full-statement-reconciliation) and [ADR-010](#adr-010--separate-cash-flow-and-financial-treatment). Calculate in integer paise. Always show purchases, refunds and net spending for each month and category. Subtract refunds in the month received from purchases in the same financial category, allowing negative net spending. Exclude internal transfers from income and spending. Show monthly savings as income less net spending.

An absent category contributes zero in an available month. Where changes are allowed, subtract the baseline from the comparison amount. Divide that difference by the baseline and multiply by 100 only when the baseline is positive. For zero or negative baselines, show the amount change and explain why the percentage is unavailable.

**Rationale and alternatives.** Reviewing statements together preserves the evidence needed to resolve overlaps. Pooling saved reports could double-count transactions because confirmation discards some source identifiers. Custom date ranges would add more period boundaries to interpret. Treating a quiet end to a month as proof of missing data would hide useful comparisons. Showing changes for a known cutoff could misrepresent a partial month as a spending decrease.

**Consequences.** Users with separate reports must upload the relevant statements together. Existing sessions remain readable without a migration. Preserve [Standard and Private lifecycles](#adr-007--standard-and-private-analysis-lifecycles) and [offline export behavior](#adr-012--offline-and-filtered-report-exports). Standalone HTML must support selection and drill-down without external requests. CSV reflects filtered transactions. Printing includes the selected comparison and warnings alongside the full report.

## ADR-017 — Merchant grouping and saved report assignments

- Status: Accepted
- Related tasks: [Phase 11, P11.1–P11.7](../roadmap.md#phase-11-merchant-grouping) (backlog 4.5)

**Context.** Different payment methods and reference numbers can split one merchant across many descriptions. A shared brand can also cover distinct services. Users need to review matches and reproduce a saved report after their preferred grouping changes.

**Decision.** Keep a local collection of stable group IDs, display names and user-approved aliases separate from [category rules](#adr-011--ordered-direction-scoped-merchant-rules-and-individual-corrections). Use deterministic matching on complete merchant names after removing recognized payment prefixes and references. Keep full descriptions, personal identifiers and generic payment terms out of reusable aliases. Preserve original transaction rows.

Suggest new variations in the report. Let users preview and confirm suggestions or create and extend groups from selected transactions. Automatically apply an approved name only when it identifies one group. Flag multiple matches and leave the row ungrouped until a user makes a one-time assignment or the ambiguity is resolved.

| Action | Effect |
| --- | --- |
| Confirm a reusable name in a Standard report | Update that report and reuse the name on future uploads. |
| Rename a group, edit aliases or remove a group in Settings | Update the local collection for future uploads. Existing reports keep their saved assignments until explicitly refreshed. |
| Reopen, correct or export a Standard report | Use its saved group IDs, labels and manual choices. Legacy sessions without assignments start ungrouped. |
| Refresh one saved report | Recompute automatic matches. Restore original grouping for removed matches. Preserve manual assignments by group ID through renames. Leave rows with deleted manual targets ungrouped and flag them for review. Preserve retention age. |
| Use Private mode | Start with saved groups. Keep edits and assignments in that report's memory only and discard them with the session under [ADR-007](#adr-007--standard-and-private-analysis-lifecycles). |

**Financial semantics.** Grouping changes presentation only. Aggregate all eligible transactions across payment methods before ranking. Follow [ADR-010](#adr-010--separate-cash-flow-and-financial-treatment) for purchases and refunds. Exclude income and internal transfers. Calculate signed net spending in integer paise and show all three amounts by merchant and category. Rank by descending net spending by default. Keep ungrouped rows in totals and preserve [Phase 10 comparisons](#adr-036--spending-comparisons-by-reporting-view).

**Rationale and alternatives.** Matching whole descriptions misses changing references. Automatically combining a brand's services can hide distinctions users care about. Confirmed aliases reduce repeat review. Keeping assignments with each report prevents a later mapping change from silently altering an export or a report regenerated after an unrelated correction. Updating every saved report automatically would lose that consistency.

**Consequences.** Older reports can differ until refreshed. Keep the prior report usable after a failed refresh. Carry the resolved merchant name alongside the original description in search, filtered CSV, standalone HTML and full-report printing under [ADR-012](#adr-012--offline-and-filtered-report-exports). Offline drill-downs need only the report's assignments. Omit the local alias collection and editing controls from downloads. Previously downloaded files remain unchanged.

## ADR-018 — Recurring payments and subscriptions

- Status: Accepted
- Related tasks: [Phase 12, P12.1–P12.8](../roadmap.md#phase-12-recurring-payments-and-subscriptions) (backlog 4.2)

**Context.** A statement can show repeated charges without proving a subscription is active. One provider can collect several bills, and routine shopping can resemble a variable bill. Users need to inspect the evidence, correct matches and understand when a payment estimate is uncertain.

**Decision.** Evaluate all confirmed purchases in one report locally under [ADR-010](#adr-010--separate-cash-flow-and-financial-treatment). Exclude income, refunds and internal transfers. Use the report's [Phase 11 merchant assignments](#adr-017--merchant-grouping-and-saved-report-assignments) or reliable exact merchant names. Keep known accounts separate and skip ambiguous merchant identities for automatic matching. Use distinct report rows for inspection. Never count one row in two series or multiple payments in one window as separate cycles.

**Fixed payments.** Require an exact amount in integer paise. Two matching scheduled occurrences are **Possible**, three or more are **Likely**. Keep user confirmation separate from confidence. Flag a different charge at the same merchant on schedule for price review. Only confirmation changes the amount used for future matches. Preserve previous amounts and dates.

**Variable bills.** Users select one payment, choose a frequency and approve suggested matches in the report. On later uploads, match the saved bill without requiring an exact amount. Automatically assign only a unique payment in the window that matches just one bill. Leave competing matches for review and payments outside the window unassigned.

**Schedule.** Use these inclusive windows for both detection and manual setup. Calculate each date from the schedule anchor so posting delays do not accumulate.

| Frequency | Scheduled interval | Days early or late |
| --- | --- | --- |
| Weekly | 7 days | 1 |
| Fortnightly | 14 days | 2 |
| Monthly | 1 calendar month | 3 |
| Quarterly | 3 calendar months | 3 |
| Half-yearly | 6 calendar months | 3 |
| Yearly | 12 calendar months | 3 |

Keep month-end schedules at month-end. If a scheduled day is absent, use the last day of that month and restore the original day when available. Label dates as estimates. Apply [Phase 10 coverage evidence](#adr-036--spending-comparisons-by-reporting-view) to the relevant account and full window, including any part in an adjacent month. Use the statement coverage for the account even when the window crosses a payday. Transaction dates alone cannot establish full coverage.

| Evidence | Report status |
| --- | --- |
| The next window is ahead of the report or still open at its end | **Expected** with the estimated date |
| A closed window has no match and established full coverage | **Possibly stopped** with the missed estimate |
| A closed window has no match and incomplete or uncertain coverage | **Insufficient data** with the missed estimate |
| A payment matches the schedule again after a gap | **Resumed** with the history intact |

**Saved decisions.** Keep confirmed and dismissed patterns locally, scoped to the merchant, schedule, known account and fixed amount where applicable. Store only the matching details and user preferences needed for reuse. Keep transaction evidence within its report. Review suggestions in the report. Manage names, schedules, removals and restored dismissals in Settings.

Apply Settings changes to future uploads. Preserve Standard report snapshots until explicit refresh. Recheck eligibility after corrections. Preserve manual choices on refresh and flag conflicts for review. Keep the prior report on failure and preserve retention age. Legacy reports without recurrence data remain readable. Under [ADR-007](#adr-007--standard-and-private-analysis-lifecycles), Private reports may read saved patterns but discard changes with the session.

**Rationale and alternatives.** Two payments give early notice with limited evidence. Requiring three for every suggestion delays discovery of yearly charges. Automatically accepting amount variations could combine different plans or hide a price rise. Manual setup distinguishes variable bills from shopping habits. Pooling saved reports risks duplicate evidence, and missing payments alone cannot prove cancellation.

**Consequences.** Short histories can yield tentative suggestions. Users may need to resolve conflicts or upload more statements together. Matching changes no financial totals. Under [ADR-012](#adr-012--offline-and-filtered-report-exports), retain offline inspection and full-report printing. Omit editing controls and saved pattern collections from downloads. Filtered CSV contains actual transactions only.

## ADR-019 — Retrospective category budgets

- Status: Superseded by [ADR-037](#adr-037--category-budgets-by-date-range-and-salary-cycle)
- Related tasks: [Phase 13, P13.1–P13.7](../roadmap.md#phase-13-retrospective-category-budgets) (backlog 4.3)

**Context.** Users review statements after spending has occurred. They need to compare a short upload or several months of transactions against category limits without entering transactions regularly or maintaining a history of budgets.

**Decision.** Store only the current independent monthly, quarterly, half-yearly and yearly limits per category in local Settings. A blank value means no limit. Zero is a valid limit. The running app's **Compare budget** action opens a dedicated Budgets page for one report. Calculate on demand from its confirmed transactions and current settings, independent of table filters. Never combine saved reports or persist budget revisions, effective dates or verdicts.

**Coverage.** Reuse [ADR-016](#adr-016--calendar-month-comparisons-within-one-report) coverage evidence and respect import date restrictions. When statement dates are unavailable, suggest the first and last transaction dates and ask the user to confirm or correct them once per active report session. Keep the confirmation in memory. A narrower comparison range can be selected within those dates.

An intentional short range qualifies for a verdict. Confirming the endpoints cannot fill a known gap inside them. Identify missing dates, show available spending and withhold balances and verdicts for affected periods. Offer a covered range instead. Days without transactions alone do not establish a gap.

**Period rules.** Include both endpoints. Use the limit for the selected frequency for each complete standard period. A missing limit leaves spending visible without a balance or verdict.

| Selection | Boundaries and limit |
| --- | --- |
| Monthly (default) | Show each full calendar month separately. Prorate partial months at the edges. If no full month fits, compare the entire short range once. |
| Quarterly, half-yearly or yearly | Count 3, 6 or 12 months from the statement start. Derive each boundary from the original start day, using month end if that day is absent. End each period the day before the next boundary. Show any remainder separately using proration. |
| Custom or partial range | For each month, multiply its monthly limit by included days divided by actual calendar days. Add the exact shares and round once to the nearest paisa. |

For example, May 15 through August 14 is one quarter. The monthly view shows two partial ranges around full June and July. At ₹6,000 monthly, April 16 through May 15 receives ₹3,000 for April plus 15/31 of ₹6,000 for May, totaling ₹5,903.23.

**Financial treatment.** Follow [ADR-010](#adr-010--separate-cash-flow-and-financial-treatment). Calculate actual spending in integer paise as purchases less refunds received in the same category during the period. Exclude income, internal transfers and estimates. Include budgeted categories with no activity. Compare signed actual spending with the limit to determine under, met or over. Remaining is the limit less actual, bounded between zero and the limit. Overspending is the positive excess over the limit, otherwise zero. A net refund stays visible without increasing the limit. Budget calculations never affect transaction totals.

**Rationale and alternatives.** Current settings let users evaluate older statements immediately. Versioned limits and saved verdicts would require tracking prior decisions. Manual limits for each short range would require repeated entry. Calendar-day proration gives a consistent basis for partial periods while independent longer limits accommodate seasonal spending.

**Consequences.** Changing Settings can change a later review of the same statement. Preserve the report, retention age and existing downloads. Under [ADR-007](#adr-007--standard-and-private-analysis-lifecycles), Private sessions can read saved limits but discard all temporary changes on exit or expiry. Keep the comparison action and settings out of standalone downloads and preserve print and filtered CSV behavior under [ADR-012](#adr-012--offline-and-filtered-report-exports).

## ADR-020 — Selective local backup and restore

- Status: Accepted
- Related tasks: [Phase 14, P14.1–P14.7](../roadmap.md#phase-14-rule-backup-and-restore) (backlog 5.1)

**Context.** Users may want to move their preferences to another installation or recover a single collection while keeping newer work elsewhere. Rule order affects categorization. Recurring payment patterns can depend on merchant groups and registered accounts.

**Decision.** Exchange saved preferences through a bounded, versioned JSON file processed locally in Settings. Let users select whole sections independently for export and restore. Require at least one selection. Warn that the file is readable and may contain personal text.

| Section | Export default | Preserve |
| --- | --- | --- |
| Categorization rules | Selected | Effective rules including defaults when applicable, first-match order, categories, pattern syntax, direction and merchant origin under [ADR-011](#adr-011--ordered-direction-scoped-merchant-rules-and-individual-corrections) |
| Merchant groups | Selected | Stable group identities, names and approved aliases under ADR-017 |
| Recurring payments | Selected | Confirmed and dismissed patterns, schedules, amounts where applicable and scoped references under ADR-018 |
| Budgets | Selected | Current category limits for each period, distinguishing zero from unset under [ADR-037](#adr-037--category-budgets-by-date-range-and-salary-cycle) |
| Registered accounts | Unchecked | Local registration and ownership settings under ADR-009 |

**Privacy.** Exclude drafts, temporary Private changes, statements, transaction evidence, reports, sessions and credentials. Use portable references that do not disclose omitted account details. Keep Private changes temporary under [ADR-007](#adr-007--standard-and-private-analysis-lifecycles).

**Validation and preview.** Reject oversized, unreadable or unsupported files before restore. Validate each section independently without silently changing rule scope or dropping invalid entries. Disable invalid sections and explain why. Show current and incoming counts. Leave valid empty sections unchecked and warn before clearing existing entries. Preserve absent, disabled and unselected sections.

**Dependencies.** Recalculate the impact on both incoming and retained patterns against the proposed settings. If a required group or account is missing, warn and keep the pattern inactive without rewriting retained definitions. It can neither match nor suppress suggestions. Let users reconnect it in Settings. Never infer identity from a display name or broaden account scope. Keep unmatched budget categories available for review.

**Confirmation and recovery.** Offer an optional download of the current sections about to be replaced. Revalidate before writing. If affected values or dependencies changed, refresh the preview and require confirmation again, even when counts match. Preserve unrelated edits. Replace the confirmed sections together, with recovery after interrupted writes. Cancellation or failure leaves prior settings usable. Keep rule reset available.

**Rationale and alternatives.** Merging can change which rule wins. Replacing whole sections reproduces the backed-up behavior while letting users keep newer settings elsewhere. Rejecting every section for one invalid entry would prevent useful recovery. Optional downloads avoid accumulating automatic copies of personal settings.

**Consequences.** Users must reconnect unresolved patterns and keep their own recovery copy if they want to undo a successful replacement. Preserve saved report snapshots, retention age and prior downloads. Budget reviews use the current limits, so restoring budgets can change a later comparison of the same report.

## ADR-021 — Public repository and private reporting

- Status: Superseded by [ADR-046](#adr-046--preserve-reviewed-public-history).
- Related tasks: [P15.1–P15.3 and P15.10](../roadmap.md#phase-15-open-source-readiness-and-public-launch)

**Context.** Git tracks local rule settings despite an ignore entry. Earlier commits can retain files removed from the latest tree. Backlog 5.3 mentioned MIT, but the repository lacks a license file and the owner has deferred license selection.

**Decision.** Prepare a separate copy for GitHub. Sanitize every branch and tag intended for publication and review all reachable history, fixtures and screenshots. Preserve the original repository. Require an explicit license choice, attribution and consistent notices before public access. Enable [GitHub private vulnerability reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository) at launch. Direct contributors to use synthetic examples and keep security reports out of public issues.

**Rationale and alternatives.** A fresh snapshot loses development history. Publishing unchanged history risks disclosing personal settings. A separate copy preserves useful history while protecting the original. GitHub provides a private channel without a separate public email address.

**Consequences.** Rewritten commits and their descendants receive new IDs. Verify historical references against the published copy and review the final refs again after any changes. Maintainers must monitor private reports. License selection remains a publication prerequisite.

## ADR-022 — Standalone desktop application

- Status: Superseded for launch scope by [ADR-049](#adr-049--launch-on-windows-x64-first). Superseded by [ADR-051](#adr-051--launch-in-the-default-browser).
- Related tasks: [P15.4–P15.7](../roadmap.md#phase-15-open-source-readiness-and-public-launch)

**Context.** The source launcher in [ADR-013](#adr-013--local-application-launcher) requires Python and uv. Packaged users need the same local analysis, reports and privacy controls on Windows x64, macOS Apple Silicon and Linux x64.

**Decision.** Add a single desktop window with an embedded browser backed by the local loopback server. Keep the source launcher available. Open internal links in the same window and restore report filters and scroll position on Back. Stop the desktop server on exit. Use the shared path handling from [ADR-014](#adr-014--application-package-organization) to separate bundled resources from writable per-user data in packaged runs.

**Rationale and alternatives.** Reusing the web interface keeps the analysis and reporting code shared. A browser launcher requires a separate window. Tabs and multiple windows add navigation and session management work.

**Consequences.** Validate the runtime on each target before choosing packaging tools. Exercise PDF processing, native file dialogs, downloads, printing, read-only installations and upgrades. Preserve Private cleanup under [ADR-007](#adr-007--standard-and-private-analysis-lifecycles) and offline exports under [ADR-012](#adr-012--offline-and-filtered-report-exports). Intel Macs have a source installation path only.

## ADR-023 — Release verification and publication

- Status: Superseded for launch scope by [ADR-049](#adr-049--launch-on-windows-x64-first). Superseded for native archives by [ADR-051](#adr-051--launch-in-the-default-browser).
- Related tasks: [P15.7–P15.11](../roadmap.md#phase-15-open-source-readiness-and-public-launch)

**Context.** Contributors need repeatable checks. Users downloading packaged software need a way to verify its origin and the exact files reviewed by maintainers.

**Decision.** Run automated quality and privacy checks in GitHub Actions. A maintainer manually starts the release workflow and separately approves publication to GitHub Releases. Require automated checks, builds and packaged startup tests on all three targets plus hands-on Windows verification. Publish SHA-256 checksums and [GitHub build attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations) for the final packages. Bind evidence and approval to the reviewed revision and artifacts.

**Rationale and alternatives.** Manual initiation prevents an ordinary tag push from starting a release. A separate approval lets maintainers inspect the files. Windows receives hands-on review while automation covers all three platforms, reducing the burden of manual testing on every OS.

**Consequences.** Missing checks or approval block release. Rebuilt artifacts require renewed verification and approval. Keep release permissions separate from pull requests. Defer paid code signing beyond launch and document potential platform warnings. Checksums and build attestations do not confer OS publisher trust.

## ADR-024 — Saved report summaries

- Status: Superseded for the home page limit by [ADR-028](#adr-028--resumable-imports-and-reports)
- Related task: [M13](../roadmap.md#review-reporting-and-settings)

**Context.** Comparing saved statements requires consistent income, net expenses and net savings. Parsing generated HTML for those figures would tie history to the report template.

**Decision.** Save an optional period and summary with each Standard session using the same analysis result as the report. Refresh it on category and treatment corrections. Calculate missing summaries from older session data in memory, preserving the original retention date. Display ten entries initially and fetch the complete history on demand. Exclude Private analyses.

**Consequences.** No separate index needs deletion or migration. Full history still reads eligible saved sessions and may take longer for large collections of older reports. For the visibility of these totals, see [ADR-026](#adr-026--report-amount-visibility).

## ADR-025 — On-screen summary privacy

- Status: Superseded by [ADR-026](#adr-026--report-amount-visibility)
- Related task: [M15](../roadmap.md#review-reporting-and-settings)

**Context.** Opening Recent reports or a dashboard can expose financial information to bystanders.

**Decision.** Mask history totals and dashboard summary figures with a fixed number of dots from first paint. Include the breakdowns and savings rate because they can reveal the totals. Allow an independent reveal on each page and clear it when leaving the page. Keep the same control in standalone HTML.

**Consequences.** The display choice stays in memory for the current page. Charts and transaction details remain visible. This control provides visual privacy only. The underlying HTML and explicit exports retain the figures under [ADR-012](#adr-012--offline-and-filtered-report-exports). Session storage and retention remain unchanged.

## ADR-026 — Report amount visibility

- Status: Superseded for printing by [ADR-027](#adr-027--masked-and-full-pdf-exports)
- Related task: [M16](../roadmap.md#review-reporting-and-settings)
- Supersedes [ADR-025](#adr-025--on-screen-summary-privacy)

**Context.** Masking only the summary leaves exact values in chart axes, tooltips, report tables, notes and filter totals during screen sharing.

**Decision.** Start Recent reports and each dashboard with monetary amounts hidden. Use one control per page. Show fixed dots for amounts and savings rates, suppress monetary chart labels and tooltips, and retain chart shapes, category shares, dates and counts. Preserve the choice through inline corrections and clear it on navigation. Printed dashboards follow the current choice.

**Consequences.** Individual transaction rows always show amounts, including in print. CSV and self-contained HTML still contain the original data under [ADR-012](#adr-012--offline-and-filtered-report-exports). Anyone with the file can read the transactions or reveal the amounts. This feature supports screen sharing and leaves storage and retention unchanged.

## ADR-027 — Masked and full PDF exports

- Status: Superseded for single-period print scope by [ADR-039](#adr-039--pdf-exports-for-the-selected-reporting-period). Visibility rules remain accepted.
- Related task: [M17](../roadmap.md#review-reporting-and-settings)
- Supersedes the print behavior in [ADR-012](#adr-012--offline-and-filtered-report-exports) and [ADR-026](#adr-026--report-amount-visibility)

**Context.** A PDF containing transaction rows exposes exact amounts even when dashboard values are masked. On-screen rows must remain available for review.

**Decision.** Keep the visibility controls and screen behavior of ADR-026. Apply the same choice to PDF downloads and browser printing. Hidden amounts produce a masked report with charts and no transaction section. Revealed amounts produce the full report with every transaction regardless of pagination and filters. Show the active mode on the PDF button and hold the selection while preparing chart images.

**Consequences.** Masked PDFs retain dates, names, category shares and report notes. Review these before sharing. CSV retains matching rows, and standalone HTML retains all data and offline controls. Older standalone copies need a fresh download to use this print behavior.

## ADR-028 — Resumable imports and reports

- Status: Accepted
- Related tasks: [P8.1–P8.4](../roadmap.md#phase-8-resumable-imports-and-reports)
- Supersedes the home page limit in [ADR-024](#adr-024--saved-report-summaries)

**Context.** Leaving Import used to lose the browser's reference to an active review. A generated dashboard also had no selected destination in the menu.

**Decision.** Use Import for the active review and Reports for confirmed dashboards. Keep three saved summaries on Import and load older Standard reports on demand in Reports. Reuse the revisioned preview and its idle limit from [ADR-005](#adr-005--revisioned-memory-backed-import-review). Keep only an opaque reference and nonfinancial view state in tab session storage. Never persist draft statements or passwords. Resume on demand without polling. Save pending field groups after 300 ms of inactivity or before following an in-app link. The draft endpoint checks the preview revision and accepts up to 512 groups per request within 128 KiB. This avoids parsing statements or recalculating totals while typing. Require users to apply or undo visible edits before confirmation. Exclude PDF passwords and pending file selections.

**Consequences.** Returning to Import can restore the review without parsing uploads again. Discard, successful confirmation, idle expiration and application restart end it. Private reports remain outside history. This avoids keeping inactive pages mounted or adding a disk-backed draft store.

## ADR-029 — Protect temporary edits and masked exports

- Status: Accepted
- Related task: [P8.5](../roadmap.md#phase-8-resumable-imports-and-reports)
- Extends [ADR-027](#adr-027--masked-and-full-pdf-exports) and [ADR-028](#adr-028--resumable-imports-and-reports)

**Context.** A visible-only autosave could erase edits on unchecked worksheets. A full draft could also prevent the user from applying a single correction. Merchant descriptions sometimes include currency amounts written with letters.

**Decision.** Count hidden worksheet corrections and mappings against the same 512-group, 128 KiB budget as visible edits. Keep them in the temporary preview until the worksheet returns or its file is removed or replaced. Require server acknowledgement of worksheet and account changes before confirmation. Allow individual edits to use the existing revision-checked review endpoint when the remaining draft is too large to save. Lock treatment controls during submission.

Mask currency-marked amounts in merchant descriptions, skipped rows and notes using the same visibility control as dashboard totals. Escape all text segments. Regenerate saved reports with template 24 on access when session data is available.

**Consequences.** The memory and idle limits stay in place. Excess edits remain in the open tab until they fit. Users should check free text before sharing because unmarked numbers can be references, dates or amounts. Existing offline copies need a fresh download.

## ADR-030 — Preview recovery and browser regression tests

- Status: Accepted
- Related task: [P8.6](../roadmap.md#phase-8-resumable-imports-and-reports)
- Extends [ADR-028](#adr-028--resumable-imports-and-reports) and [ADR-029](#adr-029--protect-temporary-edits-and-masked-exports)

**Context.** A failed restore could leave Import stuck on Retry. A user reading another page could miss the 15-minute deadline. Route tests alone cannot exercise tab navigation, browser timers or printed content.

**Decision.** After two consecutive restore failures, offer a confirmed fresh start alongside Retry. Forget the tab reference immediately on confirmation and request deletion of that preview. A server response of 410 already establishes that the preview is gone, so return directly to file selection.

Schedule the warning from the existing tab deadline. Recheck it when the page becomes visible. Leave the idle limit unchanged and let the user resume explicitly. Include the shared navigation in report template 25. Keep the review and treatment scripts in the page asset directory and embed them through the existing loader.

Use [Playwright for Python](https://playwright.dev/python/) in an optional dependency group. Run the app on a temporary loopback port with isolated directories and synthetic statements. Run both pytest suites in a read-only GitHub Actions workflow alongside lint, type and lockfile checks.

**Consequences.** Preview data stays in memory. If deletion cannot reach the app, the abandoned preview expires normally. Background tabs may delay timers. The server remains authoritative. Browser installation is needed only for browser tests. The regular test suite stays independent of browser availability.

## ADR-031 — Positional continuity for digital statements

- Status: Accepted
- Related tasks: [P9A.1–P9A.3](../roadmap.md#phase-9a-digital-statement-imports)
- Extends ADR-003, ADR-005 and ADR-008

**Context.** Repeated headings can move or use different aliases. A value date can sit alongside the posting date. A headerless shift can move a debit into the credit column.

**Decision.** Keep the bounded local worker and shared aliases. Prefer unambiguous ruled grids. Join aligned heading fragments only when they resolve to recognized fields. Recompute geometry for repeated headings with the same field positions. Reject incompatible continuations and preserve uncertain rows for review. Keep numeric-only lines separate from narration. Require selectable text on every page.

**Rationale and alternatives.** Positional review mappings remain valid across equivalent headings. Guessing reordered columns, matching bank names or applying OCR would require additional evidence. The existing normalization and overlap rules remain authoritative.

**Consequences.** A changed layout may need a separate export. A PDF made of outlines can look clear and still have no selectable characters. Native verification applies only to the checked layout.

## ADR-032 — Outlined SBI headings and independent summary checks

- Status: Accepted
- Related tasks: [P9A.1 and P9A.3](../roadmap.md#phase-9a-digital-statement-imports)
- Extends ADR-031

**Context.** A supplied selectable SBI export draws six of seven headings as outlines. Its transaction text, final Balance heading and printed summary remain readable. The bank label alone cannot establish column meaning.

**Decision.** For this layout require the institution label on the first ledger page, a specific seven-cell border pattern with only Balance selectable, repeated compatible grids, two readable dates per row and a unique final statement summary. Use Post Date. Require both printed transaction counts and both paise totals to match. Feed opening and closing anchors into the shared reconciler. Discard cover metadata and retain ledger page and line locations.

**Rationale and alternatives.** These independent checks constrain the inferred mapping. Guessing based on column count could invert signs. OCR remains outside scope.

**Consequences.** Missing or conflicting evidence requires another export. This covers one native layout. The [synthetic test](../tests/test_pdf_importer.py) exercises rejection and distinct value and posting dates.

## ADR-033 — Browser printing and chart capture

- Status: Accepted
- Related tasks: [P9B.1–P9B.3](../roadmap.md#phase-9b-pdf-report-exports)
- Extends ADR-012, ADR-027 and ADR-029

**Context.** A browser print event cannot await asynchronous chart image conversion. Chromium also omits button text on repeated table headings.

**Decision.** Use the same A4 print styles, visibility choice and complete transaction source for both paths. The button awaits lazy charts and decoded images before mounting them together. Direct printing scales inline SVG and shows a retry message if chart layers are absent. Print headings as text. Use the browser's page margin area for pagination.

**Rationale and alternatives.** This works offline without a server renderer or additional financial data copies. Browser pagination can differ across engines.

**Consequences.** Test actual A4 output in Chromium. Saved reports regenerate with template 26 when session data exists. Standalone copies require a new download.

## ADR-034 — Reporting periods and salary allocation

- Status: Accepted
- Related tasks: [P16.1–P16.5](../roadmap.md#phase-16-flexible-reporting-cycles)
- Extends [ADR-010](#adr-010--separate-cash-flow-and-financial-treatment) and [ADR-016](#adr-016--calendar-month-comparisons-within-one-report) (now [ADR-036](#adr-036--spending-comparisons-by-reporting-view))

**Context.** A salary paid on the last working day can fund the next month's expenses. A single calendar grouping cannot show both the bank activity and the spending that salary funds. An upload or import filter may omit the previous payday entirely.

**Decision.** Keep one confirmed transaction set. Derive period membership from stable row references and report preferences. Preserve posting dates, reconciliation, account cash flow and financial treatment. Calculate in integer paise. Use the same membership for totals, charts and drill-downs.

- **Calendar Month** remains the default and retains calendar comparisons under [ADR-036](#adr-036--spending-comparisons-by-reporting-view).
- **Budget Month** moves the primary Salary credit forward one calendar month by default. Users can move additional Salary credits individually. Keep other income, expenses and refunds on their bank dates. When prior pay is absent, allow a labelled manual opening amount once in the first budget month. Keep it out of bank rows and actual cash flow. Show salary allocated beyond the report separately, outside current budget income, savings and charts.
- **Salary-to-Salary** groups all entries from the primary payday through the day before the next one. Offer it for multi-month reports with a qualifying payday. Show actual boundaries. Mark incomplete fragments Partial and omit them from default averages and comparisons. Flag an intervening month without a payday as an extended cycle and omit it from regular averages. A user may split the gap with a date alone. Never infer income or full coverage from activity dates.

Only positive credits categorized as Salary and treated as income qualify. Match explicit salary descriptions before generic built-in Income patterns. Preserve custom rule order and allow manual categorization. Default to the last eligible credit each month, using confirmed row order for ties. Users can change the primary credit in the report. Extra budget allocations never create payday boundaries.

**Rationale and alternatives.** Editing posting dates would distort reconciliation and bank activity. Treating every income credit as a payday would split cycles at unrelated deposits. Explicit choices accommodate advances and irregular pay without an external holiday calendar.

**Consequences.** Count each credit once per view. Across the report, budget income plus the next-month allocation equals actual income plus the manual opening amount. Show manual adjustments separately when inspecting totals. Date ranges alone cannot identify the rows behind budget income. Keep cycle comparisons distinct from calendar comparisons.

## ADR-035 — Report preferences and offline copies

- Status: Accepted
- Related tasks: [P16.5–P16.9](../roadmap.md#phase-16-flexible-reporting-cycles)
- Extends ADR-012, ADR-028, ADR-029 and ADR-033. Applies [ADR-034](#adr-034--reporting-periods-and-salary-allocation).

**Context.** Users can change cycles after generating a dashboard. Reports can represent different people or businesses. Saved reports, temporary private sessions and standalone HTML have different lifetimes.

**Decision.** Automatically save the selected view, primary credits, individual allocations, opening salary and corrected boundaries with each local report. Follow the report's retention and deletion rules. Keep private preferences in memory for the session lifetime. Revalidate row references after corrections. Warn about invalid choices and failed saves. Open legacy reports without preferences in Calendar Month.

Include the current choices and local calculation logic in downloaded HTML. A standalone copy supports interactive changes without contacting the app. Changes stay in the open copy and do not update the saved report. Preserve original transaction dates in CSV. Print the selected view using existing full and masked export controls, including all new amounts and labels.

**Rationale and alternatives.** Global settings could apply one report's salary decisions to another. A server-only calculation would prevent offline switching. A snapshot preserves the chosen view without requiring synchronization or new external storage.

**Consequences.** Downloaded copies may contain a manually entered salary. Apply existing export privacy safeguards and explain the snapshot behavior. Verify that reopening, regeneration and offline switching agree for the same choices, that private sessions leave no saved preferences and that masked exports disclose no new amounts.

## ADR-036 — Spending comparisons by reporting view

- Status: Accepted
- Related tasks: [P10.1–P10.6](../roadmap.md#phase-10-spending-comparisons), [P11.5](../roadmap.md#phase-11-merchant-grouping), [P12.3](../roadmap.md#phase-12-recurring-payments-and-subscriptions) and [P13.2](../roadmap.md#phase-13-retrospective-category-budgets)
- Supersedes [ADR-016](#adr-016--calendar-month-comparisons-within-one-report). Applies [ADR-034](#adr-034--reporting-periods-and-salary-allocation) and [ADR-035](#adr-035--report-preferences-and-offline-copies).

**Context.** A December salary may fund January, and a payday cycle can span both months. A comparison based only on posting months can disagree with the selected dashboard. A date filter alone cannot retrieve the rows behind allocated income.

**Decision.** Compare two distinct periods in the same view of one confirmed report. Import statements together and resolve overlaps before analysis. Use the full report independently of transaction table filters. Keep arbitrary ranges and comparisons across saved reports outside Phase 10.

| View | Membership and labels |
| --- | --- |
| Calendar Month (default) | Use the posting month and year for every row. |
| Budget Month | Use the report’s salary allocations and label each month and year. Keep other rows on bank dates. Show the first month’s manual opening salary separately within income and savings. Flag missing prior pay and exclude income allocated beyond the report. |
| Salary-to-Salary | Use the report’s inclusive cycle dates, including corrected boundaries. Skip Partial cycles by default. Label Extended cycles and allow comparison without adding them to regular averages. |

Use the shared period calculations in `app/templates/js/periods.js` and stable row references for both figures and inspection. A period needs at least one confirmed member row. An allocated credit counts, but a manual adjustment alone cannot qualify a period. Default to the latest two eligible periods in chronological order. Allow nonadjacent selections. After changes to the view, dates, allocations or categories, revalidate the pair within its view. Explain any fallback or shortage of eligible periods.

**Coverage.** Carry applied import bounds from preview confirmation and direct uploads through corrections, reopening and downloads. Keep only the evidence needed to evaluate the relevant dates and accounts. Do not retain extra identifiers or source rows. Two paydays establish boundaries only. A missing payday or quiet day cannot prove a statement gap.

| Evidence for the pair, in order | Summary and categories |
| --- | --- |
| Either period is known to be incomplete, including a cutoff or a known gap | Show available figures with a warning. Hide all amount and percentage changes. |
| Coverage is uncertain for either period, including older sessions without evidence | Show figures and eligible changes with a warning. |
| Both periods have full coverage | Show figures and eligible changes without a coverage warning. |

**Amounts and inspection.** Use integer paise and [ADR-010](#adr-010--separate-cash-flow-and-financial-treatment). Exclude internal transfers. Show purchases, refunds and net spending for both periods and each category. Deduct refunds in the period received from the same financial category, allowing negative spending. Treat an absent category in an available period as zero. Show income and savings (income less net spending) in the summary.

Subtract the baseline from the comparison figure. Divide by the baseline for a percentage only when it is positive. Explain unavailable percentages. Inspect either side by replacing conflicting filters with the contributing rows. Show any manual adjustment outside the transaction list. Preserve the original bank dates and amounts in filtered CSV.

**Rationale and alternatives.** Keeping calendar comparisons in every view would force users to reconcile different figures. Mixing views could count the same salary on both sides. Sharing period membership keeps totals and drill-downs consistent without changing bank activity.

**Consequences.** Merchant grouping preserves all three comparisons. Recurring payment windows use posting dates and account coverage independently of cycle corrections. Keep Private choices in memory. Standalone HTML supports offline switching and inspection. Printing includes the selected comparison, warnings and full transaction list under the existing masking controls.

## ADR-037 — Category budgets by date range and salary cycle

- Status: Accepted
- Related tasks: [P13.1–P13.7](../roadmap.md#phase-13-retrospective-category-budgets), [P14.1–P14.5 and P14.7](../roadmap.md#phase-14-rule-backup-and-restore) and [P13.7 desktop acceptance](../roadmap.md#phase-13-retrospective-category-budgets) under [ADR-047](#adr-047--verify-category-budgets-in-phase-13)
- Supersedes [ADR-019](#adr-019--retrospective-category-budgets). Applies [ADR-034](#adr-034--reporting-periods-and-salary-allocation), [ADR-035](#adr-035--report-preferences-and-offline-copies) and [ADR-036](#adr-036--spending-comparisons-by-reporting-view).

**Context.** A user may budget a fixed amount from one payday to the next. Calendar proration can change that amount with the length of the months. Budget Month allocates income and leaves category spending on its posting dates.

**Decision.** Store one current limit per category for each of five independent frequencies in local Settings. Zero is a limit. Blank means unset. **Compare budget** opens the running app’s Budgets page for one report. Use its current confirmed rows and payday choices independently of table filters. Resolve stale or failed saves before using changed dates. Recalculate on demand without saving verdicts, limit history or effective dates.

| Selection | Limit and boundaries |
| --- | --- |
| Monthly (default) | Use the monthly limit for each complete calendar month. Prorate the edges. If no full month fits, evaluate the short range once. |
| Quarterly, half-yearly or yearly | Use the corresponding limit for each complete 3, 6 or 12 months from the statement start. Anchor each boundary to the original day, using month end if needed. End the previous period one day earlier. Prorate the remainder separately. |
| Custom dates or partial calendar periods | Include both endpoints. For each month multiply the monthly limit by included days divided by actual days in that month. Sum exact shares and round once to the nearest paisa. |
| Salary-to-Salary | Use Phase 16 boundaries from each payday or corrected start through the day before the next boundary. Apply the full cycle limit once per complete cycle, including an Extended cycle. Never substitute the monthly limit. |

For April 16–May 15, a ₹6,000 monthly limit gives a custom allowance of ₹3,000 plus 15/31 of ₹6,000, or ₹5,903.23. If those dates form a complete salary cycle and its independent limit is ₹6,000, the allowance is ₹6,000.

**Corrections.** Warn before a split increases the combined allowance. In the app, show the change for affected categories and allow cancellation. In a standalone copy, explain the rule without loading private limits or changing the saved report. Each complete resulting cycle gets its own full limit, even for one day. In a leap year, splitting January 26–February 29 at February 29 creates January 26–February 28 and February 29 alone. With full coverage and a ₹6,000 cycle limit, the combined allowance rises from ₹6,000 to ₹12,000. Undo restores one allowance. The correction creates no salary or bank row.

**Coverage.** Respect import bounds and known gaps under ADR-036. If statement dates are unavailable, suggest the activity endpoints for confirmation or correction once per active report session. Keep confirmation in memory and allow narrower ranges. A payday correction cannot establish coverage. Quiet days alone do not show missing data.

Show available spending and explain why balances and verdicts are withheld for missing limits, known gaps, unbounded cycle fragments or cycles clipped by the selected range. Offer a covered range or an explicit custom date comparison. A covered cycle with no purchases can still have a budget result.

**Spending.** Use purchases less refunds received in the category during the period, in integer paise. Exclude income, transfers and estimates. Include budgeted categories without activity. Compare signed spending with the limit for an under, met or over verdict. Clamp remaining funds between zero and the limit. Overspending is the positive excess, otherwise zero. A net refund cannot increase the allowance.

**Rationale and alternatives.** A separate limit makes the allowance predictable across payday intervals. Sharing one limit after a split would leave two corrected periods competing for one budget. The warning makes the effect of creating another period explicit.

**Consequences.** Under [ADR-020](#adr-020--selective-local-backup-and-restore), include the cycle limit in Budgets. For a supported older Budgets section with no cycle value, preview it as unset and flag limits that replacement would clear. Leave absent or unselected sections unchanged. Exclude report preferences and temporary Private edits from backups and recovery files.

Restoring limits may change a later budget review. Preserve the report, retention age and prior downloads. Discard temporary Private changes on exit or expiry. Keep settings and the Budgets action out of standalone reports and preserve existing print and CSV behavior.

## ADR-038 — Browsing one reporting period at a time

- Status: Superseded for printing by [ADR-039](#adr-039--pdf-exports-for-the-selected-reporting-period). Browsing rules remain accepted.
- Related tasks: [P10.1–P10.6](../roadmap.md#phase-10-spending-comparisons)
- Extends [ADR-036](#adr-036--spending-comparisons-by-reporting-view). Applies [ADR-034](#adr-034--reporting-periods-and-salary-allocation) and [ADR-035](#adr-035--report-preferences-and-offline-copies).

**Context.** Users want to read a complete monthly or payday report even when they have no second period to compare. Filtering the transaction table alone leaves dashboard totals unchanged and can hide salary credited in an earlier month.

**Decision.** Keep one confirmed report. Start with All periods and let users select a period directly or step through periods in order. Derive the full schedule and allocations before selecting rows. Use month and year for Calendar Month and Budget Month, and inclusive start and end dates for Salary-to-Salary. Allow Partial, Extended and corrected cycles to be browsed with their labels and coverage warnings. Explain periods without matching activity. Keep comparison eligibility separate.

Recalculate the dashboard from the selected period, including rankings before any top results are taken. Keep import checks, reconciliation and the comparison choices tied to the full report. Preserve a valid selection after edits. If a change of view or payday invalidates the selection, return to All periods and explain why.

| When viewing January in Budget Month | Where the credit appears |
| --- | --- |
| December salary allocated to January | January income, savings and their drill-downs, with the December posting date |
| January salary allocated to February | January bank cash flow and posted transactions, then February budget income if February is in the report |
| Manual opening salary for January | A separate adjustment to income and savings, excluded from bank rows and cash flow |

**Rationale and alternatives.** A date filter cannot express these allocations. Generating separate reports for each month could lose the preceding salary or the next payday. Shared period membership keeps each figure consistent with the same period in a comparison.

**Consequences.** Keep navigation local to the open report and available offline. Clearing a drill-down restores the period’s posted transactions. CSV exports the matching rows with original dates. Label printing as covering the full report under [ADR-027](#adr-027--masked-and-full-pdf-exports), then restore the on-screen selection. Standalone HTML retains all periods, so choosing one period does not restrict what a recipient can see.

## ADR-039 — PDF exports for the selected reporting period

- Status: Accepted
- Related tasks: [P10.3–P10.6](../roadmap.md#phase-10-spending-comparisons), [P11.6](../roadmap.md#phase-11-merchant-grouping), [P12.7](../roadmap.md#phase-12-recurring-payments-and-subscriptions) and [P15.7](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Supersedes the whole-report requirement when printing a single period in [ADR-027](#adr-027--masked-and-full-pdf-exports) and [ADR-038](#adr-038--browsing-one-reporting-period-at-a-time). Retains the print paths in [ADR-033](#adr-033--browser-printing-and-chart-capture) and period calculations in [ADR-034](#adr-034--reporting-periods-and-salary-allocation).

**Context.** A user reviewing one month or payday cycle needs a PDF of that period. Printing every transaction could disclose unrelated activity and leave the printed totals inconsistent with the rows.

**Decision.** Download PDF and browser printing follow the active dashboard selection, including in standalone HTML. Identify the view, period and visibility mode before printing and in the output. Use the same selection for the header, summaries, charts, rankings, warnings and transaction section. All periods retains whole-report printing. Comparison printing follows [ADR-036](#adr-036--spending-comparisons-by-reporting-view).

| Selected view | Contents of a Full PDF for one period |
| --- | --- |
| Calendar Month | Use the selected month and year for financial totals, cash flow and all posted transactions. |
| Budget Month | Use allocated income and savings. Show cash flow and transactions posted in the chosen month. Explain incoming and outgoing salary allocations separately with original dates. A manual opening amount is an adjustment only. |
| Salary-to-Salary | Include the starting payday through the day before the next boundary. Honor corrections and show the actual dates, Partial or Extended labels and coverage warnings. |

For example, January’s Budget Month PDF can explain a salary credited in December without including December’s transaction list. A January salary allocated to February appears once in January’s posted rows and contributes to February’s budget income.

**Visibility.** Full includes every posted row in scope, independent of table filters, drill-downs and pagination. Masked omits the transaction section and hides monetary values, including allocations, adjustments, chart labels and amounts in notes under [ADR-029](#adr-029--protect-temporary-edits-and-masked-exports). Exclude unrelated transaction details, summaries and comparisons in both modes.

**Rationale and alternatives.** Exporting a filtered table would miss the period’s charts and could omit payments hidden by a search. Reusing the active dashboard selection keeps the output consistent with the figures the user reviewed.

**Consequences.** Hold the view, period, data revision and visibility fixed while preparing charts. If preparation fails or the selection becomes invalid, explain how to retry without falling back to the whole report. Restore the on-screen period and table state after printing, cancellation or failure. Filtered CSV and interactive HTML retain their existing scope.

## ADR-040 — Evidence for incomplete statement coverage

- Status: Accepted
- Related tasks: [P10.1–P10.6](../roadmap.md#phase-10-spending-comparisons)
- Applies [ADR-036](#adr-036--spending-comparisons-by-reporting-view) and [ADR-039](#adr-039--pdf-exports-for-the-selected-reporting-period)

**Context.** The current importers establish posting dates and applied filters. They cannot certify continuous statement coverage for every account. Review can also omit a candidate with a known date.

**Decision.** Keep inclusive filter bounds and distinct in-range dates of explicitly skipped candidates in the confirmed dataframe metadata. Apply them to the combined report, which covers all included accounts. An affected period is incomplete. An excluded duplicate retains its confirmed counterpart and creates no gap. A Partial cycle is incomplete by definition. Otherwise show uncertain coverage, including when regenerating older sessions without this evidence.

**Rationale and alternatives.** Using first and last transactions, a matching balance or two paydays as evidence of continuity would make unjustified claims about missing dates. Preserving the dates alone supports offline checks without additional account identifiers, source records or a second store.

**Consequences.** A dated skip conservatively suppresses changes even if the skipped entry would have had no financial effect. An undated skip cannot be assigned to a particular period. Private reports retain evidence only in memory unless the user downloads a copy. Revisit the evidence model if a future importer can validate continuous account coverage.

## ADR-041 — Apache licensing and public history review

- Status: Accepted
- Related tasks: [P15.1–P15.3 and P15.10](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Extends [ADR-021](#adr-021--public-repository-and-private-reporting)

**Context.** The repository was public before Phase 15. Historical settings and identifying patterns were reachable from the main branch. The owner selected Apache 2.0 and supplied the attribution recorded in [NOTICE](../NOTICE).

**Decision.** Use the [Apache 2.0 text](https://www.apache.org/licenses/LICENSE-2.0.txt), SPDX metadata, the owner notice and a separate review of third-party redistribution terms. Remove identifying built-in patterns and use invented examples. Keep existing user settings intact. Enable private vulnerability reporting now. Inform the owner before any sanitization and limit it to demonstrated risks in a separate copy. Preserve author and committer metadata. Review public refs again before any replacement or binary publication.

**Rationale and alternatives.** A snapshot loses useful history. A deletion in the latest tree leaves older copies accessible. The owner's choice resolves the earlier MIT suggestion. Private reporting is already needed while the repository is public.

**Consequences.** A separate cleaned copy does not remove a public disclosure. A replacement would change descendant IDs, break historical links and require coordination with contributors and GitHub. See [GitHub's guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository). No publication follows automatically from the audit.

## ADR-042 — Desktop runtime evaluation and report navigation

- Status: Superseded for launch scope by [ADR-049](#adr-049--launch-on-windows-x64-first). Superseded for desktop distribution by [ADR-051](#adr-051--launch-in-the-default-browser).
- Related tasks: [P15.4–P15.7](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Extends [ADR-022](#adr-022--standalone-desktop-application)

**Context.** The existing browser launcher and offline HTML share the report renderer. Browsing back to an older HTML response can display stale reporting choices. A report filter may contain a payment description.

**Decision.** Evaluate Qt for Python WebEngine and a PyInstaller directory build in an optional dependency group. Use an off-the-record window, a pre-bound ephemeral loopback socket, an explicit shutdown and native downloads. Preserve the source launcher and port option. Use the [OS profile locations](../README.md#get-started) for desktop writes and the same local worker protocol for packaged PDFs. Use a trusted profile override for isolated tests.

**Navigation.** Revalidate live report content on return. Store a Standard report's filter and navigation state temporarily in process memory, bounded to 64 entries of 16 KiB for 15 minutes. Only a single-use opaque key goes in the history entry. Restore valid period identities against the latest saved report. Keep Private state and offline copies outside this mechanism. Prevent browser cache restoration of expired Private views.

**Rationale and alternatives.** Qt offers file dialogs, browser history and asynchronous PDF output across the target platforms. Reusing a browser tab or launching external windows would split the desktop workflow. Keeping filter strings in history could leave sensitive text in a browser profile. Native builds need separate redistribution review under [Qt WebEngine licensing](https://doc.qt.io/qt-6/qtwebengine-licensing.html).

**Consequences.** Desktop installations keep their own persistent data across upgrades. Switching from source does not automatically copy trusted pickle files or rules. Restart, eviction or timeout discards the temporary navigation state. An embedded browser increases distribution size. Platform testing and the [release checks](releasing.md) remain mandatory.

## ADR-043 — Bind publication to the reviewed archives

- Status: Superseded for launch scope by [ADR-049](#adr-049--launch-on-windows-x64-first). Superseded for native archives by [ADR-051](#adr-051--launch-in-the-default-browser).
- Related tasks: [P15.8–P15.11](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Extends [ADR-023](#adr-023--release-verification-and-publication)

**Context.** Rebuilding the same source can change binary contents. A successful pull request or a pushed tag cannot establish which files a maintainer tested.

**Decision.** Share the read-only checks across pull requests and manually dispatched releases. Rehearse by default. Validate the ref, full revision, tag and locked version. Stage exactly three native archives with a SHA-256 manifest and generated notes. For publication require the official main branch, an existing matching tag, the full history check, an explicit protected environment review and a confirmation bound to that run's revision, manifest and Windows checksum. Reject retries. Verify each [GitHub attestation](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations) against the repository, workflow and source revision before publishing and after download.

**Rationale and alternatives.** Automatic tag releases and reusing approval from an earlier run could distribute untested files. GitHub [review history](https://docs.github.com/en/rest/actions/workflow-runs#get-the-review-history-for-a-workflow-run) provides a check even if reviewers have not been configured.

**Consequences.** Configure the release environment and record hands-on results before approval. A failed or cancelled run requires a fresh candidate and review. A post-publication failure requires maintainer intervention. Checksums and attestations do not provide OS code signing.

## ADR-044 — Isolate the Windows WebView2 evaluation

- Status: Superseded by [ADR-045](#adr-045--use-webview2-on-windows).
- Related tasks: [P15.4–P15.7](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Extends [ADR-042](#adr-042--desktop-runtime-evaluation-and-report-navigation)

**Context.** Qt and PySide6 account for about 213 MB of the 291 MB Windows 1.7.1 archive. The existing application already serves local HTML and uses a separate Python worker for PDF imports.

**Decision.** Evaluate pywebview 6.2.1 with the system [WebView2 Runtime](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution) through a Windows-only optional dependency group. Keep the Qt entry point, shared server, PDF worker and release workflow. Give the preview a separate persistent application profile and a temporary InPrivate browser profile. Install navigation, popup and resource guards before opening the app. Limit native saves to the two existing downloads and a report PDF. Keep the print layout active until WebView2 completes the asynchronous save.

**Rationale and alternatives.** This measures the benefit of removing the bundled browser without introducing a separate .NET application or changing the financial engine. Keeping both hosts available makes local comparison and rollback straightforward.

**Consequences.** The preview depends on the system runtime, .NET and pywebview's WinForms internals. Check these hooks on dependency updates. The local request test covers application traffic, without establishing that the runtime itself never contacts Microsoft. Review runtime installation, browser data cleanup on failure, native dialogs, redistribution terms and supported Windows versions before choosing a release host. See the [comparison](../roadmap.md#phase-15-open-source-readiness-and-public-launch).

## ADR-045 — Use WebView2 on Windows

- Status: Superseded for launch scope by [ADR-049](#adr-049--launch-on-windows-x64-first). Superseded by [ADR-051](#adr-051--launch-in-the-default-browser).
- Related tasks: [P15.4–P15.7](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Replaces [ADR-044](#adr-044--isolate-the-windows-webview2-evaluation) and retains the storage and navigation decisions from [ADR-042](#adr-042--desktop-runtime-evaluation-and-report-navigation).

**Context.** The [Windows comparison](../roadmap.md#phase-15-open-source-readiness-and-public-launch) found a 73% smaller download and similar time to the first app connection. The owner selected WebView2 for Windows.

**Decision.** Use a single desktop launcher and dependency group. On Windows, load pywebview with the system WebView2 Runtime, restrict the app to that renderer and report startup failure if unavailable. Keep Qt WebEngine on macOS and Linux. Use the established desktop profile, a temporary InPrivate browser folder, local request guards and the existing server and PDF worker. Leave the evaluation profile separate.

**Rationale and alternatives.** Bundling Qt on Windows avoids a system runtime prerequisite but adds over 200 MB to the archive. Keeping two Windows hosts would double the number of native integrations to verify. A single platform default also lets CI exercise the same selection as the packaged application.

**Consequences.** Windows requires WebView2 and .NET Framework. Check native hooks with pywebview updates. Test missing runtime handling, clean shutdown, dialogs and upgrades on supported machines before public release. Preserve the previous ZIP for comparison. The [release checklist](releasing.md) includes checks for SDK notices on Windows and Qt components elsewhere.

## ADR-046 — Preserve reviewed public history

- Status: Accepted
- Related tasks: [P15.1, P15.2 and P15.10](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Replaces [ADR-021](#adr-021--public-repository-and-private-reporting). Retains [ADR-041](#adr-041--apache-licensing-and-public-history-review) and [ADR-043](#adr-043--bind-publication-to-the-reviewed-archives).

**Context.** The repository was already public. After reviewing the findings, the owner chose to retain the original 53 commits and their metadata. A separate cleanup experiment never became the publication source.

**Decision.** Preserve public history and existing email addresses. Keep private vulnerability reporting enabled, direct contributors to use synthetic examples, and require final licensing, attribution and privacy reviews. Allow only the exact reviewed historical changes through the public main revision `ef735cb`. The history scanner compares SHA-256 fingerprints of the full commit ID, path and Git blob ID separated by NUL bytes. It checks changes against every merge parent, including renames as new paths. The index and commit message checks have no exceptions.

**Rationale and alternatives.** This preserves links and contributor identities. Skipping older commits, ignoring whole paths or exempting a blob everywhere could hide a later reintroduction. Removing only the latest file cannot erase a public disclosure.

**Consequences.** Check every ref in a full clone of the intended publication set. Extra local branches can still fail. Review fingerprints privately when auditing the scanner. Never expand them automatically. A new finding blocks publication pending investigation. Notify the owner before considering any change to history.

## ADR-047 — Verify category budgets in Phase 13

- Status: Accepted
- Related tasks: [P13.5 and P13.7](../roadmap.md#phase-13-retrospective-category-budgets), [P15.6 and P15.11](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Applies [ADR-037](#adr-037--category-budgets-by-date-range-and-salary-cycle) and [ADR-043](#adr-043--bind-publication-to-the-reviewed-archives).

**Context.** The first release checklist required a reviewer to certify features that have yet to ship.

**Decision.** The owner deferred Budgets navigation, the allowance warning and category budget recalculation to Phase 13. Keep Budget Month reporting, corrected dates, salary masking, offline exports and all existing privacy checks in the first release review.

**Rationale and alternatives.** A separate phase lets reviewers attest to the actual build without delaying publication for unrelated development.

**Consequences.** The approval comment no longer claims a category budget result. Before shipping Phase 13, extend the checklist and the approval comment together and repeat hands-on testing of the exact Windows archive.

## ADR-048 — Isolate Windows packaging and verify bundled notices

- Status: Superseded by [ADR-051](#adr-051--launch-in-the-default-browser).
- Related tasks: [P15.2, P15.7 and P15.9](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Extends [ADR-041](#adr-041--apache-licensing-and-public-history-review) and [ADR-045](#adr-045--use-webview2-on-windows).

**Context.** The Windows packaging tool resolved runtime DLLs through another application's search path. Some third-party files also lacked the accompanying notices in the installed Python distributions.

**Decision.** Limit the Windows packager subprocess to Python and Windows search paths. Rely on the [system Universal CRT](https://learn.microsoft.com/en-us/cpp/windows/universal-crt-deployment) on Windows 10 and later. Reject app-local Universal CRT, API set and Qt files. Compare the WebView2 binaries to the [reviewed SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49). Ship supplemental notices by platform. Verify them during packaging and after extraction.

**Rationale and alternatives.** Depending on the developer's full PATH makes packaged files vary with unrelated installed software. An inventory derived from Python metadata alone misses native components and embedded code.

**Consequences.** This affects the child process only. Recheck upstream notices and hashes on dependency changes. The [redistribution review](../THIRD_PARTY.md#release-scope) still requires comparing the exact final files with applicable terms before approval.

## ADR-049 — Launch on Windows x64 first

- Status: Superseded for Qt notice retention by [ADR-050](#adr-050--defer-qt-notices). Superseded by [ADR-051](#adr-051--launch-in-the-default-browser).
- Related tasks: [P15.2 and P15.4–P15.11](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Supersedes the launch scope in [ADR-022](#adr-022--standalone-desktop-application), [ADR-023](#adr-023--release-verification-and-publication), [ADR-042](#adr-042--desktop-runtime-evaluation-and-report-navigation), [ADR-043](#adr-043--bind-publication-to-the-reviewed-archives) and [ADR-045](#adr-045--use-webview2-on-windows). Extends [ADR-048](#adr-048--isolate-windows-packaging-and-verify-bundled-notices).

**Context.** The owner wants to release Windows x64 first and consolidate supplemental notices. The Qt targets still need native testing and redistribution review.

**Decision.** Run contributor tests, the desktop probe, packaging and extracted smoke tests on Windows x64. Stage and approve exactly one Windows ZIP. Keep the existing privacy, checksum, attestation and approval checks. Preserve the optional Qt source launcher. Consolidate the full supplemental texts into common, Windows and Qt files. Include only the common and Windows files in the ZIP alongside the automatically collected licenses.

**Rationale and alternatives.** Waiting for three native builds would tie Windows delivery to independent platform reviews. Retaining Qt sources and notices keeps future support possible without shipping Qt on Windows.

**Consequences.** Ubuntu runners still handle release administration. Hosted tests no longer cover other operating systems. Restore native checks, [redistribution review](../THIRD_PARTY.md) and archive verification before adding another target.

## ADR-050 — Defer Qt notices

- Status: Superseded by [ADR-051](#adr-051--launch-in-the-default-browser).
- Related tasks: [P15.2 and P15.7](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Supersedes the Qt notice retention decision in [ADR-049](#adr-049--launch-on-windows-x64-first).

**Context.** The Windows x64 ZIP uses WebView2 and excludes Qt. The owner wants to retain the optional Qt launcher for future macOS and Linux work.

**Decision.** Keep only the common and Windows supplemental notices in `third_party/`. Leave Qt source code and dependency selection unchanged.

**Rationale and alternatives.** Keeping a copy of today's Qt notices could leave future builds with outdated terms or incomplete credits.

**Consequences.** Before packaging either deferred platform, collect notices for the exact components shipped and complete the [redistribution review](../THIRD_PARTY.md#release-scope).

## ADR-051 — Launch in the default browser

- Status: Accepted
- Related tasks: [P15.2 and P15.4–P15.11](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Extends [ADR-013](#adr-013--local-application-launcher). Supersedes [ADR-022](#adr-022--standalone-desktop-application), [ADR-045](#adr-045--use-webview2-on-windows), [ADR-048](#adr-048--isolate-windows-packaging-and-verify-bundled-notices), [ADR-049](#adr-049--launch-on-windows-x64-first) and [ADR-050](#adr-050--defer-qt-notices). Replaces native distribution in [ADR-023](#adr-023--release-verification-and-publication), [ADR-042](#adr-042--desktop-runtime-evaluation-and-report-navigation) and [ADR-043](#adr-043--bind-publication-to-the-reviewed-archives).

**Context.** Embedded browsers added platform-specific navigation, printing, download handlers, packaging and redistribution reviews. The owner chose a browser-first launch and deferred all desktop distribution.

**Decision.** Remove both native hosts, their build tools and frozen worker paths in a forward change. Keep report navigation, private cleanup and standard browser exports. The Windows batch file runs `uv run --locked --no-dev python -m app --open`. Uvicorn listens on IPv4 loopback, selects an available port unless explicitly configured and opens the browser after successful startup. Print the URL for manual use. Ctrl+C stops the service. Disable request access logs, validate Host against the socket, check browser origins and reject cross-site writes and framing. Keep reload separate.

**Storage.** Use the [existing OS profile locations](../README.md#get-started) for `--open`. The original CLI retains project-local data and port 8000. Explicit `KAASLENS_DATA_DIR` takes precedence. Never migrate pickle sessions automatically.

**Release.** Archive only the reviewed Git tree as one source ZIP. Retain manual dispatch, read-only checks, privacy review, digest-bound approval, attestation and download verification. Defer runtime redistribution until a future native release review. Category budgets stay in Phase 13.

**Rationale and alternatives.** Deleting the branch commits would also remove licensing, privacy, rule fixes and browser improvements. Maintaining inactive desktop hosts would retain unnecessary dependencies and testing obligations. Source distribution uses [uv's locked environment](https://docs.astral.sh/uv/concepts/projects/sync/) and existing browser workflows.

**Consequences.** Setup needs uv, a writable checkout and usually network access for dependency installation. Browser history, extensions and downloads belong to the user's browser. Closing a tab leaves the service running. The local service has no authentication. [Browser origin checks](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) cannot protect against untrusted local programs. Recheck the Uvicorn startup hook on upgrades.

## ADR-052 — Protect releases with one maintainer

- Status: Accepted
- Related tasks: [P15.8, P15.9 and P15.11](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Extends [ADR-051](#adr-051--launch-in-the-default-browser)

**Context.** The sole maintainer authors pull requests and initiates releases. Requiring a second reviewer blocked the maintainer's own changes. An owner bypass covering all branch rules would also allow skipping CI.

**Decision.** Require an up-to-date pull request, resolved discussions and the GitHub Actions `test` check on `main`. Require zero approving reviews. Block force pushes and deletion. No one can bypass these rules. Limit creation of `main` and `v*` tags to the owner. Use a separate [ruleset](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets) to block updates and deletions of release tags for everyone.

**Release approval.** Restrict the [release environment](https://docs.github.com/en/rest/deployments/environments) to the `main` branch. Require explicit owner approval, permit self-review and disable administrative bypass. The workflow still verifies the approval against the exact candidate.

**Consequences.** A single maintainer can merge after CI passes and approve a release they initiated. Review each tag target before creation. Revisit independent review and merge permissions before granting others write access.

## ADR-053 — Skip Windows tests for documentation-only changes

- Status: Superseded by [ADR-054](#adr-054--run-the-full-suite-on-ubuntu)
- Related tasks: [P15.8 and P15.9](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Extends [ADR-052](#adr-052--protect-releases-with-one-maintainer)

**Context.** Documentation updates ran the Windows application and browser suites. Skipping the entire workflow with a path filter could leave the [required status pending](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks).

**Decision.** Keep `test` required. Scan the index on Ubuntu before classifying the complete PR or push diff. After a successful scan, skip the Windows job only if each changed file is either Markdown anywhere in the repository or a JPG or PNG image under `docs/`. Compare both sides of renames. Run the full suite when the base is unavailable and on every release dispatch.

**Consequences.** The lightweight job still runs for documentation. If it fails, the required job reports failure. Changes to workflows, dependencies or application files still run Windows tests even when accompanied by documentation.

## ADR-054 — Run the full suite on Ubuntu

- Status: Accepted
- Related tasks: [P15.8 and P15.9](../roadmap.md#phase-15-open-source-readiness-and-public-launch)
- Supersedes [ADR-053](#adr-053--skip-windows-tests-for-documentation-only-changes) and retains the required status in [ADR-052](#adr-052--protect-releases-with-one-maintainer)

**Context.** The browser application runs on multiple platforms. [Playwright supports Ubuntu](https://playwright.dev/python/docs/ci), where pytest can exercise the Makefile. The Windows batch launcher, local profile directory and PDF worker still need Windows coverage.

**Decision.** Scan the index before choosing jobs. Keep the [documentation-only exception](../CONTRIBUTING.md#what-ci-runs) for pull requests and pushes. Run the full suite on Ubuntu for other changes. Run focused Windows tests in parallel when the diff touches Windows entry points, dependencies, CI, relevant tests or platform-specific modules. Run both jobs on every release dispatch and when the base is unavailable.

**Consequences.** The required `test` job checks the results of the selected jobs. A failed privacy scan or an unexpectedly skipped platform blocks merging. Keep the path list and Windows tests in sync with platform-specific code. Manual release checks still cover the actual default browser and shutdown on the target OS.

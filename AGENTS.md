# Agent guide

## Application purpose

This repository contains a local financial statement analyzer. Users upload one or more bank statement CSV or Excel files; the app normalizes and categorizes transactions, calculates summaries, and generates an interactive, self-contained HTML report. Categorization is deterministic and rule based. There is no AI/LLM integration, paid API, or remote analysis service.

The application is aimed at personal bank statements, including Indian bank formats and payment descriptions such as UPI, NEFT, IMPS, ACH, and merchant names. Keep processing local and avoid adding paid services or external data dependencies without a direct request.

## Roadmap and architectural decisions

- Maintain [roadmap.md](roadmap.md) as the record of planned work, priorities, stable task IDs, acceptance criteria, implementation status and verification results. Keep automated test results, browser verification and regression history with the affected tasks.
- Maintain [docs/adr.md](docs/adr.md) as the architecture decision record. Consult relevant accepted ADRs before planning or implementing changes. Record significant decisions about architecture, dependencies, data handling, privacy, security, financial semantics and compatibility when they are made.
- Assign each new decision the next stable ADR number. Record its status, related roadmap tasks, context, decision, rationale, alternatives considered when known, and consequences. Include supporting sources where applicable. Link the ADR from the relevant roadmap task or phase.
- When changing an accepted decision, add a replacement ADR, mark the previous entry Superseded and link the two records. Keep the decision history and existing roadmap task IDs intact.
- Keep private financial records and sensitive identifying information out of both documents.

## Pull request title and summary

- When the user asks for a pull request title or summary, inspect the current branch diff, relevant roadmap task, and verification results.
- Give the title first, followed by the PR body formatted according to [.github/PULL_REQUEST_TEMPLATE.md](.github/PULL_REQUEST_TEMPLATE.md).
- Use a concise, imperative title that identifies the outcome. Include a stable roadmap task ID at the start when the work implements or completes one, for example `P2.4 Preserve genuine repeat payments`.
- Keep the `## Summary` section brief and explain the purpose and user-visible outcome.
- Populate `## Changes` with concrete, reviewer-focused bullets covering implementation, tests, documentation, and any roadmap or ADR updates.
- Preserve `## Testing` and mark each checkbox honestly based on commands actually run or browser workflows actually verified. Do not report a check as passed when it was not run.
- Use the exact template headings and replace all placeholder comments. Do not include private financial records, account numbers, transaction details, uploaded statement contents, or secrets.

## Run and project layout

- Python 3.14+ is specified in `pyproject.toml`; dependencies are managed with `uv`.
- After each code change, run the full test suite with `.\.venv\Scripts\pytest.exe`.
- After implementing each new feature or roadmap sub-phase, test its affected end-to-end workflows in a real browser against the running local app. Use synthetic statements and isolated data directories for tests that change or delete saved state. Exercise the actual UI controls, relevant success and failure paths, generated reports and any affected exports. Check browser console errors, fix regressions and repeat the affected browser checks. Record the browser verification results in `roadmap.md` before marking the feature complete. API tests and JavaScript syntax checks are additional verification.
- Before committing, run `.\.venv\Scripts\ruff.exe check .` and `.\.venv\Scripts\mypy.exe` from the existing `.venv`.
- Install the Git hooks with `uv run pre-commit install`; the configured pre-commit hooks run both checks and validate the staged application version.
- Start the web application from the repository root with `uvicorn app.fast_api:app --reload --host 127.0.0.1 --port 8000`.
- `app/` is a Python package. Imports use `from app.<module> import ...`.
- `main.py` and `test_pipeline.py` are CLI/example scripts, not the FastAPI entry point. The web entry point is `app/fast_api.py`.
- `app/templates/index.html`, `settings.html`, and `review.html` are plain HTML pages read directly from disk. Their JavaScript calls the JSON/API routes for dynamic behavior. `report.html` is the report template rendered by Jinja2 in `app/report_builder.py`.
- `data/rules.json` stores user-edited rules when present. `uploads/`, `reports/`, and `sessions/` hold temporary uploads, generated reports, and session state; these directories are ignored by Git. Do not treat their contents as source code or overwrite user data casually.
- `tests/` contains pytest tests for parser, categorizer, rules store, analyzer, report builder, and integration flow. Pytest configuration is in `pyproject.toml`.

## Request flow and module responsibilities

```text
CSV or Excel upload(s)
  -> app.excel_importer.parse_statement()
     (dispatches to parse_csv or parse_excel)
  -> app.parser.merge_statements() (when multiple files are uploaded)
  -> app.categorizer.categorize_dataframe()
  -> app.analyzer.analyze()
  -> app.report_builder.generate_report()
```

- `app/const.py`: column-name aliases and built-in default category rules.
- `app/parser.py`: detects CSV encodings and delimiters, preserves physical record positions, and calls the shared row normalizer. `ParseResult` exposes `.df`, candidate counts, row issues, reconciliation and whether direction requires review.
- `app/statement_rows.py`: shares header matching, date and amount normalization, candidate accounting, direction checks and balance reconciliation for CSV and Excel. Normalize to `date`, `description`, `amount`, and `type`, retaining source rows. Reconcile full statements before date filtering; unresolved direction blocks report totals.
- `app/excel_importer.py`: validates statement signatures, reads bounded local `openpyxl` and `xlrd` workbooks, and applies the shared normalizer per sheet. Retains sheet selection, source positions, candidate counts and per-sheet reconciliation.
- `app/categorizer.py`: compiles rule patterns and assigns a category. Rules are evaluated in order; the first matching rule wins. Unmatched positive amounts become `Other Income`; other unmatched transactions become `Other`. Optional row-index overrides support manual review.
- `app/rules_store.py`: reads `data/rules.json` when available and otherwise uses `CATEGORY_RULES` from `const.py`; saves or resets rules. The categorizer loads rules for each dataframe categorization so UI edits apply to subsequent analyses without restarting the server.
- `app/analyzer.py`: transforms the categorized dataframe into an `AnalysisResult` containing totals, monthly/category summaries, merchant lists, daily spending, warnings, and report transactions. Transaction signs determine cash inflows and outflows independently of categories. Monetary aggregates use integer paise and report values keep two decimal places.
- `app/report_builder.py`: builds Plotly charts and renders `app/templates/report.html` with Jinja2. Plotly output is HTML and chart template variables must remain marked safe in the template so they render as charts rather than escaped text. Plotly is included inline, so generated reports work offline.
- `app/fast_api.py`: defines upload, report, review, settings, and rules API routes. It saves a categorized dataframe and parser warnings in a pickle session so review edits can regenerate the report without parsing the CSVs again.

## Categorization pattern syntax

The settings UI accepts these patterns, implemented by `pattern_to_regex()` in `app/categorizer.py`:

- `zomato`: case-insensitive literal substring (default; punctuation is escaped).
- `case:Zomato`: case-sensitive literal substring.
- `re:\bUPI/\w+`: raw, case-insensitive regular expression.
- `re:case:[A-Z]+`: raw, case-sensitive regular expression.

Use plain literal patterns for ordinary merchant names. Use raw regex only when matching structure requires it. Rule ordering matters because the first matching category is returned. The transaction scope is `credit`, `debit`, or `both`.

## Web workflow

- `GET /`: upload page.
- `POST /preview`: reads CSV and Excel uploads into a bounded, temporary in-memory import review managed by `app/import_review.py`. Returns a preview ID, revision, detected fields, sheets, candidate counts, row issues, balance reconciliation, sample, overlap decisions and totals.
- `GET /preview/{id}`, `POST /preview/{id}`, `POST /preview/{id}/files/{index}`, and `DELETE /preview/{id}`: retrieve, revise, replace an individual statement or cancel a review. Every edit checks the revision. Source rows are kept immutable and normalization is rerun from memory only for affected mappings or corrections.
- `POST /analyze`: confirms a preview by ID and exact revision, or accepts CSV and Excel uploads and optional `date_from` / `date_to` and `sheet_selection` fields for existing API callers. Unresolved transaction rows and uncertain overlaps require review. Analysis applies filtering and categorization, persists the confirmed session and generates a report with the reviewed counts and skipped entries.
- `GET /report/{session_id}`: serves the generated report.
- `GET /review/{session_id}` and `POST /review/{session_id}`: show unmatched transactions and apply category overrides, then regenerate the report.
- `GET /settings`, `GET /api/rules`, `POST /api/rules`, and `POST /api/rules/reset`: serve and manage categorization rules.

Session IDs are short UUID-derived identifiers. Session files use Python pickle and are local application state, not a portable or untrusted interchange format.
Preview identifiers are unrelated to saved sessions. Previews are process-local, expire after idle time, and are cleared after cancellation, confirmation and restart. Keep transaction references and account evidence local and use reliable cross-source evidence before removing a duplicate.

## Current repository findings and follow-up points

- The user-provided project summary described the review page as `review.html`, but the current `review_page()` implementation in `app/fast_api.py` reads `settings.html` and substitutes review-specific placeholders. Confirm and correct this route/template mismatch when working on the review UI; do not assume the summary overrides the checked-in code.
- `app/report_builder.py` currently loads `app/templates/report.html` using `Environment.from_string()`. It does not use a `FileSystemLoader` for app pages.
- The checked-in README describes rules as regex patterns, but the current categorizer also supports plain literal and case-sensitive literal modes. Keep documentation aligned with the actual syntax when editing it.
- Root-level `main.py` and `test_pipeline.py` contain example paths and scripts; verify paths against the current layout before relying on them.

## Change guidance

- For every implemented app improvement, new feature, or bug fix, increment the project version in `pyproject.toml` as part of the same change. Use a patch increment by default; use a minor or major increment when appropriate for the scope or compatibility of the change, or follow an explicitly requested version. Keep the project version in `uv.lock` synchronized (for example, with `uv lock`), and verify the lockfile remains valid. Do this for each distinct completed change rather than deferring version bumps to a later release.
- Preserve the normalized transaction schema (`date`, `description`, `amount`, `type`) and add `category` during categorization. Update downstream consumers if that contract changes.
- Keep CSV format aliases in `app/const.py`; avoid duplicating bank-specific aliases in parser logic.
- Keep ordinary app pages static HTML with browser-side API calls unless there is a clear reason to change the rendering model. Keep report-specific Jinja2 rendering in `report_builder.py`.
- When changing rules, maintain compatibility between built-in tuples, `data/rules.json`, the rules API, settings UI, and categorizer pattern syntax.
- The app handles private financial records. Avoid logging statement contents, exposing uploaded files, or adding network transmission of transaction data.

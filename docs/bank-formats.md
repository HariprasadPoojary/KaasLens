# Contributing a bank statement layout

LedgerLens uses shared header matching and transaction normalization for CSV, Excel and text PDF statements. A layout may vary by bank, account type, download channel, file format and export version.

## Record the layout

- Identify the bank, download channel (web banking, mobile banking, email or unknown), extension and header structure. Link any public documentation that establishes the format. Note whether the example is a generic hypothesis, a synthetic model of a documented structure, or a checked anonymized native export.
- Record balance availability, debit/credit representation, date convention, leading metadata, repeated headers, footers and known limitations. Do not infer an entire bank's compatibility from a single layout.
- Keep original statements and their generated reports outside Git. Replace all names, references, account identifiers, descriptions, dates and numbers with invented values before constructing a fixture. Do not include passwords, screenshots of real statements or redacted files that might retain hidden content.

## Implement and test

1. Check [app/const.py](../app/const.py) for existing date, description, debit, credit, signed amount, direction and balance aliases. Add a general alias there if a genuine missing header warrants it. Shared matching and normalization live in [app/statements/statement_rows.py](../app/statements/statement_rows.py). Format-specific extraction lives alongside it in `parser.py`, `excel_importer.py` and `pdf_importer.py`.
2. Create a small CSV in [tests/fixtures/](../tests/fixtures/) or build an Excel or PDF in the test's temporary directory. Use `write_workbook` in [test_excel_importer.py](../tests/test_excel_importer.py) and the ReportLab examples in [test_pdf_importer.py](../tests/test_pdf_importer.py) to generate native-format fixtures. Record provenance in [the fixture README](../tests/fixtures/README.md).
3. Invent transactions and compute expectations independently. For example, a zero opening balance, a ₹1,000.25 credit on 1 February and a ₹25.15 debit on 2 February should have a closing balance of ₹975.10. Add metadata, a repetitive header or footer, a competing date or an invalid amount when representative of the layout.

   ```csv
   Date,Details,Debit,Credit,Balance
   01/02/2024,Example Salary,,1000.25,1000.25
   02/02/2024,Example Cafe,25.15,,975.10
   ```

4. Assert normalized dates, descriptions, signed values and types, exact row and candidate counts, source positions, reconciliation and expected warnings or review requirements. Test corrections, explicit skips and manual mappings when required. Review unresolved rows and verify they cannot enter confirmed totals silently.
5. Exercise `/preview`, confirmation using its ID and revision, and the actual rendered report in isolated directories. Compare final debit, credit and cash movement to independently calculated amounts. Check sheet selection for workbooks and password retry for locked text PDFs where applicable.
6. Run the relevant import workflow through the browser using the local app and only invented inputs. Include a failure and its recovery, inspect the generated charts and check browser errors. Use a fresh isolated app directory for state-changing workflows.

## Verify and document

From the repository root on Python 3.14 or newer:

```powershell
uv sync --locked
uv run pytest tests/test_parser.py tests/test_excel_importer.py tests/test_pdf_importer.py tests/test_fast_api.py
uv run pytest
uv run ruff check .
uv run mypy
uv lock --check --offline
```

Update the [bank coverage record](../roadmap.md#bank-coverage) with the bank/layout, source, fixture and test names, independent expectations, manual steps, warnings and verification outcome. Report untested native formats as unverified. Application changes require a version bump and synchronized lockfile.

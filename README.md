# LedgerLens — Local Financial Statement Analyzer

> Drop your bank statements → get deterministic, rule-based insights (offline, no external services)

An intelligent financial statement analyzer that automatically categorizes bank transactions and generates comprehensive HTML reports. Built with FastAPI, this tool helps you understand your spending patterns by categorizing transactions using customizable rule-based patterns.

![Python 3.14+](https://img.shields.io/badge/python-3.14%2B-blue)
![License MIT](https://img.shields.io/badge/license-MIT-green)

## ✨ Features

- **Statement Import**: Parse CSV, native Excel (`.xlsx`, `.xls`) and selectable-text PDF bank statements using recognized column headers.
- **Smart Categorization**: Automatically categorize transactions using ordered literal and regex rules
- **Interactive Web Interface**: Upload statements and view categorized reports through a clean web UI
- **Transaction Review**: Correct any transaction category from the dashboard
- **Customizable Rules**: Edit and manage transaction categorization rules through the settings interface
- **HTML Reports**: Generate beautiful, interactive HTML reports with transaction summaries and visualizations
- **Multi-Statement Support**: Process multiple bank statements in a single analysis
- **Date Filtering**: Filter transactions by date range during analysis
- **Analysis Modes**: Saved standard reports or temporary, memory-only private reports
- **Accounts and Financial Summaries**: Optional owned-account registration, internal transfer review, and gross, refund and net expense totals

## 📋 Requirements

- **Python**: 3.14 or higher
- **Package Manager**: [uv](https://docs.astral.sh/uv/)

## 🚀 Installation

### Using `uv` (Recommended)

#### 1. Install `uv` (if not already installed)

**On Windows** (using PowerShell):

```powershell
powershell -ExecutionPolicy BypassPolicy -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**On macOS/Linux**:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Or visit the [uv Installation Guide](https://docs.astral.sh/uv/getting-started/installation/) for more options.

#### 2. Clone or Navigate to the Project

```bash
git clone <repository-url>
cd LedgerLens
```

#### 3. Create and Activate Virtual Environment

```bash
# Create a virtual environment
uv venv

# Activate it
# On Windows:
.venv\Scripts\activate
# On macOS/Linux:
source .venv/bin/activate
```

#### 4. Install Dependencies

```bash
# Install all dependencies with uv
uv sync
```

## 📖 Usage

### Web Interface (Recommended)

1. **Start the FastAPI server**:

    ```bash
    uvicorn app.fast_api:app --reload --host 127.0.0.1 --port 8000
    ```

   This binds the app to this computer only. Binding to `0.0.0.0` or another LAN/public interface can let other reachable users view generated transaction reports and change categorization rules. The app does not authenticate network users, so do not expose it to a network.

2. **Open in browser**:
   Navigate to `http://localhost:8000`

3. **Upload statements**:
    - Choose Standard (the default) to save the report locally, or Private for a temporary analysis
    - Upload one or more CSV, XLSX, XLS or selectable-text PDF bank statements, including a mixture of formats
    - Enter a password when a PDF is locked, or retry, replace or remove that file during preview
    - Optionally filter by date range
    - Click "Preview statements" to inspect imported rows, totals and any warnings
    - Select the transaction sheets you want, confirm or change column mappings, and correct or explicitly skip flagged rows
    - Review possible overlapping transactions and choose which copies to remove or keep
    - Optionally assign each statement or worksheet to a registered owned account and resolve possible internal transfers
    - Review the imported, corrected, skipped, duplicate and date-filtered counts, then click "Confirm and open dashboard"

4. **Review results**:
    - Select a dashboard amount, chart mark or category share to inspect its transactions. Net expenses include purchases and refunds. Cash flow includes transfers.
    - Search or filter the table by date, category, direction and financial treatment. Select a column heading to sort. Clear filters restores all rows.
    - Select a transaction category to change that row, including a matched payment or refund. The dashboard keeps your filters and updates category totals. You can also review uncategorized transactions in bulk.
    - Open "Review financial treatment" to mark or undo internal transfers, change income to refunds, or assign refund categories
    - Access the "Settings" page to manage categorization rules
    - In Standard mode, individual edits suggest known merchants and default to remembering the merchant and payment direction. Uncheck this option to change only the current row. For an unfamiliar business, enter one distinctive word from the description (3–40 English letters). Avoid personal names. A generic entry such as UPI alone saves only the correction. Undo or delete removes the new rule and keeps the correction.
    - CSV exports cover the filtered rows in their current order. HTML and PDF cover the complete report. Choose Save as PDF in the print dialog. Offline HTML includes interactive charts, filters and exports. Category and treatment edits require the local app.
    - Use "End private session" to discard a private analysis when finished

Upload limits are configured together in `app/const.py`: up to 10 statement files per request, 10 MiB per file, and 50 MiB for the complete request including multipart form data. Change those values in that file to adjust the limits. The upload page displays the current limits. Requests above the total limit and files above the per-file limit are rejected with an error before they are saved for analysis.

CSV, Excel and text PDF imports share the same case-insensitive column aliases. They recognize transaction dates, descriptions, separated debit/credit columns, signed amounts, Dr/Cr indicators and optional running balances. CSV supports comma, semicolon, tab and pipe delimiters and UTF-8 (with or without BOM), UTF-16 with BOM, Windows-1252 and Latin-1. Text dates use day-first ordering for ambiguous numeric dates (for example, 01/02/2024 means 1 February 2024) unless unambiguous statement dates establish a consistent month-first convention. Mixed conventions are flagged for review, explicit year-first dates and common date-time exports also work. Currency strings can include rupees, Indian digit grouping, and accounting parentheses. Monetary values are rounded to paise, cash totals are independent of category names, and the downloaded CSV uses ISO dates and two decimal places.

The importer skips metadata, repeated headers and recognizable opening/closing balance and totals rows. The preview lists candidate and imported counts, flagged rows with their file, sheet and physical row positions, and full-statement balance reconciliation before any date filter. It also shows the complete excluded non-transaction footer range for CSV and Excel. A malformed CSV quote warning identifies the affected record and the physical lines it consumed; earlier correctly formatted notes are included in the footer range. Explicit opening/closing balances are used when present; otherwise the first transaction can establish an inferred opening balance. Discrepancies are shown in the preview and report warnings. Correct invalid dates, descriptions, signed amounts or running balances in the review, or explicitly skip the affected rows. The original files are never modified. Unresolved transaction rows, uncertain column mappings and undecided overlaps block confirmation.

The preview reads the files once and keeps source rows and edits in local memory while the review is open. It supports up to four active previews, 100,000 source rows, 500,000 source cells and 20 million source text characters per preview. Each preview expires after 15 minutes of inactivity, and is cleared when canceled, successfully confirmed or the server restarts. Failed files can be replaced or removed individually. Changes recalculate the preview and increment its revision; only the current revision can be confirmed. The report records final row counts and explicitly skipped entries.

Automatic overlap removal requires an explicit bank and full account number, matching transaction reference, date and signed amount, and compatible balances where present. A similar description, date and amount alone require a review decision for matches across files or transaction sheets. Genuine repeat purchases and opposite-direction transfers are retained. If a statement omits identifying columns, use the overlap review to choose the correct copies.

Excel workbooks must be unencrypted and within 50 sheets, 100,000 rows per sheet, 128 columns, two million cells overall, and 100 MiB expanded ZIP content for XLSX. Open the workbook locally and save an unencrypted standard XLS or XLSX copy if necessary. Formula cells require stored calculated results.

PDF statements must contain selectable text in a recognizable transaction table. The importer uses ruled table cells when present, or text coordinates and the shared column aliases for unruled layouts. It preserves multi-line descriptions and page continuations, and displays PDF page and line positions for flagged transactions. PDFs have additional limits of 200 pages, 500,000 extracted characters, 50,000 physical text lines, 128 columns and a 25-second extraction timeout. Scanned pages and unsupported table layouts require another bank export in selectable-text PDF, CSV or Excel format.

Locked PDFs prompt for a password during import review. Encrypted bytes remain in local memory while awaiting retry, then are discarded after extraction or when the review is cleared. The original PDF and a decrypted copy are never saved by the app. Analysis data and downloaded reports are accessible without the original PDF password.

Native Axis Bank CSV, XLS and PDF layouts, and the SBI XLSX layout have been checked against local samples. Synthetic examples also exercise common layouts associated with other Indian banks. See the [roadmap verification records](roadmap.md#phase-1b-reliable-csv-imports-and-totals) and [text PDF verification](roadmap.md#phase-4-text-pdf-imports) for the evidence and gaps.

### Accounts, transfers and refunds

The Accounts page lets you register your own accounts with a nickname, bank and masked number (for example, `****1234`). Registrations are saved locally in `data/accounts.json` independently of rules and reports. Registration is optional. Assign an account to the appropriate statement or worksheet during preview, including when you use Private mode. Edits to an account registration affect future previews. Previously confirmed reports retain the account labels from their preview.

Matching references, equal opposite amounts, distinct explicitly assigned accounts and nearby posting dates (within three days) can identify an internal transfer. Same-day equal amounts or repeated nearby references with uncertain matches require review. A masked suffix is insufficient evidence of ownership. You can mark or undo an individual transfer from the report even when the other side is absent.

Cash flow shows the credits, debits and net movement for every included transaction by assigned account and in total. The financial summary excludes confirmed internal transfers. Incoming credits described as refunds or reversals reduce net expenses in the month received, including when the original purchase is outside the selected period. You can correct their treatment and category from the report. Unrecognized refund categories appear as Unallocated refunds. Savings is income minus net expenses, and the savings rate is available only with positive income. CSV exports include signed amounts, account labels and financial treatment for the visible transactions.

### Command Line Interface

Run the provided test pipeline:

```bash
python test_pipeline.py
```

Or use `main.py` to parse and analyze statements:

```python
from app.excel_importer import parse_statement
from app.categorizer import categorize_dataframe
from app.analyzer import analyze

# Parse a CSV, XLSX, XLS or text PDF statement
result = parse_statement("path/to/statement.xlsx")

# Check parser warnings and review requirements before calculating totals.
for warning in result.warnings:
    print(warning)
if result.review_required:
    raise ValueError("Correct the unresolved transaction direction before analysis.")

# Categorize transactions and generate analysis.
df = categorize_dataframe(result.df)
analysis = analyze(df, result.warnings)
```

## 📁 Project Structure

```
LedgerLens/
├── app/                              # Main application package
│   ├── analyzer.py                   # Transaction analysis logic
│   ├── categorizer.py                # Transaction categorization
│   ├── const.py                      # Category rules and configuration
│   ├── excel_importer.py              # Statement dispatch and Excel parsing
│   ├── pdf_importer.py                # Local text PDF extraction
│   ├── fast_api.py                   # FastAPI web server
│   ├── parser.py                     # CSV dialect detection and parsing
│   ├── statement_rows.py             # Shared transaction normalization and balances
│   ├── report_builder.py             # HTML report generation
│   ├── rules_store.py                # Rules management
│   └── templates/                    # HTML templates
│       ├── index.html                # Upload form
│       ├── report.html               # Report display
│       ├── review.html               # Transaction review UI
│       └── settings.html             # Rules editor
├── data/                             # Data files
│   └── rules.json                    # Stored categorization rules
├── reports/                          # Generated HTML reports
├── sessions/                         # Session state files
├── uploads/                          # Local uploaded statements
├── main.py                           # CLI entry point
├── test_pipeline.py                  # Test/example script
├── pyproject.toml                    # Project configuration
└── README.md                         # This file
```

## 🔧 Configuration

### Categorization Rules

Transaction categorization rules are defined in [app/const.py](app/const.py) as a list of tuples:

```python
CATEGORY_RULES: list[tuple[str, list[str], str]] = [
    ("Category Name", [r"pattern1", r"pattern2"], "credit|debit|both"),
    ...
]
```

- **Category Name**: The transaction category (e.g., "Income", "Groceries")
- **Patterns**: List of patterns matched against transaction descriptions. Plain text is a case-insensitive literal; use `case:` for a case-sensitive literal, `re:` for a case-insensitive regular expression, or `re:case:` for a case-sensitive regular expression.
- **Type**: "credit", "debit", or "both"

Rules run in order and the first match wins. New merchant rules go first. A debit-only merchant correction also stays out of the fallback lookup for refund credits. In Settings, move rules with the priority buttons and check an example payment against your draft. Warnings cover overlapping literal examples and identical regex patterns. The checker does not attempt to prove whether arbitrary regular expressions overlap.

Rules are validated before saving. Invalid regular expressions and malformed rule entries are rejected with an error that identifies the rule and pattern; the settings editor keeps the current edits visible so they can be corrected.

### Analysis privacy and retention

Standard analysis saves a local report and normalized session for reopening from Recent reports. Use Settings to change the retention period from its default of 180 days since the session was last saved. Expiry is enforced at startup and during normal use. Shortening retention can delete existing reports immediately. You can also delete a saved report and its session from Recent reports.

Private analysis stores the report and corrections in server memory. It can be reopened while active, expires after 15 minutes without a request for that session, and is discarded when the server restarts or you explicitly end it. Private corrections do not modify saved rules, and private reports never appear in Recent reports. Unfinished previews are memory-only in both modes. Uploads are bounded in memory, including large multipart uploads.

Explicit downloads remain on disk where you save them. An original PDF password does not protect the resulting analysis or its exports. Use the local server and keep any saved reports and downloads in a location appropriate for financial data.

Local rules and retention settings are stored in `data/rules.json` and `data/settings.json`. These are ignored by Git. Existing clones with a previously tracked `data/rules.json` can remove it from the Git index with `git rm --cached -- data/rules.json`, which preserves the local file.

### Adding Custom CSV Formats

Column name aliases are configurable in [app/const.py](app/const.py). Add your column names to the appropriate alias list:

```python
DATE_ALIASES = ["Date", "Tran Date", "Your Bank Date Column"]
DESCRIPTION_ALIASES = ["PARTICULARS", "Details", "Your Bank Description Column"]
DEBIT_ALIASES = ["Debit", "DR", "Debit Amount", "Your Bank Debit Column"]
CREDIT_ALIASES = ["Credit", "CR", "Credit Amount", "Your Bank Credit Column"]
```

These aliases apply to CSV, Excel and text PDF imports. The additional `AMOUNT_ALIASES`, `DIRECTION_ALIASES`, and `BALANCE_ALIASES` lists define the other supported fields. Debit/credit labels use their ordinary meaning unless running-balance evidence consistently establishes that both columns are reversed.

## 📊 API Endpoints

| Method | Endpoint           | Description                  |
| ------ | ------------------ | ---------------------------- |
| GET    | `/`                | Upload interface             |
| POST   | `/preview`         | Upload once and create a temporary import review |
| GET    | `/preview/{id}`    | Retrieve the current review revision |
| POST   | `/preview/{id}`    | Apply one mapping, row, sheet, date or overlap change |
| POST   | `/preview/{id}/files/{index}` | Replace one failed statement |
| DELETE | `/preview/{id}`    | Cancel an unfinished review |
| POST   | `/analyze`         | Confirm the reviewed revision or process direct uploads |
| GET    | `/report/{id}`     | View generated report        |
| GET    | `/review/{id}`     | Transaction review interface |
| POST   | `/review/{id}`     | Apply reclassifications      |
| GET    | `/settings`        | Category rules editor        |
| GET    | `/api/rules`       | Fetch rules as JSON          |
| POST   | `/api/rules`       | Save modified rules          |
| POST   | `/api/rules/reset` | Reset rules to defaults      |

## 🛠️ Dependencies

- **fastapi** (0.134.0+) - Modern web framework
- **uvicorn** (0.41.0+) - ASGI server
- **pandas** (3.0.1+) - Data processing
- **openpyxl** (3.1.5+) - Native XLSX reader
- **xlrd** (2.0.2+) - Native XLS reader
- **defusedxml** (0.7.1+) - Excel XML parser protection
- **pdfplumber** (0.11.11+) - Local text PDF reader with password support
- **jinja2** (3.1.6+) - Template engine
- **plotly** (6.5.2+) - Interactive visualizations
- **aiofiles** (25.1.0+) - Async file I/O
- **python-multipart** (0.0.22+) - Multipart form parsing

## 📝 Example Bank Statements

Invented CSV fixtures are available in `tests/fixtures/`. The workbook and PDF tests generate synthetic XLS, XLSX and PDF statements in temporary directories. Personal statements can be placed in the locally ignored `uploads/` directory.

## 🐛 Troubleshooting

### Port 8000 Already in Use

```bash
# Use a different port
uvicorn app.fast_api:app --reload --host 127.0.0.1 --port 8000
```

### Statement Parsing Errors

- Ensure your statement has recognizable transaction column names (see Configuration)
- Check that date format matches the parser's expectations
- Review warnings in the UI after upload

### Memory Issues with Large Files

If a statement exceeds the configured upload limits, split it into smaller files before uploading or adjust the upload limits in `app/const.py`. Excel workbook and PDF structure limits are defined in `app/excel_importer.py` and `app/pdf_importer.py`.

## 📄 License

This project is open source and available under the MIT License.

## 🤝 Contributing

Contributions are welcome! To contribute:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

## 📧 Support

For issues, questions, or suggestions, please open an issue on the repository.

---

**Happy analyzing! 📊**

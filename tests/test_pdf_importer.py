"""Synthetic multi-page PDFs, including protected and incomplete statements."""

from io import BytesIO

import pytest
from PIL import Image
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from app.statements.excel_importer import parse_statement_content
from app.statements.import_review import Preview, read_file
from app.statements.pdf_importer import _extract_pdf_rows, read_pdf_rows


def statement_pdf(password=None, invalid=False, scan=False, mixed_scan=False):
    stream = BytesIO()
    encryption = (
        StandardEncryption(password, ownerPassword="owner-only", strength=128)
        if password
        else None
    )
    canvas = Canvas(stream, pagesize=(612, 792), encrypt=encryption)
    positions = (35, 150, 345, 425, 515)

    def line(y, *values):
        for x, value in zip(positions, values):
            canvas.drawString(x, y, value)

    def scan_page():
        image = Image.new("RGB", (400, 500), "white")
        canvas.drawImage(ImageReader(image), 25, 40, 560, 700)
        canvas.drawString(35, 20, "Page 2 of 2")

    if scan:
        scan_page()
    else:
        line(755, "Statement of Account")
        line(725, "Date", "Description", "Debit", "Credit", "Balance")
        line(705, "", "Opening Balance", "", "", "100.00")
        line(685, "01/01/2024", "Salary", "", "1,000.25", "1,100.25")
        line(665, "05/01/2024", "UPI Coffee", "25.15", "", "1,075.10")
        line(20, "Page 1 of 2")
        canvas.showPage()
        if mixed_scan:
            scan_page()
        else:
            line(755, "Statement of Account")
            line(725, "Date", "Description", "Debit", "Credit", "Balance")
            line(705, "", "Shop")
            line(
                685,
                "" if invalid else "06/01/2024",
                "NEFT Rent",
                "100.10",
                "",
                "975.00",
            )
            line(665, "", "Closing Balance", "", "", "975.00")
            line(20, "Page 2 of 2")
    canvas.save()
    return stream.getvalue()


def ruled_statement_pdf(missing_date=False, outside_transaction=False):
    """Invented ruled ledger with centered amounts and top-aligned narration."""
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=(595, 842))
    edges = (36, 84, 130, 318, 381, 444, 533, 559)
    canvas.setFont("Helvetica", 8)

    def row(top, values, merged=(), height=24):
        for index, value in enumerate(values):
            if index in {
                cell for start, end in merged for cell in range(start + 1, end)
            }:
                continue
            end = next((end for start, end in merged if start == index), index + 1)
            canvas.rect(edges[index], top - height, edges[end] - edges[index], height)
            if not value:
                continue
            parts = value.split("\n")
            for line, part in enumerate(parts):
                y = top - (8 if len(parts) > 1 else 17) - line * 9
                if index in (3, 4, 5, 6):
                    canvas.drawRightString(edges[end] - 2, y, part)
                elif index == 2:
                    canvas.drawString(edges[index] + 2, y, part)
                else:
                    canvas.drawCentredString((edges[index] + edges[end]) / 2, y, part)

    canvas.drawString(36, 812, "Statement of Account")
    row(
        785,
        [
            "Tran Date",
            "Chq No",
            "Particulars",
            "Debit",
            "Credit",
            "Balance",
            "Init.\nBr",
        ],
    )
    row(761, ["", "", "OPENING BALANCE", "", "", "100.00", ""], merged=((0, 2), (2, 5)))
    row(
        737,
        [
            "01/01/2024",
            "",
            "ACH SALARY\nINVENTED EMPLOYER",
            "",
            "1,000.25",
            "1,100.25",
            "1234",
        ],
    )
    row(
        713,
        [
            "05/01/2024",
            "",
            "UPI/INVENTED MERCHANT\nCoffee Shop",
            "25.15",
            "",
            "1,075.10",
            "1234",
        ],
    )
    canvas.showPage()
    canvas.setFont("Helvetica", 8)
    # The continuation page deliberately has no repeated header.
    row(
        806,
        [
            "" if missing_date else "06/01/2024",
            "",
            "NEFT/INVENTED\nRent",
            "100.10",
            "",
            "975.00",
            "1234",
        ],
    )
    row(
        782,
        ["", "", "TRANSACTION TOTAL", "125.25", "1,000.25", "", ""],
        merged=((0, 2), (5, 7)),
    )
    row(758, ["", "", "CLOSING BALANCE", "", "", "975.00", ""], merged=((0, 2), (2, 5)))
    canvas.drawString(36, 700, "This is an invented statement for tests.")
    if outside_transaction:
        canvas.drawString(38, 680, "07/01/2024")
        canvas.drawString(132, 680, "Possible missing ledger transaction")
        canvas.drawString(345, 680, "10.00")
    canvas.save()
    return stream.getvalue()


def test_ruled_pdf_centered_dates_and_continuation_without_headers():
    file = read_file("ruled.pdf", ruled_statement_pdf())
    data, df = Preview([file], None, None).snapshot()
    assert data["can_confirm"], data
    assert data["counts"]["candidates"] == 3
    assert data["counts"]["unresolved"] == 0
    assert data["credit_total"] == 1000.25
    assert data["debit_total"] == 125.25
    assert df["description"].tolist() == [
        "ACH SALARY INVENTED EMPLOYER",
        "UPI/INVENTED MERCHANT Coffee Shop",
        "NEFT/INVENTED Rent",
    ]
    assert df["amount"].tolist() == [1000.25, -25.15, -100.10]
    assert (
        df["source_location"].tolist()[-1] == "PDF page 2, line 1 – PDF page 2, line 2"
    )
    assert file.tables[0].parsed.reconciliation["status"] == "reconciled"
    assert file.tables[0].parsed.reconciliation["matching_transitions"] == 3


def test_ruled_pdf_missing_date_still_requires_review():
    file = read_file("ruled.pdf", ruled_statement_pdf(missing_date=True))
    data, _ = Preview([file], None, None).snapshot()
    assert not data["can_confirm"]
    assert data["counts"]["candidates"] == 3
    assert data["counts"]["unresolved"] == 1
    assert data["credit_total"] is None
    assert (
        "missing or invalid date"
        in data["files"][0]["tables"][0]["flagged"][0]["issues"]
    )


def test_ruled_pdf_transaction_outside_table_blocks_import():
    file = read_file("ruled.pdf", ruled_statement_pdf(outside_transaction=True))
    assert "Possible transaction outside the ruled table" in file.error
    assert not file.tables


@pytest.mark.parametrize("password", [None, "test-only-secret"])
def test_pdf_spatial_rows_and_page_break(password):
    content = statement_pdf(password)
    initial = read_file("ledger.PDF", content)
    if password:
        assert initial.locked_content == content
        initial = read_file("ledger.PDF", content, password=password)
    else:
        direct = parse_statement_content("ledger.PDF", content)
        assert direct.df["amount"].tolist() == [1000.25, -25.15, -100.10]
    assert initial.locked_content is None
    assert not initial.error
    review = Preview([initial], None, None)
    data, df = review.snapshot()
    assert data["can_confirm"], data
    assert data["counts"]["candidates"] == 3
    assert data["credit_total"] == 1000.25
    assert data["debit_total"] == 125.25
    assert df["description"].tolist() == ["Salary", "UPI Coffee Shop", "NEFT Rent"]
    assert (
        df["source_location"].tolist()[1] == "PDF page 1, line 5 – PDF page 2, line 3"
    )
    assert data["files"][0]["tables"][0]["reconciliation"]["status"] == "reconciled"
    assert data["sample"][2]["location"] == "PDF page 2, line 4"


def test_pdf_missing_date_requires_correction():
    file = read_file("invalid.pdf", statement_pdf(invalid=True))
    review = Preview([file], None, None)
    data, _ = review.snapshot()
    assert not data["can_confirm"]
    assert data["credit_total"] is None
    row = data["files"][0]["tables"][0]["flagged"][-1]
    assert row["location"] == "PDF page 2, line 4"
    review.update(
        {
            "action": "correct",
            "file": 0,
            "table": 0,
            "row": row["row"],
            "date": "2024-01-06",
            "description": "NEFT Rent",
            "amount": "-100.10",
            "balance": "975.00",
        }
    )
    assert review.snapshot()[0]["can_confirm"]


@pytest.mark.parametrize(
    "content, message",
    [
        (b"%PDF-malformed", "damaged"),
        (b"not a pdf", "do not match"),
        (statement_pdf(scan=True), "scanned"),
        (statement_pdf(mixed_scan=True), "scanned"),
    ],
)
def test_pdf_invalid_file_blocks_entire_file(content, message):
    file = read_file("broken.pdf", content)
    assert message in file.error
    assert not file.tables


def test_pdf_page_limit(monkeypatch):
    monkeypatch.setattr("app.statements.pdf_importer.MAX_PAGES", 1)
    with pytest.raises(ValueError, match="between 1 and 1 pages"):
        _extract_pdf_rows(statement_pdf())


def test_pdf_worker_timeout(monkeypatch):
    monkeypatch.setattr("app.statements.pdf_importer.MAX_EXTRACTION_SECONDS", 0.01)
    with pytest.raises(ValueError, match="exceeded the time limit"):
        read_pdf_rows(statement_pdf())


LAYOUTS = {
    "Axis": "Tran Date|Particulars|Debit|Credit|Balance",
    "SBI": "Txn Date|Value Date|Description|Ref No/Cheque No|Debit|Credit|Balance",
    "HDFC": "Date|Narration|Value Date|Withdrawal Amt|Deposit Amt|Closing Balance",
    "ICICI": "Value Date|Transaction Date|Transaction Remarks|Withdrawal|Deposit|Balance",
    "Kotak": "Date|Narration|Amount|Balance",
    "IDFC FIRST": "Posting Date|Value Date|Details|Debit Amount|Credit Amount|Running Balance",
    "Canara": "Date|Particulars|Credit|Debit|Balance",
    "PNB": "Transaction Date|Description|Debit|Credit|Balance",
    "generic": "Posting Date|Details|Amount|Dr/Cr|Ledger Balance",
}


def spatial_pdf(rows, *, split=False, repeat=True, shift=12):
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=(940, 792))
    for index, row in enumerate(rows[1:]):
        canvas.setFont("Helvetica", 9)
        for column, (name, value) in enumerate(zip(rows[0], row)):
            x = 25 + column * 110 + index * shift
            if not index or repeat:
                first, _, rest = name.partition(" ") if split else (name, "", "")
                canvas.drawString(x, 750, first)
                if rest:
                    canvas.drawString(x, 738, rest)
            canvas.drawString(x, 710, value)
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


@pytest.mark.parametrize("bank", LAYOUTS)
def test_paired_ledger(bank, tmp_path, tmp_rules_file):
    from test_excel_importer import write_workbook

    from app.analysis.analyzer import analyze
    from app.categorization.categorizer import categorize_dataframe

    headings = LAYOUTS[bank].split("|")
    rows = [headings]
    for credit in (True, False):
        values = []
        for name in headings:
            if name == "Value Date":
                value = "07/02/2024"
            elif "Date" in name:
                value = "01/02/2024" if credit else "02/02/2024"
            elif "Balance" in name:
                value = "1000.25" if credit else "975.10"
            elif name.startswith(("Credit", "Deposit")):
                value = "1000.25" if credit else ""
            elif name.startswith(("Debit", "Withdrawal")):
                value = "" if credit else "25.15"
            elif name == "Amount":
                value = "1000.25" if credit else "25.15"
                if bank == "Kotak":
                    value += " CR" if credit else " DR"
            elif name == "Dr/Cr":
                value = "CR" if credit else "DR"
            elif name.startswith("Ref"):
                value = "REF01" if credit else "REF02"
            else:
                value = "Example Salary" if credit else "Example Cafe"
            values.append(value)
        rows.append(values)
    files = {
        "pdf": spatial_pdf(rows, split=bank in {"SBI", "IDFC FIRST", "generic"}),
        "csv": "\n".join(",".join(row) for row in rows).encode(),
    }
    for ext in ("xls", "xlsx"):
        files[ext] = write_workbook(
            tmp_path / f"sample.{ext}", {"Ledger": rows}
        ).read_bytes()
    charts = []
    for ext, content in files.items():
        file = read_file(f"sample.{ext}", content)
        data, df = Preview([file], None, None).snapshot()
        assert data["can_confirm"], file.error or data
        assert data["counts"]["candidates"] == data["counts"]["final"] == 2
        parsed = file.tables[0].parsed
        assert not parsed.warnings
        assert parsed.reconciliation["matching_transitions"] == 1
        assert df.date.dt.strftime("%Y-%m-%d").tolist() == ["2024-02-01", "2024-02-02"]
        assert df.description.tolist() == ["Example Salary", "Example Cafe"]
        assert df.amount.tolist() == [1000.25, -25.15]
        assert df.type.tolist() == ["credit", "debit"]
        assert df.balance.tolist() == [1000.25, 975.10]
        if ext == "pdf":
            line = 3 if bank in {"SBI", "IDFC FIRST", "generic"} else 2
            assert df.source_location.tolist() == [
                f"PDF page {p}, line {line}" for p in (1, 2)
            ]
        categorized = categorize_dataframe(df)
        assert categorized.category.tolist() == ["Income", "Dining"]
        result = analyze(categorized)
        assert (result.cash_in, result.cash_out, result.net_cash_flow) == (
            1000.25,
            25.15,
            975.10,
        )
        assert (result.total_income, result.total_expenses, result.net_savings) == (
            1000.25,
            25.15,
            975.10,
        )
        charts.append(
            (
                result.monthly,
                result.by_category,
                result.daily_expenses,
                result.top_merchants,
            )
        )
        assert charts[-1] == charts[0]


@pytest.mark.parametrize("limit", ["MAX_COLUMNS", "MAX_LINES", "MAX_CHARACTERS"])
def test_extraction_limits(monkeypatch, limit):
    monkeypatch.setattr(f"app.statements.pdf_importer.{limit}", 1)
    with pytest.raises(ValueError, match="limit"):
        _extract_pdf_rows(statement_pdf())


def test_file_and_worker_failures(monkeypatch):
    import subprocess

    with pytest.raises(ValueError, match="file size"):
        read_pdf_rows(b"%PDF-" + bytes(10 * 1024 * 1024))
    with pytest.raises(ValueError, match="inconsistent"):
        _extract_pdf_rows(statement_pdf().replace(b"/Count 2", b"/Count 3"))

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "private content")

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(ValueError, match="damaged") as error:
        read_pdf_rows(statement_pdf())
    assert "private" not in str(error.value)


def test_descending_and_headerless_pages():
    rows = [
        ["Date", "Description", "Credit", "Debit", "Balance"],
        ["02/02/2024", "Example Cafe", "", "25.15", "1,00,975.10"],
        ["01/02/2024", "Salary", "1,01,000.25", "", "1,01,000.25"],
    ]
    file = read_file("descending.pdf", spatial_pdf(rows, repeat=False, shift=0))
    assert file.tables[0].parsed.reconciliation["matching_transitions"] == 1
    data, df = Preview([file], None, None).snapshot()
    assert data["can_confirm"] and sorted(df.amount) == [-25.15, 101000.25]
    with pytest.raises(ValueError, match="continuation"):
        _extract_pdf_rows(spatial_pdf(rows, repeat=False, shift=45))


@pytest.mark.parametrize("account,expected", [("12345678", 1), ("XXXX5678", 0)])
def test_pdf_workbook_evidence(account, expected, tmp_path):
    from test_excel_importer import write_workbook

    header = ["Date", "Description", "Amount", "Bank", "Account", "UTR"]
    row = ["01/01/2024", "Cafe", "-25.15", "Example", account, "REF1"]
    repeat = [*row[:-1], "REF2"]
    book = write_workbook(tmp_path / "ledger.xls", {"Ledger": [header, row]})
    preview = Preview(
        [
            read_file("a.pdf", spatial_pdf([header, row, repeat])),
            read_file(book.name, book.read_bytes()),
        ],
        None,
        None,
    )
    data, _ = preview.snapshot()
    assert data["counts"]["duplicates"] == expected
    if not expected:
        assert not data["can_confirm"]
        (group,) = data["overlaps"]
        preview.update(
            {
                "action": "overlap",
                "group": group["id"],
                "remove": [group["rows"][-1]["id"]],
            }
        )
    data, df = preview.snapshot()
    assert data["can_confirm"] and df.amount.tolist() == [-25.15, -25.15]


def test_alias_continuation_and_footer_amount():
    from app.statements.statement_rows import normalize_rows

    stream = BytesIO()
    canvas = Canvas(stream)
    for headings in [
        ("Date", "Details", "Amount"),
        ("Posting Date", "Narration", "Amount"),
    ]:
        for x, name, value in zip(
            (30, 145, 465),
            headings,
            ("01/02/2024", "Example Cafe with several words", "-25.15"),
        ):
            canvas.drawString(x, 750, name)
            canvas.drawString(x, 725, value)
        if headings[0] == "Posting Date":
            canvas.drawString(465, 52, "-5.00")
            canvas.drawString(30, 32, "Page 2 of 2")
        canvas.showPage()
    canvas.save()
    parsed = normalize_rows(_extract_pdf_rows(stream.getvalue()))
    assert parsed.candidate_count == 3 and parsed.review_required
    assert len(parsed.records) == 2
    assert parsed.issues[-1]["location"] == "PDF page 2, line 3"


def outlined_ledger(*, bank="State Bank of India", debit="25.15"):
    """Only Balance is selectable in this synthetic seven-column heading."""
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=(595, 842))
    canvas.drawString(25, 770, "Synthetic cover metadata")
    canvas.showPage()

    def grid(top, widths, values):
        canvas.setFont("Helvetica", 8)
        x = 20
        for width, text in zip(widths, values):
            canvas.rect(x, top - 24, width, 24)
            canvas.drawString(x + 2, top - 14, text)
            x += width

    for day in (1, 2):
        if day == 1:
            canvas.drawString(20, 810, bank)
        widths = [55, 55, 150, 50, 80, 80, 85]
        grid(775, widths, [""] * 6 + ["Balance"])
        grid(
            751,
            widths,
            [
                "07/02/2024",
                f"0{day}/02/2024",
                "Example Salary" if day == 1 else "Example Cafe",
                "-",
                "-" if day == 1 else "25.15",
                "1000.25" if day == 1 else "-",
                "1000.25" if day == 1 else "975.10",
            ],
        )
        if day == 2:
            widths = [110, 60, 60, 100, 100, 125]
            grid(660, widths, ["Statement Summary", "", "", "", "", ""])
            grid(
                636,
                widths,
                [
                    "Brought Forward( )",
                    "Dr Count",
                    "Cr Count",
                    "Total Debits( )",
                    "Total Credits( )",
                    "Closing Balance( )",
                ],
            )
            grid(612, widths, ["0.00CR", "1", "1", debit, "1000.25", "975.10CR"])
        canvas.showPage()
    canvas.save()
    return stream.getvalue()


def test_outlined_ledger_requires_evidence():
    file = read_file("outlined.pdf", outlined_ledger())
    data, df = Preview([file], None, None).snapshot()
    assert data["can_confirm"], file.error
    assert df.date.dt.day.tolist() == [1, 2]
    assert df.amount.tolist() == [1000.25, -25.15]
    assert df.source_location.tolist() == ["PDF page 2, line 3", "PDF page 3, line 2"]
    assert file.tables[0].parsed.reconciliation["matching_transitions"] == 2
    assert "Synthetic cover" not in str(data)
    with pytest.raises(ValueError, match="summary"):
        _extract_pdf_rows(outlined_ledger(debit="15.25"))
    with pytest.raises(ValueError, match="recognized header"):
        _extract_pdf_rows(outlined_ledger(bank="Other Bank"))

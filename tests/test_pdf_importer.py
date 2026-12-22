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
    encryption = StandardEncryption(password, ownerPassword="owner-only", strength=128) if password else None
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
            line(685, "" if invalid else "06/01/2024", "NEFT Rent", "100.10", "", "975.00")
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
            if index in {cell for start, end in merged for cell in range(start + 1, end)}:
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
    row(785, ["Tran Date", "Chq No", "Particulars", "Debit", "Credit", "Balance", "Init.\nBr"])
    row(761, ["", "", "OPENING BALANCE", "", "", "100.00", ""], merged=((0, 2), (2, 5)))
    row(737, ["01/01/2024", "", "ACH SALARY\nINVENTED EMPLOYER", "", "1,000.25", "1,100.25", "1234"])
    row(713, ["05/01/2024", "", "UPI/INVENTED MERCHANT\nCoffee Shop", "25.15", "", "1,075.10", "1234"])
    canvas.showPage()
    canvas.setFont("Helvetica", 8)
    # The continuation page deliberately has no repeated header.
    row(806, ["" if missing_date else "06/01/2024", "", "NEFT/INVENTED\nRent", "100.10", "", "975.00", "1234"])
    row(782, ["", "", "TRANSACTION TOTAL", "125.25", "1,000.25", "", ""], merged=((0, 2), (5, 7)))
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
    assert df["source_location"].tolist()[-1] == "PDF page 2, line 1 – PDF page 2, line 2"
    assert file.tables[0].parsed.reconciliation["status"] == "reconciled"
    assert file.tables[0].parsed.reconciliation["matching_transitions"] == 3


def test_ruled_pdf_missing_date_still_requires_review():
    file = read_file("ruled.pdf", ruled_statement_pdf(missing_date=True))
    data, _ = Preview([file], None, None).snapshot()
    assert not data["can_confirm"]
    assert data["counts"]["candidates"] == 3
    assert data["counts"]["unresolved"] == 1
    assert data["credit_total"] is None
    assert "missing or invalid date" in data["files"][0]["tables"][0]["flagged"][0]["issues"]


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
    assert df["source_location"].tolist()[1] == "PDF page 1, line 5 – PDF page 2, line 3"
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
    review.update({"action": "correct", "file": 0, "table": 0, "row": row["row"],
                   "date": "2024-01-06", "description": "NEFT Rent",
                   "amount": "-100.10", "balance": "975.00"})
    assert review.snapshot()[0]["can_confirm"]


@pytest.mark.parametrize("content, message", [
    (b"%PDF-malformed", "damaged"),
    (b"not a pdf", "do not match"),
    (statement_pdf(scan=True), "scanned"),
    (statement_pdf(mixed_scan=True), "scanned"),
])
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


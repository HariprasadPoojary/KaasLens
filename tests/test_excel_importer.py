"""Entirely synthetic Excel statements, written in both native formats."""

from datetime import datetime

import openpyxl
import pytest
import xlwt
from fastapi.testclient import TestClient
import app.fast_api as fast_api
import app.categorization.rules_store as rules_store

from app.statements.excel_importer import parse_statement


def write_workbook(path, sheets):
    if path.suffix.lower() == ".xlsx":
        book = openpyxl.Workbook()
        book.remove(book.active)
        for name, rows in sheets.items():
            sheet = book.create_sheet(name)
            for row in rows:
                sheet.append(row)
        book.save(path)
    else:
        book = xlwt.Workbook()
        date_style = xlwt.easyxf(num_format_str="DD/MM/YYYY")
        for name, rows in sheets.items():
            sheet = book.add_sheet(name)
            for i, row in enumerate(rows):
                for j, value in enumerate(row):
                    if value is not None:
                        if isinstance(value, datetime):
                            sheet.write(i, j, value, date_style)
                        else:
                            sheet.write(i, j, value)
        book.save(str(path))
    return path


@pytest.fixture(params=[".xlsx", ".xls"])
def workbook(tmp_path, request):
    return write_workbook(tmp_path / ("unknown-bank" + request.param), {
        "Summary": [["Monthly statement"], ["Total", 123]],
        "Ledger": [[], ["Statement period"],
            ["Transaction Date", "Value Date", "Narration", "Withdrawal Amount (INR)", "Deposit Amount", "Closing Balance"],
            [datetime(2024, 1, 4), "05/01/2024", "Salary", None, 60000.25, 60000.25],
            ["06/01/2024", "07/01/2024", "Cafe", "₹1,250.15", None, 58750.10],
            ["Transaction Date", "Value Date", "Narration", "Withdrawal Amount (INR)", "Deposit Amount", "Closing Balance"],
            [None, None, "Total", 1250.15, 60000.25, 58750.10]],
        "Other ledger": [["Posting Date", "Details", "Amount", "Dr/Cr"],
            ["10.01.2024", "Transfer", "1,000.50", "CR"],
            ["11.01.2024", "Shop", "50.25", "Dr"],
            ["12.01.2024", "Ambiguous", 100, "unknown"]],
    })


def test_workbook_detection_and_preselection(workbook):
    result = parse_statement(str(workbook))
    assert result.df["amount"].tolist() == [60000.25, -1250.15, 1000.50, -50.25]
    assert result.df["type"].tolist() == ["credit", "debit", "credit", "debit"]
    assert result.df["date"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-04", "2024-01-06", "2024-01-10", "2024-01-11"]
    assert result.df["source_row"].tolist() == [4, 5, 2, 3]
    assert result.df["source_sheet"].tolist() == ["Ledger", "Ledger", "Other ledger", "Other ledger"]
    assert [(sheet["name"], sheet["selected"], sheet["transaction_count"]) for sheet in result.sheets] == [
        ("Summary", False, 0), ("Ledger", True, 2), ("Other ledger", True, 2)]
    assert result.warnings == ["Sheet Other ledger, row 4: unknown debit or credit indicator; excluded from totals."]


def test_select_sheets(workbook):
    result = parse_statement(str(workbook), ["Ledger"])
    assert result.row_count == 2
    assert result.df["amount"].sum() == pytest.approx(58750.10)
    assert not result.warnings
    assert result.sheets[1]["footer"] == {"start_row": 6, "end_row": 7}
    with pytest.raises(ValueError, match="unknown or non-transaction"):
        parse_statement(str(workbook), ["Summary"])


@pytest.mark.parametrize("extension", [".xlsx", ".xls"])
def test_signed_amount_with_no_balance(tmp_path, extension):
    path = write_workbook(tmp_path / ("signed" + extension), {"Transactions": [
        ["Txn Date", "Description", "Amount"],
        ["2024-03-01", "Salary", "1,00,000.50"],
        ["2024-03-02", "Expense", "(50.25)"],
    ]})
    assert parse_statement(str(path)).df["amount"].tolist() == [100000.50, -50.25]


@pytest.mark.parametrize("extension", [".xlsx", ".xls"])
def test_mislabeled_file(tmp_path, extension):
    path = tmp_path / ("bad" + extension)
    path.write_text("not a workbook")
    with pytest.raises(ValueError, match="contents do not match"):
        parse_statement(str(path))


@pytest.mark.parametrize("extension", [".xlsx", ".xls"])
@pytest.mark.parametrize("layout", ["axis", "sbi", "hdfc", "icici", "kotak", "idfc", "canara", "pnb"])
def test_researched_layout_examples(tmp_path, monkeypatch, extension, layout):
    # Native Axis/SBI headings come from local exports. Other banks are synthetic
    # layout hypotheses, based on the sources and gaps recorded in roadmap.md.
    layouts = {
        "axis": (["SRL NO", "Tran Date", "CHQNO", "PARTICULARS", "DR", "CR", "BAL", "SOL"],
                 [[1, "01-02-2024", "R1", "Salary", None, 60000.25, 60000.25, "A"],
                  [2, "02-02-2024", "R2", "Cafe", 1250.15, None, 58750.10, "A"]]),
        "sbi": (["Date", "Details", "Ref No/Cheque No", "Debit", "Credit", "Balance"],
                [["01/02/2024", "Salary", "R1", None, 60000.25, 60000.25],
                 ["02/02/2024", "Cafe", "R2", 1250.15, None, 58750.10],
                 ["Statement counts"], ["Opening Balance", "Dr Count", "Cr Count", "Total Debit", "Total Credit", "Closing Balance"],
                 [0, 1, 1, 1250.15, 60000.25, 58750.10], ["Computer generated statement"]]),
        "hdfc": (["Date", "Narration", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
                 [["01/02/2024", "Salary", "02/02/2024", None, 60000.25, 60000.25],
                  ["02/02/2024", "Cafe", "03/02/2024", 1250.15, None, 58750.10]]),
        "icici": (["Value Date", "Transaction Date", "Transaction Remarks", "Withdrawal Amount (INR)", "Deposit Amount (INR)", "Balance (INR)"],
                  [["02.02.2024", "01.02.2024", "Salary", 0, 60000.25, 60000.25],
                   ["03.02.2024", "02.02.2024", "Cafe", 1250.15, 0, 58750.10]]),
        "kotak": (["Date", "Narration", "Amount", "Balance"],
                  [["01-Feb-24", "Salary", "60,000.25 (Cr)", "60,000.25 (Cr)"],
                   ["02-Feb-24", "Cafe", "1,250.15 (Dr)", "58,750.10 (Cr)"]]),
        "idfc": (["Transaction Date", "Value Date", "Particulars", "Withdrawal", "Deposit", "Balance"],
                 [["01/02/2024", "02/02/2024", "Salary", None, 60000.25, 60000.25],
                  ["02/02/2024", "03/02/2024", "Cafe", 1250.15, None, 58750.10]]),
        "canara": (["Posting Date", "Particulars", "Debit Amount", "Credit Amount"],
                   [["01/02/2024", "Salary", None, 60000.25], ["02/02/2024", "Cafe", 1250.15, None]]),
        "pnb": (["Txn Date", "Description", "Transaction Amount", "Debit/Credit"],
                [["01/02/2024", "Salary", 60000.25, "Credit"], ["02/02/2024", "Cafe", 1250.15, "Debit"]]),
    }
    header, rows = layouts[layout]
    path = write_workbook(tmp_path / (layout + extension), {"Statement": [["Bank statement"]] * 16 + [header] + rows})
    result = parse_statement(str(path))
    assert result.df["date"].dt.strftime("%Y-%m-%d").tolist() == ["2024-02-01", "2024-02-02"]
    assert result.df["amount"].tolist() == [60000.25, -1250.15]
    assert result.df["amount"].sum() == pytest.approx(58750.10)
    assert not result.warnings
    for field in ("UPLOAD_DIR", "REPORT_DIR", "SESSION_DIR", "DATA_DIR"):
        directory = tmp_path / field
        directory.mkdir()
        monkeypatch.setattr(fast_api, field, directory)
    monkeypatch.setattr(rules_store, "DATA_DIR", fast_api.DATA_DIR)
    monkeypatch.setattr(rules_store, "RULES_FILE", fast_api.DATA_DIR / "rules.json")
    with TestClient(fast_api.app) as client:
        files = {"files": (path.name, path.read_bytes())}
        preview = client.post("/preview", files=files)
        assert preview.status_code == 200
        reviewed = preview.json()
        assert reviewed["transaction_count"] == 2
        assert reviewed["credit_total"] == 60000.25
        assert reviewed["debit_total"] == 1250.15
        assert reviewed["can_confirm"]
        assert not any(table["mapping_required"] for file in reviewed["files"] for table in file["tables"])
        analyzed = client.post("/analyze", json={"preview_id": reviewed["preview_id"], "revision": reviewed["revision"]})
        assert analyzed.status_code == 200
        report = client.get(analyzed.json()["report_url"])
        assert report.status_code == 200
        assert "₹60,000.25" in report.text
        assert "₹1,250.15" in report.text
        assert "₹58,750.10" in report.text

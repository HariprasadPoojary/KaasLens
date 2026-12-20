"""HTTP route coverage with all writable app data redirected to pytest temp dirs."""

import pickle
import os
import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import app.fast_api as fast_api
import app.rules_store as rules_store
from app import const
from app.const import CATEGORY_RULES
from app.report_builder import generate_report
from test_excel_importer import write_workbook


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Keep every route's filesystem writes inside this test's temporary tree."""
    upload_dir = tmp_path / "uploads"
    report_dir = tmp_path / "reports"
    session_dir = tmp_path / "sessions"
    data_dir = tmp_path / "data"
    for path in (upload_dir, report_dir, session_dir, data_dir):
        path.mkdir()

    monkeypatch.setattr(fast_api, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(fast_api, "REPORT_DIR", report_dir)
    monkeypatch.setattr(fast_api, "SESSION_DIR", session_dir)
    monkeypatch.setattr(rules_store, "DATA_DIR", data_dir)
    monkeypatch.setattr(rules_store, "RULES_FILE", data_dir / "rules.json")

    # Route tests exercise the response and workflow; keep generated artifacts tiny.
    def write_report(analysis, output_path, session_id=None):
        from pathlib import Path

        Path(output_path).write_text(f"report:{session_id}", encoding="utf-8")

    monkeypatch.setattr(fast_api, "generate_report", write_report)
    with TestClient(fast_api.app) as test_client:
        yield test_client


VALID_CSV = """Date,PARTICULARS,Debit,Credit,Balance
01/01/2024,ACH-CR SALARY,,50000,50000
05/01/2024,UPI/Zomato Food,500,,49500
"""


def test_analyze_rejects_non_csv_upload(client, tmp_path):
    response = client.post(
        "/analyze", files={"files": ("statement.txt", b"not a csv", "text/plain")}
    )

    assert response.status_code == 400
    assert "Only CSV, XLSX and XLS files" in response.json()["error"]
    assert list((tmp_path / "uploads").iterdir()) == []


@pytest.mark.parametrize("extension", [".XLSX", ".XLS"])
def test_excel_mixed_preview_sheet_selection_and_real_report(client, tmp_path, monkeypatch, extension):
    workbook = write_workbook(tmp_path / ("ledger" + extension), {
        "Expenses": [["Date", "Description", "Amount"], ["2024-02-01", "Cafe", -1250.15]],
        "Income": [["Date", "Description", "Amount"], ["2024-02-02", "Salary", 60000.25]],
        "Notes": [["Notes only"]],
    })
    uploaded = [("files", (workbook.name, workbook.read_bytes())), ("files", ("statement.csv", VALID_CSV))]
    preview = client.post("/preview", files=uploaded)
    assert preview.status_code == 200
    assert preview.json()["transaction_count"] == 4
    assert preview.json()["credit_total"] == 110000.25
    assert preview.json()["debit_total"] == 1750.15
    assert [s["selected"] for s in preview.json()["files"][0]["sheets"]] == [True, True, False]

    selection = {"sheet_selection": json.dumps({"0": ["Expenses"]})}
    updated = client.post("/preview", files=uploaded, data=selection)
    assert updated.status_code == 200
    assert updated.json()["transaction_count"] == 3
    assert updated.json()["credit_total"] == 50000
    assert updated.json()["debit_total"] == 1750.15
    assert updated.json()["sample"][-1]["sheet"] == "Expenses"
    assert updated.json()["sample"][-1]["row"] == 2

    monkeypatch.setattr(fast_api, "generate_report", generate_report)
    analysis = client.post("/analyze", files=uploaded, data=selection)
    assert analysis.status_code == 200
    url = analysis.json()["report_url"]
    report = client.get(url)
    assert report.status_code == 200
    assert "₹50,000.00" in report.text and "₹1,750.15" in report.text and "₹48,249.85" in report.text
    assert 'data-amount="-1250.15"' in report.text
    with (tmp_path / "sessions" / (url.split("/")[-1] + ".pkl")).open("rb") as source:
        df = pickle.load(source)["df"]
    assert df.loc[df["source_sheet"] == "Expenses", "source_row"].tolist() == [2]
    assert list((tmp_path / "uploads").iterdir()) == []


@pytest.mark.parametrize("route", ["/preview", "/analyze"])
@pytest.mark.parametrize("filename,content", [("broken.xlsx", b"PK\x03\x04bad"), ("wrong.xls", b"not Excel"), ("wrong.csv", b"PK\x03\x04bad")])
def test_reject_invalid_workbooks(client, tmp_path, route, filename, content):
    response = client.post(route, files={"files": (filename, content)})
    assert response.status_code == 422
    assert list((tmp_path / "uploads").iterdir()) == []


def test_analyze_rejects_bad_date_range(client, tmp_path):
    response = client.post(
        "/analyze",
        files={"files": ("statement.csv", VALID_CSV, "text/csv")},
        data={"date_from": "2024-02-01", "date_to": "2024-01-01"},
    )

    assert response.status_code == 400
    assert "on or before" in response.json()["error"]
    assert list((tmp_path / "uploads").iterdir()) == []


def test_analyze_returns_error_and_cleans_upload_after_parse_failure(client, tmp_path):
    response = client.post(
        "/analyze",
        files={"files": ("statement.csv", b"not,a,valid,bank,statement\n", "text/csv")},
    )

    assert response.status_code == 422
    assert "Could not read statement.csv" in response.json()["error"]
    assert list((tmp_path / "uploads").iterdir()) == []


def test_preview_returns_detected_columns_summary_warnings_and_sample_without_saving(client, tmp_path):
    response = client.post(
        "/preview", files={"files": ("statement.csv", VALID_CSV, "text/csv")}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["transaction_count"] == 2
    assert body["date_range"] == ["2024-01-01", "2024-01-05"]
    assert body["files"][0]["detected_columns"] == {
        "date": "Date",
        "description": "PARTICULARS",
        "debit": "Debit",
        "credit": "Credit",
        "balance": "Balance",
    }
    assert body["sample"][0]["description"] == "ACH-CR SALARY"
    assert list((tmp_path / "uploads").iterdir()) == []
    assert list((tmp_path / "sessions").iterdir()) == []
    assert list((tmp_path / "reports").iterdir()) == []


def test_preview_reports_actionable_parse_errors_and_cleans_upload(client, tmp_path):
    response = client.post(
        "/preview",
        files={"files": ("broken.csv", b"not,a,valid,bank,statement\n", "text/csv")},
    )

    assert response.status_code == 422
    assert "Could not preview broken.csv" in response.json()["error"]
    assert "supported bank statement CSV" in response.json()["error"]
    assert list((tmp_path / "uploads").iterdir()) == []


def test_analyze_success_saves_session_and_report_then_cleans_upload(client, tmp_path):
    response = client.post(
        "/analyze", files={"files": ("statement.CSV", VALID_CSV, "text/csv")}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["report_url"].startswith("/report/")
    assert body["other_count"] >= 0
    session_id = body["report_url"].rsplit("/", 1)[-1]
    assert (tmp_path / "sessions" / f"{session_id}.pkl").is_file()
    assert (tmp_path / "reports" / f"report_{session_id}.html").read_text() == (
        f"report:{session_id}"
    )
    assert list((tmp_path / "uploads").iterdir()) == []


def test_analyze_accepts_file_just_under_configured_size_limit(
    client, monkeypatch
):
    content = VALID_CSV.encode()
    monkeypatch.setattr(const, "MAX_FILE_SIZE_BYTES", len(content) + 1)

    response = client.post(
        "/analyze", files={"files": ("statement.csv", content, "text/csv")}
    )

    assert response.status_code == 200


def test_analyze_rejects_file_over_configured_size_limit(client, monkeypatch):
    content = VALID_CSV.encode() + b"\n\n"
    monkeypatch.setattr(
        const, "MAX_FILE_SIZE_BYTES", len(VALID_CSV.encode()) + 1
    )

    response = client.post(
        "/analyze", files={"files": ("statement.csv", content, "text/csv")}
    )

    assert response.status_code == 413
    assert "Each file must be at most" in response.json()["error"]


def test_analyze_accepts_file_count_at_configured_limit(client, monkeypatch):
    monkeypatch.setattr(const, "MAX_UPLOAD_FILES", 2)

    response = client.post(
        "/analyze",
        files=[
            ("files", ("one.csv", VALID_CSV, "text/csv")),
            ("files", ("two.csv", VALID_CSV, "text/csv")),
        ],
    )

    assert response.status_code == 200


def test_analyze_rejects_file_count_over_configured_limit(client, monkeypatch):
    monkeypatch.setattr(const, "MAX_UPLOAD_FILES", 2)

    response = client.post(
        "/analyze",
        files=[
            ("files", ("one.csv", VALID_CSV, "text/csv")),
            ("files", ("two.csv", VALID_CSV, "text/csv")),
            ("files", ("three.csv", VALID_CSV, "text/csv")),
        ],
    )

    assert response.status_code == 413
    assert "maximum is 2 files" in response.json()["error"]


def test_analyze_accepts_request_just_under_total_size_limit(
    client, monkeypatch
):
    boundary = "upload-boundary"
    content = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="files"; filename="statement.csv"\r\n'
        "Content-Type: text/csv\r\n\r\n"
    ).encode() + VALID_CSV.encode() + f"\r\n--{boundary}--\r\n".encode()
    monkeypatch.setattr(
        const, "MAX_REQUEST_SIZE_BYTES", len(content) + 1
    )

    response = client.post(
        "/analyze",
        content=content,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )

    assert response.status_code == 200


def test_analyze_rejects_request_over_total_size_limit(client, monkeypatch):
    boundary = "upload-boundary"
    content = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="files"; filename="statement.csv"\r\n'
        "Content-Type: text/csv\r\n\r\n"
    ).encode() + VALID_CSV.encode() + f"\r\n--{boundary}--\r\n".encode()
    monkeypatch.setattr(
        const, "MAX_REQUEST_SIZE_BYTES", len(content) + 1
    )

    response = client.post(
        "/analyze",
        content=content + b"  ",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )

    assert response.status_code == 413
    assert "maximum total request size" in response.json()["error"]


def test_home_page_displays_configured_upload_limits(client, monkeypatch):
    monkeypatch.setattr(const, "MAX_UPLOAD_FILES", 3)
    monkeypatch.setattr(const, "MAX_FILE_SIZE_BYTES", 2 * 1024 * 1024)
    monkeypatch.setattr(const, "MAX_REQUEST_SIZE_BYTES", 7 * 1024 * 1024)

    response = client.get("/")

    assert response.status_code == 200
    assert "up to 3 CSV or Excel files" in response.text
    assert "2 MiB per file" in response.text
    assert "7 MiB total per upload" in response.text


def test_report_and_review_return_404_for_missing_artifacts(client):
    missing_id = "0123456789"

    report = client.get(f"/report/{missing_id}")
    review = client.get(f"/review/{missing_id}")
    submission = client.post(
        f"/review/{missing_id}", json={"overrides": {"0": "Dining"}}
    )

    assert report.status_code == 404
    assert "Report not found" in report.text
    assert review.status_code == 404
    assert "Session not found" in review.text
    assert submission.status_code == 404
    assert submission.json() == {"error": "Session not found."}


def test_report_refreshes_older_saved_html(client, tmp_path, monkeypatch):
    session_id = "abcdef1234"
    session_dir = tmp_path / "sessions"
    report_dir = tmp_path / "reports"
    transactions = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-05"]),
            "description": ["SALARY", "RENT"],
            "amount": [50000.0, -15000.0],
            "type": ["credit", "debit"],
            "category": ["Income", "Housing"],
        }
    )
    with (session_dir / f"{session_id}.pkl").open("wb") as session_file:
        pickle.dump({"df": transactions, "warnings": []}, session_file)
    report_path = report_dir / f"report_{session_id}.html"
    report_path.write_text('<tr data-date="01 Jan 202">old report</tr>', encoding="utf-8")

    def write_current_report(analysis, output_path, session_id=None):
        from pathlib import Path

        Path(output_path).write_text(
            f'<meta name="financial-analyzer-report-version" content="{fast_api.REPORT_VERSION}">'
            '<tr data-date="2024-01-01">refreshed report</tr>',
            encoding="utf-8",
        )

    monkeypatch.setattr(fast_api, "generate_report", write_current_report)

    response = client.get(f"/report/{session_id}")

    assert response.status_code == 200
    assert 'data-date="2024-01-01"' in response.text
    assert response.headers["cache-control"] == "no-cache"


def test_review_renders_session_and_accepts_override(client, tmp_path):
    session_id = "0123456789"
    frame = pd.DataFrame(
        {
            "date": [pd.Timestamp("2024-01-05")],
            "description": ["UPI unknown shop"],
            "amount": [-250.0],
            "type": ["debit"],
            "category": ["Other"],
        }
    )
    with (tmp_path / "sessions" / f"{session_id}.pkl").open("wb") as session_file:
        pickle.dump({"df": frame, "warnings": []}, session_file)

    page = client.get(f"/review/{session_id}")
    assert page.status_code == 200
    assert "UPI unknown shop" in page.text
    assert 'data-idx="0"' in page.text
    assert f"/report/{session_id}" in page.text

    submitted = client.post(
        f"/review/{session_id}", json={"overrides": {"0": "Dining"}}
    )
    assert submitted.status_code == 200
    assert submitted.json() == {"report_url": f"/report/{session_id}"}
    with (tmp_path / "sessions" / f"{session_id}.pkl").open("rb") as session_file:
        saved = pickle.load(session_file)
    assert saved["df"].at[0, "category"] == "Dining"
    assert (tmp_path / "reports" / f"report_{session_id}.html").is_file()


def test_review_rejects_bad_submission_without_changing_session(client, tmp_path):
    session_id = "0123456789"
    frame = pd.DataFrame(
        {
            "date": [pd.Timestamp("2024-01-05")],
            "description": ["UPI unknown shop"],
            "amount": [-250.0],
            "type": ["debit"],
            "category": ["Other"],
        }
    )
    with (tmp_path / "sessions" / f"{session_id}.pkl").open("wb") as session_file:
        pickle.dump({"df": frame, "warnings": []}, session_file)

    response = client.post(
        f"/review/{session_id}", json={"overrides": {"9": "Dining"}}
    )

    assert response.status_code == 400
    assert response.json() == {"error": "Invalid transaction index."}
    with (tmp_path / "sessions" / f"{session_id}.pkl").open("rb") as session_file:
        saved = pickle.load(session_file)
    assert saved["df"].at[0, "category"] == "Other"
    assert list((tmp_path / "reports").iterdir()) == []


def test_rules_api_reads_saves_and_resets_rules(client):
    initial = client.get("/api/rules")
    assert initial.status_code == 200
    assert initial.json() == [
        {"category": category, "patterns": patterns, "txn_type": txn_type}
        for category, patterns, txn_type in CATEGORY_RULES
    ]

    custom_rules = [
        {"category": "Dining", "patterns": ["Cafe"], "txn_type": "debit"}
    ]
    saved = client.post("/api/rules", json=custom_rules)
    assert saved.status_code == 200
    assert saved.json() == {"ok": True, "count": 1}
    assert client.get("/api/rules").json() == custom_rules

    reset = client.post("/api/rules/reset")
    assert reset.status_code == 200
    assert reset.json() == {"ok": True}
    assert client.get("/api/rules").json() == initial.json()


@pytest.mark.parametrize("body", [{"bad": "shape"}, {"category": "Dining"}, "not a list"])
def test_rules_api_reports_invalid_save_payload(client, body):
    response = client.post("/api/rules", json=body)

    assert response.status_code == 400
    assert "error" in response.json()


def test_rules_api_names_invalid_pattern_and_preserves_saved_rules(client):
    existing = [{"category": "Dining", "patterns": ["Cafe"], "txn_type": "debit"}]
    assert client.post("/api/rules", json=existing).status_code == 200

    response = client.post(
        "/api/rules",
        json=[{"category": "Dining", "patterns": ["re:[invalid"], "txn_type": "debit"}],
    )

    assert response.status_code == 400
    assert "Dining" in response.json()["error"]
    assert "re:[invalid" in response.json()["error"]
    assert client.get("/api/rules").json() == existing


def test_cleanup_expired_artifacts_removes_only_old_app_artifacts(client, tmp_path, monkeypatch):
    import app.fast_api as fast_api

    retention = const.ARTIFACT_RETENTION_DAYS * 24 * 60 * 60
    now = 2_000_000_000
    artifact_root = tmp_path / "cleanup"
    sessions = artifact_root / "sessions"
    reports = artifact_root / "reports"
    sessions.mkdir(parents=True)
    reports.mkdir()
    monkeypatch.setattr(fast_api, "SESSION_DIR", sessions)
    monkeypatch.setattr(fast_api, "REPORT_DIR", reports)

    old_id = "a" * 10
    recent_id = "b" * 10
    old_session = sessions / f"{old_id}.pkl"
    recent_session = sessions / f"{recent_id}.pkl"
    old_report = reports / f"report_{old_id}.html"
    recent_report = reports / f"report_{recent_id}.html"
    malformed_old_session = sessions / f"{'c' * 10}.pkl"
    unrelated_old_file = sessions / "user-notes.pkl"
    for path in (old_session, recent_session, old_report, recent_report, malformed_old_session, unrelated_old_file):
        path.write_text("artifact", encoding="utf-8")
    os.utime(old_session, (now - retention - 1, now - retention - 1))
    os.utime(old_report, (now - retention - 1, now - retention - 1))
    os.utime(malformed_old_session, (now - retention - 1, now - retention - 1))
    os.utime(unrelated_old_file, (now - retention - 1, now - retention - 1))
    os.utime(recent_session, (now - retention + 1, now - retention + 1))
    os.utime(recent_report, (now - retention + 1, now - retention + 1))

    fast_api.cleanup_expired_artifacts(now=now)

    assert not old_session.exists()
    assert not old_report.exists()
    assert not malformed_old_session.exists()
    assert recent_session.exists()
    assert recent_report.exists()
    assert unrelated_old_file.exists()


@pytest.mark.parametrize("extension", [".csv", ".xls", ".xlsx"])
def test_full_statement_reconciliation_before_date_filter(client, tmp_path, monkeypatch, extension):
    rows = [
        ["Date", "Description", "Debit", "Credit", "Balance"],
        [None, "Opening Balance", None, None, 10.00],
        ["01/02/2024", "Salary", None, 60000.25, 60010.25],
        ["02/02/2024", "Cafe", 1250.15, None, 58760.10],
        [None, "Closing Balance", None, None, 58760.10],
    ]
    if extension == ".csv":
        import csv
        from io import StringIO

        output = StringIO()
        csv.writer(output).writerows(rows)
        data = output.getvalue().encode()
    else:
        workbook = write_workbook(tmp_path / ("ledger" + extension), {"Ledger": rows})
        data = workbook.read_bytes()
    files = {"files": ("ledger" + extension, data)}
    preview = client.post("/preview", files=files, data={"date_from": "2024-02-02"})
    assert preview.status_code == 200
    body = preview.json()
    assert body["transaction_count"] == 1
    assert not body["review_required"]
    assert body["credit_total"] == 0 and body["debit_total"] == 1250.15
    file_info = body["files"][0]
    assert file_info["candidate_count"] == 2
    reconciliation = file_info["reconciliation"] if extension == ".csv" else file_info["sheets"][0]["reconciliation"]
    assert reconciliation["status"] == "reconciled"
    assert reconciliation["opening_balance"] == 10.00
    assert reconciliation["movement"] == 58750.10
    assert reconciliation["closing_balance"] == 58760.10
    assert reconciliation["difference"] == 0
    assert reconciliation["checked_transitions"] == 2
    assert body["sample"][0]["row"] == 4
    assert body["sample"][0]["source_file"] == "ledger" + extension
    monkeypatch.setattr(fast_api, "generate_report", generate_report)
    analyzed = client.post("/analyze", files=files)
    assert analyzed.status_code == 200
    report = client.get(analyzed.json()["report_url"])
    assert "₹60,000.25" in report.text
    assert "₹1,250.15" in report.text
    assert "₹58,750.10" in report.text
    assert 'data-amount="60000.25"' in report.text
    assert 'data-amount="-1250.15"' in report.text
    assert 'data-date="2024-02-02"' in report.text


def test_preview_requires_direction_review_and_analyze_cannot_bypass_it(client, tmp_path):
    data = "Date,Description,Amount,Type\n2024-02-01,Salary,60000,CR\n2024-02-02,Cafe,1250,unknown"
    files = {"files": ("uncertain.csv", data)}
    preview = client.post("/preview", files=files, data={"date_to": "2024-02-01"})
    assert preview.status_code == 200
    body = preview.json()
    assert body["review_required"]
    assert body["credit_total"] is None and body["debit_total"] is None
    assert body["files"][0]["candidate_count"] == 2
    assert body["files"][0]["issues"][0]["row"] == 3
    analyzed = client.post("/analyze", files=files, data={"date_to": "2024-02-01"})
    assert analyzed.status_code == 422
    assert "requires review" in analyzed.json()["error"]
    assert analyzed.json()["issues"][0]["row"] == 3
    assert all(not list((tmp_path / directory).iterdir()) for directory in ("uploads", "sessions", "reports"))


def test_all_uncertain_csv_candidates_are_visible_in_preview(client):
    data = "Date,Description,Amount,Type\n2024-02-02,Cafe,1250,unknown"
    preview = client.post("/preview", files={"files": ("uncertain.csv", data)})
    assert preview.status_code == 200
    body = preview.json()
    assert body["review_required"] and not body["sample"] and not body["date_range"]
    assert body["files"][0]["issues"][0]["requires_review"]


def test_excel_uncertain_sheet_requires_review_until_deselected(client, tmp_path):
    workbook = write_workbook(tmp_path / "uncertain.xlsx", {
        "Valid": [["Date", "Description", "Amount"], ["2024-02-01", "Salary", 60000]],
        "Uncertain": [["Date", "Description", "Amount", "Type"], ["2024-02-02", "Cafe", 1250, "unknown"]],
    })
    files = {"files": (workbook.name, workbook.read_bytes())}
    preview = client.post("/preview", files=files)
    assert preview.status_code == 200 and preview.json()["review_required"]
    assert preview.json()["files"][0]["sheets"][1]["issues"][0]["row"] == 2
    assert client.post("/analyze", files=files).status_code == 422
    data = {"sheet_selection": json.dumps({"0": ["Valid"]})}
    updated = client.post("/preview", files=files, data=data)
    assert updated.status_code == 200 and not updated.json()["review_required"]
    assert updated.json()["credit_total"] == 60000
    assert client.post("/analyze", files=files, data=data).status_code == 200


def test_reconciliation_discrepancy_is_reported_before_filter(client):
    data = "Date,Description,Amount,Balance\n,Opening Balance,,0\n2024-02-01,Salary,60000,60000\n2024-02-02,Cafe,-1250,58000\n,Closing Balance,,58000"
    files = {"files": ("discrepancy.csv", data)}
    preview = client.post("/preview", files=files, data={"date_to": "2024-02-01"})
    assert preview.status_code == 200
    body = preview.json()
    assert body["transaction_count"] == 1
    assert body["files"][0]["reconciliation"]["difference"] == -750
    assert any("before date filters" in warning for warning in body["warnings"])
    assert not body["review_required"]


def test_preview_returns_candidate_warnings_when_no_valid_dates(client):
    content = "Date,Description,Amount\ninvalid,Cafe,-1250"
    preview = client.post("/preview", files={"files": ("invalid.csv", content)})
    assert preview.status_code == 422
    assert preview.json()["warnings"] == ["CSV row 2: missing or invalid date; excluded from totals."]

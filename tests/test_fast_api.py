"""HTTP route coverage with all writable app data redirected to pytest temp dirs."""

import json
import os
import pickle
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from test_excel_importer import write_workbook
from test_pdf_importer import statement_pdf

import app.categorization.rules_store as rules_store
import app.fast_api as fast_api
from app import const
from app.const import CATEGORY_RULES
from app.web.report_builder import generate_report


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
    monkeypatch.setattr(fast_api, "DATA_DIR", data_dir)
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


def test_default_paths_use_project_root():
    root = Path(__file__).resolve().parents[1]
    assert fast_api.UPLOAD_DIR == root / "uploads"
    assert fast_api.REPORT_DIR == root / "reports"
    assert fast_api.SESSION_DIR == root / "sessions"
    assert fast_api.DATA_DIR == rules_store.DATA_DIR == root / "data"
    assert rules_store.RULES_FILE == root / "data" / "rules.json"
    assert const.TEMPLATES_DIR == root / "app" / "templates"


@pytest.mark.parametrize(
    "arguments, expected_port, expected_reload",
    [
        ([], 8000, False),
        (["--port", "8765"], 8765, False),
        (["--reload"], 8000, True),
        (["--reload", "--port", "8765"], 8765, True),
    ],
)
def test_launcher_options(monkeypatch, arguments, expected_port, expected_reload):
    from app import __main__ as launcher

    calls = []
    monkeypatch.setattr("sys.argv", ["app", *arguments])
    monkeypatch.setattr(
        launcher.uvicorn, "run", lambda *args, **kwargs: calls.append((args, kwargs))
    )
    launcher.main()
    assert calls == [
        (
            ("app.fast_api:app",),
            {
                "host": "127.0.0.1",
                "port": expected_port,
                "reload": expected_reload,
                "access_log": False,
            },
        )
    ]


@pytest.mark.parametrize(
    ("route", "style", "script"),
    [
        ("/", ".summary-stats {", "async function previewFiles("),
        ("/settings", ".cat-card {", "async function loadRetention("),
    ],
)
def test_application_pages_embed_page_assets(client, route, style, script):
    response = client.get(route)
    assert response.status_code == 200
    assert style in response.text and script in response.text
    assert "__PAGE_STYLES__" not in response.text
    assert "__PAGE_SCRIPT__" not in response.text


def test_pdf_mixed_upload_unlock_retry_remove_and_confirm(
    client, tmp_path, monkeypatch
):
    workbook = write_workbook(
        tmp_path / "mixed.xlsx",
        {
            "Included": [
                ["Date", "Description", "Amount"],
                ["2024-02-01", "Train", -20.10],
            ],
            "Excluded": [
                ["Date", "Description", "Amount"],
                ["2024-02-02", "Refund", 9.50],
            ],
        },
    )
    content = statement_pdf("synthetic-password")
    uploaded = [
        ("files", ("locked.PDF", content)),
        ("files", ("mixed.xlsx", workbook.read_bytes())),
        ("files", ("right.csv", VALID_CSV)),
        ("files", ("scan.pdf", statement_pdf(scan=True))),
    ]
    data = client.post("/preview", files=uploaded).json()
    route = f"/preview/{data['preview_id']}"
    assert data["files"][0]["password_required"]
    assert not data["files"][1]["password_required"]
    assert not data["can_confirm"] and data["credit_total"] is None
    assert (
        client.post(
            "/analyze",
            json={"preview_id": data["preview_id"], "revision": data["revision"]},
        ).status_code
        == 422
    )
    wrong = client.post(
        route,
        json={
            "action": "unlock",
            "file": 0,
            "revision": data["revision"],
            "password": "wrong",
        },
    )
    assert (
        wrong.status_code == 400 and "Incorrect PDF password" in wrong.json()["error"]
    )
    assert client.get(route).json()["revision"] == data["revision"]

    def update(action, **fields):
        nonlocal data
        response = client.post(
            route, json={"action": action, "revision": data["revision"], **fields}
        )
        assert response.status_code == 200
        data = response.json()

    update("unlock", file=0, password="synthetic-password")
    assert not data["files"][0]["password_required"]
    assert fast_api.previews[data["preview_id"]].files[0].locked_content is None
    assert "synthetic-password" not in json.dumps(data)
    update("select", file=1, table=1, selected=False)
    update("remove", file=3)
    assert data["can_confirm"]
    assert data["counts"]["final"] == 6
    assert data["credit_total"] == 51000.25
    assert data["debit_total"] == 645.35
    monkeypatch.setattr(fast_api, "generate_report", generate_report)
    result = client.post(
        "/analyze",
        json={"preview_id": data["preview_id"], "revision": data["revision"]},
    )
    assert result.status_code == 200
    report = client.get(result.json()["report_url"])
    assert "₹51,000.25" in report.text and "₹645.35" in report.text
    assert "synthetic-password" not in report.text
    session = next((tmp_path / "sessions").glob("*.pkl"))
    assert b"synthetic-password" not in session.read_bytes()
    assert content not in session.read_bytes()
    assert not list((tmp_path / "uploads").iterdir())
    assert client.get(route).status_code == 410


def test_pdf_format_parity_and_locked_replacement(client, tmp_path):
    rows = [
        ["Date", "Description", "Debit", "Credit", "Balance"],
        ["01/01/2024", "Salary", "", 1000.25, 1100.25],
        ["05/01/2024", "UPI Coffee Shop", 25.15, "", 1075.10],
        ["06/01/2024", "NEFT Rent", 100.10, "", 975.00],
    ]
    csv = "\n".join(",".join(map(str, row)) for row in rows).encode()
    files = [("ledger.csv", csv), ("ledger.pdf", statement_pdf())]
    for suffix in (".xls", ".xlsx"):
        workbook = write_workbook(tmp_path / ("ledger" + suffix), {"Ledger": rows})
        files.append((workbook.name, workbook.read_bytes()))
    expected = None
    for filename, content in files:
        data = client.post("/preview", files={"files": (filename, content)}).json()
        assert data["can_confirm"]
        actual = (
            data["counts"]["candidates"],
            data["date_range"],
            data["credit_total"],
            data["debit_total"],
            [
                (row["date"], row["description"], row["amount"], row["type"])
                for row in data["sample"]
            ],
        )
        if expected is None:
            expected = actual
        assert actual == expected
        client.delete(f"/preview/{data['preview_id']}")
    data = client.post("/preview", files={"files": ("damaged.pdf", b"%PDF-bad")}).json()
    route = f"/preview/{data['preview_id']}"
    response = client.post(
        f"{route}/files/0",
        data={"revision": data["revision"]},
        files={"file": ("locked.pdf", statement_pdf("new-password"))},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["files"][0]["password_required"]
    data = client.post(
        route,
        json={
            "action": "unlock",
            "file": 0,
            "revision": data["revision"],
            "password": "new-password",
        },
    ).json()
    assert data["can_confirm"]
    assert (
        data["counts"]["candidates"],
        data["date_range"],
        data["credit_total"],
        data["debit_total"],
        [
            (row["date"], row["description"], row["amount"], row["type"])
            for row in data["sample"]
        ],
    ) == expected
    client.delete(route)


def test_analyze_rejects_non_csv_upload(client, tmp_path):
    response = client.post(
        "/analyze", files={"files": ("statement.txt", b"not a csv", "text/plain")}
    )

    assert response.status_code == 400
    assert "Only CSV, XLSX, XLS and PDF files" in response.json()["error"]
    assert list((tmp_path / "uploads").iterdir()) == []


@pytest.mark.parametrize("extension", [".XLSX", ".XLS"])
def test_excel_mixed_preview_sheet_selection_and_real_report(
    client, tmp_path, monkeypatch, extension
):
    workbook = write_workbook(
        tmp_path / ("ledger" + extension),
        {
            "Expenses": [
                ["Date", "Description", "Amount"],
                ["2024-02-01", "Cafe", -1250.15],
            ],
            "Income": [
                ["Date", "Description", "Amount"],
                ["2024-02-02", "Salary", 60000.25],
            ],
            "Notes": [["Notes only"]],
        },
    )
    uploaded = [
        ("files", (workbook.name, workbook.read_bytes())),
        ("files", ("statement.csv", VALID_CSV)),
    ]
    preview = client.post("/preview", files=uploaded)
    assert preview.status_code == 200
    assert preview.json()["transaction_count"] == 4
    assert preview.json()["credit_total"] == 110000.25
    assert preview.json()["debit_total"] == 1750.15
    assert [s["selected"] for s in preview.json()["files"][0]["sheets"]] == [
        True,
        True,
        False,
    ]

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
    assert (
        "₹50,000.00" in report.text
        and "₹1,750.15" in report.text
        and "₹48,249.85" in report.text
    )
    assert 'data-amount="-1250.15"' in report.text
    with (tmp_path / "sessions" / (url.split("/")[-1] + ".pkl")).open("rb") as source:
        df = pickle.load(source)["df"]
    assert df.loc[df["source_sheet"] == "Expenses", "source_row"].tolist() == [2]
    assert list((tmp_path / "uploads").iterdir()) == []


@pytest.mark.parametrize("route", ["/preview", "/analyze"])
@pytest.mark.parametrize(
    "filename,content",
    [
        ("broken.xlsx", b"PK\x03\x04bad"),
        ("wrong.xls", b"not Excel"),
        ("wrong.csv", b"PK\x03\x04bad"),
    ],
)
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


def test_preview_returns_detected_columns_summary_warnings_and_sample_without_saving(
    client, tmp_path
):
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


def test_analyze_accepts_file_just_under_configured_size_limit(client, monkeypatch):
    content = VALID_CSV.encode()
    monkeypatch.setattr(const, "MAX_FILE_SIZE_BYTES", len(content) + 1)

    response = client.post(
        "/analyze", files={"files": ("statement.csv", content, "text/csv")}
    )

    assert response.status_code == 200


def test_analyze_rejects_file_over_configured_size_limit(client, monkeypatch):
    content = VALID_CSV.encode() + b"\n\n"
    monkeypatch.setattr(const, "MAX_FILE_SIZE_BYTES", len(VALID_CSV.encode()) + 1)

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
            ("files", ("two.csv", VALID_CSV.replace("2024", "2025"), "text/csv")),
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


def test_analyze_accepts_request_just_under_total_size_limit(client, monkeypatch):
    boundary = "upload-boundary"
    content = (
        (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="files"; filename="statement.csv"\r\n'
            "Content-Type: text/csv\r\n\r\n"
        ).encode()
        + VALID_CSV.encode()
        + f"\r\n--{boundary}--\r\n".encode()
    )
    monkeypatch.setattr(const, "MAX_REQUEST_SIZE_BYTES", len(content) + 1)

    response = client.post(
        "/analyze",
        content=content,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )

    assert response.status_code == 200


def test_analyze_rejects_request_over_total_size_limit(client, monkeypatch):
    boundary = "upload-boundary"
    content = (
        (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="files"; filename="statement.csv"\r\n'
            "Content-Type: text/csv\r\n\r\n"
        ).encode()
        + VALID_CSV.encode()
        + f"\r\n--{boundary}--\r\n".encode()
    )
    monkeypatch.setattr(const, "MAX_REQUEST_SIZE_BYTES", len(content) + 1)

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
    assert "up to 3 CSV, Excel or PDF files" in response.text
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
    report_path.write_text(
        '<tr data-date="01 Jan 202">old report</tr>', encoding="utf-8"
    )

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
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("has_warnings", [True, False])
def test_release_legacy_history_and_rules(client, tmp_path, monkeypatch, has_warnings):
    monkeypatch.setattr(fast_api, "generate_report", generate_report)
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-02"]),
            "description": ["Salary", "Example Cafe"],
            "amount": [1000.25, -25.15],
            "type": ["credit", "debit"],
            "category": ["Income", "Other"],
        }
    )
    session_id = "abcdef1234"
    session_path = tmp_path / "sessions" / f"{session_id}.pkl"
    report_path = tmp_path / "reports" / f"report_{session_id}.html"
    session = {"df": frame}
    if has_warnings:
        session["warnings"] = ["Historical synthetic warning"]
    session_path.write_bytes(pickle.dumps(session))
    report_path.write_text("<h1>Old report</h1>", encoding="utf-8")
    original_session = session_path.read_bytes()
    original_modified = report_path.stat().st_mtime_ns
    rules = [
        {"category": "Dining", "patterns": ["Example Cafe"], "txn_type": "debit"},
        {"category": "Other", "patterns": ["Example"]},
    ]
    rule_path = tmp_path / "data" / "rules.json"
    rule_path.write_text(json.dumps(rules), encoding="utf-8")
    original_rules = rule_path.read_bytes()

    assert "Filename unavailable" in client.get("/").text
    url = f"/report/{session_id}"
    report = client.get(url)
    assert report.status_code == 200
    assert "₹1,000.25" in report.text and "₹25.15" in report.text
    assert "Unassigned" in report.text
    assert ("Historical synthetic warning" in report.text) == has_warnings
    assert report_path.stat().st_mtime_ns == original_modified
    assert session_path.read_bytes() == original_session
    assert rule_path.read_bytes() == original_rules
    assert client.get(f"{url}/download").status_code == 200
    assert client.get(f"/review/{session_id}").status_code == 200
    assert (
        client.post(
            f"/review/{session_id}", json={"overrides": {"1": "Dining"}}
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/treatment/{session_id}", json={"overrides": {"1": "transfer"}}
        ).status_code
        == 200
    )
    saved = fast_api._load_session(session_id)
    assert saved["df"].at[1, "category"] == "Dining"
    assert saved["df"].at[1, "treatment"] == "transfer"
    assert rule_path.read_bytes() == original_rules
    latest = client.post(
        "/analyze",
        files={
            "files": (
                "new.csv",
                "Date,Description,Amount\n2024-01-03,Example Cafe,-10.25",
            )
        },
    )
    assert latest.status_code == 200
    new_id = latest.json()["report_url"].rsplit("/", 1)[1]
    assert fast_api._load_session(new_id)["df"].at[0, "category"] == "Dining"
    assert client.delete(f"/api/sessions/{session_id}").status_code == 200
    assert not session_path.exists() and not report_path.exists()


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

    response = client.post(f"/review/{session_id}", json={"overrides": {"9": "Dining"}})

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

    custom_rules = [{"category": "Dining", "patterns": ["Cafe"], "txn_type": "debit"}]
    saved = client.post("/api/rules", json=custom_rules)
    assert saved.status_code == 200
    assert saved.json() == {"ok": True, "count": 1}
    assert client.get("/api/rules").json() == custom_rules

    reset = client.post("/api/rules/reset")
    assert reset.status_code == 200
    assert reset.json() == {"ok": True}
    assert client.get("/api/rules").json() == initial.json()


@pytest.mark.parametrize(
    "body", [{"bad": "shape"}, {"category": "Dining"}, "not a list"]
)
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


def test_cleanup_expired_artifacts_removes_only_old_app_artifacts(
    client, tmp_path, monkeypatch
):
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
    for path in (
        old_session,
        recent_session,
        old_report,
        recent_report,
        malformed_old_session,
        unrelated_old_file,
    ):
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
def test_full_statement_reconciliation_before_date_filter(
    client, tmp_path, monkeypatch, extension
):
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
    reconciliation = (
        file_info["reconciliation"]
        if extension == ".csv"
        else file_info["sheets"][0]["reconciliation"]
    )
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


def test_preview_requires_direction_review_and_analyze_cannot_bypass_it(
    client, tmp_path
):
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
    assert all(
        not list((tmp_path / directory).iterdir())
        for directory in ("uploads", "sessions", "reports")
    )


def test_all_uncertain_csv_candidates_are_visible_in_preview(client):
    data = "Date,Description,Amount,Type\n2024-02-02,Cafe,1250,unknown"
    preview = client.post("/preview", files={"files": ("uncertain.csv", data)})
    assert preview.status_code == 200
    body = preview.json()
    assert body["review_required"] and not body["sample"] and not body["date_range"]
    assert body["files"][0]["issues"][0]["requires_review"]


def test_excel_uncertain_sheet_requires_review_until_deselected(client, tmp_path):
    workbook = write_workbook(
        tmp_path / "uncertain.xlsx",
        {
            "Valid": [
                ["Date", "Description", "Amount"],
                ["2024-02-01", "Salary", 60000],
            ],
            "Uncertain": [
                ["Date", "Description", "Amount", "Type"],
                ["2024-02-02", "Cafe", 1250, "unknown"],
            ],
        },
    )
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
    assert preview.status_code == 200
    assert preview.json()["review_required"]
    assert preview.json()["warnings"] == [
        "CSV row 2: missing or invalid date; excluded from totals."
    ]


def update_import(client, preview, **action):
    response = client.post(
        f"/preview/{preview['preview_id']}",
        json={"revision": preview["revision"], **action},
    )
    assert response.status_code == 200, response.text
    return response.json()


def confirm_import(client, preview):
    return client.post(
        "/analyze",
        data={"preview_id": preview["preview_id"], "revision": preview["revision"]},
    )


@pytest.mark.parametrize(
    "filename, rows, credit, debit, skipped",
    [
        ("axis_reversed_columns.csv", 4, 65000, 3250, []),
        ("sbi_metadata_split.csv", 3, 51200, 450, [7, 8]),
        ("debit_credit_aliases.csv", 3, 100000, 5650, []),
    ],
)
def test_release_csv_layouts_through_review_and_report(
    client, monkeypatch, filename, rows, credit, debit, skipped
):
    monkeypatch.setattr(fast_api, "generate_report", generate_report)
    fixture = Path(__file__).parent / "fixtures" / filename
    preview = client.post(
        "/preview", files={"files": (filename, fixture.read_bytes())}
    ).json()
    assert not any(
        table["mapping_required"]
        for file in preview["files"]
        for table in file["tables"]
    )
    assert preview["counts"]["candidates"] == rows + len(skipped)
    for row in skipped:
        assert not preview["can_confirm"]
        preview = update_import(
            client, preview, action="skip", file=0, table=0, row=row
        )
    assert preview["can_confirm"] and preview["counts"]["final"] == rows
    assert preview["credit_total"] == credit and preview["debit_total"] == debit
    result = confirm_import(client, preview)
    assert result.status_code == 200
    report = client.get(result.json()["report_url"])
    assert report.status_code == 200
    assert report.text.count('data-amount="') == rows
    for amount in (credit, debit, credit - debit):
        assert f"₹{amount:,.2f}" in report.text


def test_import_review_250_candidates_and_rendered_skips(client, tmp_path, monkeypatch):
    rows = ["Date,Description,Amount"]
    rows.extend(f"2024-02-01,Purchase {index},-1.25" for index in range(247))
    rows += [
        "invalid,Fix date,-3.50",
        "2024-02-02,Fix amount,bad",
        "invalid,Skip this,bad",
    ]
    response = client.post("/preview", files={"files": ("250.csv", "\n".join(rows))})
    assert response.status_code == 200
    preview = response.json()
    assert preview["counts"] == dict(
        candidates=250,
        imported=247,
        corrected=0,
        skipped=0,
        unresolved=3,
        duplicates=0,
        filtered=0,
        final=247,
    )
    assert confirm_import(client, preview).status_code == 422
    assert list((tmp_path / "uploads").iterdir()) == []
    original = preview
    preview = update_import(
        client,
        preview,
        action="correct",
        file=0,
        table=0,
        row=249,
        date="2024-02-02",
        description="Fix date",
        amount="-3.50",
    )
    assert confirm_import(client, original).status_code == 409
    preview = update_import(
        client,
        preview,
        action="correct",
        file=0,
        table=0,
        row=250,
        date="2024-02-02",
        description="Fix amount",
        amount="-4.50",
    )
    preview = update_import(client, preview, action="skip", file=0, table=0, row=251)
    assert preview["counts"] == dict(
        candidates=250,
        imported=247,
        corrected=2,
        skipped=1,
        unresolved=0,
        duplicates=0,
        filtered=0,
        final=249,
    )
    assert preview["debit_total"] == 316.75
    monkeypatch.setattr(fast_api, "generate_report", generate_report)
    # The original upload is unnecessary at confirmation and must never be parsed again.
    monkeypatch.setattr(
        fast_api,
        "parse_statement_content",
        lambda *args: pytest.fail("reparsed upload"),
    )
    monkeypatch.setattr(
        fast_api, "read_file", lambda *args: pytest.fail("reread upload")
    )
    result = confirm_import(client, preview)
    assert result.status_code == 200
    assert result.json()["counts"]["final"] == 249
    report = client.get(result.json()["report_url"])
    assert (
        "249 included" in report.text
        and "Explicitly skipped transactions" in report.text
    )
    assert "250.csv row 251" in report.text and "Skip this" in report.text
    assert "₹316.75" in report.text
    assert client.get(f"/preview/{preview['preview_id']}").status_code == 410
    assert confirm_import(client, preview).status_code == 410


@pytest.mark.parametrize("extension", [".csv", ".xlsx", ".xls"])
def test_manual_mapping_and_correction_across_date_boundary(
    client, tmp_path, extension
):
    rows = [
        ["When", "What", "Money", "Code"],
        ["2024-01-31", "Cafe", "250", "DR"],
        ["2024-02-02", "Cafe", "125", "unknown"],
    ]
    if extension == ".csv":
        content = "\n".join(",".join(row) for row in rows)
    else:
        content = write_workbook(
            tmp_path / ("unknown" + extension), {"Ledger": rows}
        ).read_bytes()
    response = client.post(
        "/preview",
        files={"files": ("unknown" + extension, content)},
        data={"date_from": "2024-02-01"},
    )
    preview = response.json()
    assert preview["review_required"]
    assert preview["files"][0]["tables"][0]["mapping_required"]
    preview = update_import(
        client,
        preview,
        action="mapping",
        file=0,
        table=0,
        header_row=1,
        mapping={"date": 0, "description": 1, "amount": 2, "direction": 3},
    )
    assert preview["counts"]["unresolved"] == 1 and preview["counts"]["filtered"] == 1
    assert preview["review_required"]
    preview = update_import(
        client,
        preview,
        action="correct",
        file=0,
        table=0,
        row=3,
        date="2024-01-31",
        description="Cafe",
        amount="-125",
    )
    assert preview["counts"]["corrected"] == 1 and preview["counts"]["filtered"] == 2
    assert not preview["can_confirm"]
    preview = update_import(
        client, preview, action="dates", date_from="2024-01-31", date_to="2024-01-31"
    )
    assert preview["debit_total"] == 375 and preview["counts"]["final"] == 2
    assert confirm_import(client, preview).status_code == 200


def test_import_confirmed_overlap_preserves_repeat_and_transfer(client):
    header = "Bank,Example Bank\nAccount Number,1234567890\nDate,Description,Amount,Transaction ID\n"
    original = header + "2024-02-01,Cafe,-250,TX-A\n2024-02-01,Cafe,-250,TX-B"
    overlapping = header + "2024-02-01,Cafe,-250,TX-A"
    preview = client.post(
        "/preview",
        files=[("files", ("same.csv", original)), ("files", ("same.csv", overlapping))],
    ).json()
    assert preview["counts"]["duplicates"] == 1
    assert preview["debit_total"] == 500 and preview["transaction_count"] == 2
    assert preview["duplicate_rows"][0]["reference"] == "tx-a"
    assert confirm_import(client, preview).status_code == 200
    transfer = header + "2024-02-02,Transfer,-250,TX-C"
    receiving = (
        header.replace("1234567890", "9876543210") + "2024-02-02,Transfer,250,TX-C"
    )
    preview = client.post(
        "/preview",
        files=[("files", ("one.csv", transfer)), ("files", ("two.csv", receiving))],
    ).json()
    assert preview["credit_total"] == preview["debit_total"] == 250
    assert preview["counts"]["duplicates"] == 0


def test_uncertain_overlap_user_decision_same_names_and_sizes(client):
    first = "Date,Description,Amount\n2024-02-01,Cafe,-250\n2024-02-01,Cafe,-250"
    second = "Date,Description,Amount\n2024-02-01,Cafe,-250\n2024-02-02,Taxi,-250"
    assert len(first) == len(second)
    preview = client.post(
        "/preview",
        files=[("files", ("same.csv", first)), ("files", ("same.csv", second))],
    ).json()
    assert len(preview["files"]) == 2
    assert preview["counts"]["duplicates"] == 0
    group = preview["overlaps"][0]
    assert len(group["rows"]) == 3 and preview["review_required"]
    assert confirm_import(client, preview).status_code == 422
    duplicate = next(row["id"] for row in group["rows"] if row["file_index"] == 1)
    preview = update_import(
        client, preview, action="overlap", group=group["id"], remove=[duplicate]
    )
    assert preview["debit_total"] == 750 and preview["counts"]["duplicates"] == 1
    assert preview["transaction_count"] == 3
    assert confirm_import(client, preview).status_code == 200


def test_import_recover_single_failed_file_and_cancel(client, tmp_path):
    preview = client.post(
        "/preview",
        files=[("files", ("valid.csv", VALID_CSV)), ("files", ("broken.xlsx", b"bad"))],
    ).json()
    assert (
        preview["files"][1]["error"] and preview["files"][0]["transaction_count"] == 2
    )
    assert not preview["can_confirm"]
    replacement = client.post(
        f"/preview/{preview['preview_id']}/files/1",
        data={"revision": preview["revision"]},
        files={"file": ("new.csv", VALID_CSV.replace("2024", "2025"))},
    )
    assert replacement.status_code == 200
    preview = replacement.json()
    assert preview["transaction_count"] == 4 and preview["can_confirm"]
    preview = update_import(client, preview, action="remove", file=1)
    assert preview["transaction_count"] == 2
    assert client.delete(f"/preview/{preview['preview_id']}").status_code == 200
    assert client.get(f"/preview/{preview['preview_id']}").status_code == 410
    assert all(
        not list((tmp_path / folder).iterdir())
        for folder in ("uploads", "sessions", "reports")
    )


def test_import_preview_idle_expiry_and_capacity(client, monkeypatch):
    from app.statements import import_review

    monkeypatch.setattr(import_review, "MAX_PREVIEWS", 1)
    first = client.post("/preview", files={"files": ("a.csv", VALID_CSV)}).json()
    response = client.post("/preview", files={"files": ("b.csv", VALID_CSV)})
    assert response.status_code == 400
    import_review.previews[first["preview_id"]].touched -= (
        import_review.PREVIEW_IDLE_SECONDS + 1
    )
    assert confirm_import(client, first).status_code == 410
    assert (
        client.post("/preview", files={"files": ("b.csv", VALID_CSV)}).status_code
        == 200
    )


def test_preview_bad_mapping_and_edit_keep_revision(client):
    preview = client.post("/preview", files={"files": ("data.csv", VALID_CSV)}).json()
    url = f"/preview/{preview['preview_id']}"
    response = client.post(
        url,
        json={
            "revision": preview["revision"],
            "action": "mapping",
            "file": 0,
            "table": 0,
            "header_row": 1,
            "mapping": {"date": 0, "description": 0, "amount": 1},
        },
    )
    assert response.status_code == 400
    response = client.post(
        url,
        json={
            "revision": preview["revision"],
            "action": "correct",
            "file": 0,
            "table": 0,
            "row": 2,
            "date": "not a date",
            "description": "Salary",
            "amount": "bad",
        },
    )
    assert response.status_code == 400
    assert client.get(url).json()["revision"] == preview["revision"]
    assert confirm_import(client, preview).status_code == 200


def test_recognized_but_competing_columns_require_mapping(client):
    content = "Date,Details,Description,Amount\n2024-02-01,First,Second,-250"
    files = {"files": ("competing.csv", content)}
    preview = client.post("/preview", files=files).json()
    assert preview["review_required"]
    assert preview["files"][0]["tables"][0]["mapping_required"]
    assert client.post("/analyze", files=files).status_code == 422
    preview = update_import(
        client,
        preview,
        action="mapping",
        file=0,
        table=0,
        header_row=1,
        mapping={"date": 0, "description": 2, "amount": 3},
    )
    assert preview["sample"][0]["description"] == "Second"
    assert preview["debit_total"] == 250
    assert confirm_import(client, preview).status_code == 200


def test_review_sheet_selection_uses_cached_workbook(client, tmp_path, monkeypatch):
    book = write_workbook(
        tmp_path / "sheets.xlsx",
        {
            "Valid": [["Date", "Description", "Amount"], ["2024-02-01", "Cafe", -250]],
            "Flagged": [
                ["Date", "Description", "Amount", "Type"],
                ["2024-02-02", "Cafe", 250, "unknown"],
            ],
        },
    )
    preview = client.post(
        "/preview", files={"files": (book.name, book.read_bytes())}
    ).json()
    monkeypatch.setattr(
        fast_api, "read_file", lambda *args: pytest.fail("reparsed workbook")
    )
    original = preview
    preview = update_import(
        client, preview, action="select", file=0, table=1, selected=False
    )
    assert preview["can_confirm"] and preview["debit_total"] == 250
    stale = client.post(
        f"/preview/{preview['preview_id']}",
        json={
            "revision": original["revision"],
            "action": "select",
            "file": 0,
            "table": 1,
            "selected": True,
        },
    )
    assert stale.status_code == 409
    assert confirm_import(client, preview).status_code == 200


def test_failed_confirmation_keeps_preview_and_cleans_artifacts(
    client, tmp_path, monkeypatch
):
    preview = client.post("/preview", files={"files": ("valid.csv", VALID_CSV)}).json()
    good_writer = fast_api.generate_report

    def fail_writer(*args, **kwargs):
        raise OSError("synthetic report failure")

    monkeypatch.setattr(fast_api, "generate_report", fail_writer)
    failed = confirm_import(client, preview)
    assert failed.status_code == 500
    assert "still available" in failed.json()["error"]
    assert all(
        not list((tmp_path / folder).iterdir()) for folder in ("sessions", "reports")
    )
    assert (
        client.get(f"/preview/{preview['preview_id']}").json()["revision"]
        == preview["revision"]
    )
    monkeypatch.setattr(fast_api, "generate_report", good_writer)
    assert confirm_import(client, preview).status_code == 200


def test_review_startup_and_shutdown_release_unfinished_previews(client):
    from app.statements.import_review import previews

    preview = client.post("/preview", files={"files": ("valid.csv", VALID_CSV)}).json()
    assert preview["preview_id"] in previews
    with TestClient(fast_api.app) as restarted:
        assert restarted.get(f"/preview/{preview['preview_id']}").status_code == 410
        new = restarted.post("/preview", files={"files": ("new.csv", VALID_CSV)}).json()
        assert new["preview_id"] in previews
    assert not previews


def test_running_balance_and_mixed_date_warnings_can_be_corrected(client):
    content = (
        "Date,Description,Amount,Balance\n"
        "15/01/2024,Salary,1000,1000\n"
        "01/02/2024,Cafe,-250,bad\n"
        "02/15/2024,Taxi,-250,500"
    )
    preview = client.post("/preview", files={"files": ("dates.csv", content)}).json()
    flagged = preview["files"][0]["tables"][0]["flagged"]
    assert len(flagged) == 1 and len(flagged[0]["issues"]) == 2
    preview = update_import(
        client,
        preview,
        action="correct",
        file=0,
        table=0,
        row=3,
        date="2024-02-01",
        description="Cafe",
        amount="-250",
        balance="750",
    )
    assert preview["counts"]["corrected"] == 1
    assert preview["files"][0]["reconciliation"]["status"] == "reconciled"
    assert preview["files"][0]["tables"][0]["flagged"][0]["issues"] == []
    response = client.post(
        "/analyze",
        json={"preview_id": preview["preview_id"], "revision": preview["revision"]},
    )
    assert response.status_code == 200


def test_review_source_row_limit_counts_blank_rows(client, monkeypatch):
    from app.statements import import_review

    monkeypatch.setattr(import_review, "MAX_SOURCE_ROWS", 4)
    response = client.post(
        "/preview", files={"files": ("large.csv", VALID_CSV + "\n\n\n")}
    )
    assert response.status_code == 422
    assert "row limit" in response.json()["error"]
    response = client.post(
        "/preview",
        files=[
            ("files", ("first.csv", VALID_CSV)),
            ("files", ("second.csv", VALID_CSV)),
        ],
    )
    assert response.status_code == 400
    assert "combined statements" in response.json()["error"]


@pytest.mark.parametrize("extension", [".csv", ".xlsx", ".xls"])
def test_preview_footer_range_and_report_for_all_formats(
    client, tmp_path, monkeypatch, extension
):
    rows = [
        ["Date", "Description", "Debit", "Credit", "Balance"],
        ["2024-02-01", "Salary", "", 1000, 1000],
        ["2024-02-02", "Cafe", 250, "", 750],
        [],
        ["Statement notes"],
        ["Other bank note"],
        [],
        ["Closing Balance", "", "", "", 750],
        ["Computer generated statement"],
    ]
    if extension == ".csv":
        csv_content = "\n".join(",".join(str(value) for value in row) for row in rows)
        data = csv_content + '\n"Unclosed note\ncontinued note'
        expected_end = 11
    else:
        path = write_workbook(tmp_path / ("footer" + extension), {"Ledger": rows})
        data = path.read_bytes()
        expected_end = 9
    response = client.post("/preview", files={"files": ("footer" + extension, data)})
    assert response.status_code == 200
    preview = response.json()
    table = preview["files"][0]["tables"][0]
    assert table["footer"] == {"start_row": 5, "end_row": expected_end}
    assert preview["counts"]["candidates"] == preview["counts"]["final"] == 2
    assert preview["credit_total"] == 1000 and preview["debit_total"] == 250
    assert table["reconciliation"]["status"] == "reconciled"
    if extension != ".csv":
        assert not table["warnings"]
    monkeypatch.setattr(fast_api, "generate_report", generate_report)
    confirmed = confirm_import(client, preview)
    assert confirmed.status_code == 200
    report = client.get(confirmed.json()["report_url"])
    assert "Non-transaction footers excluded" in report.text
    assert f"5–{expected_end}" in report.text


@pytest.mark.parametrize("extension", [".xlsx", ".xls"])
def test_excel_invalid_only_sheet_is_not_silently_deselected(
    client, tmp_path, extension
):
    path = write_workbook(
        tmp_path / ("invalid-sheet" + extension),
        {
            "Valid": [
                ["Date", "Description", "Amount"],
                ["2024-02-01", "Salary", 1000],
            ],
            "Invalid": [["Date", "Description", "Amount"], ["invalid", "Cafe", -250]],
        },
    )
    files = {"files": (path.name, path.read_bytes())}
    preview = client.post("/preview", files=files).json()
    assert preview["review_required"]
    assert preview["files"][0]["sheets"][1]["selected"]
    assert preview["counts"]["unresolved"] == 1
    assert client.post("/analyze", files=files).status_code == 422
    preview = update_import(
        client,
        preview,
        action="correct",
        file=0,
        table=1,
        row=2,
        date="2024-02-02",
        description="Cafe",
        amount="-250",
    )
    assert preview["counts"]["corrected"] == 1
    assert preview["debit_total"] == 250
    assert confirm_import(client, preview).status_code == 200


PRIVACY_CSV = """Date,Description,Debit,Credit,Balance
01/02/2024,Salary,,60000.25,60000.25
02/02/2024,XYZ unmatched test (shop).,1250.15,,58750.10
"""


def test_private_and_standard_reports_have_equal_totals_and_explicit_downloads(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(fast_api, "generate_report", generate_report)
    standard = client.post(
        "/analyze", files={"files": ("standard.csv", PRIVACY_CSV)}
    ).json()
    private = client.post(
        "/preview",
        files={"files": ("private.csv", PRIVACY_CSV)},
        data={"mode": "private"},
    ).json()
    assert private["mode"] == "private"
    assert private["credit_total"] == 60000.25 and private["debit_total"] == 1250.15
    result = confirm_import(client, private).json()
    assert result["mode"] == "private"
    report_id = result["report_url"].rsplit("/", 1)[-1]
    standard_report = client.get(standard["report_url"])
    private_report = client.get(result["report_url"])
    assert private_report.status_code == 200
    for amount in ("₹60,000.25", "₹1,250.15", "₹58,750.10"):
        assert amount in standard_report.text and amount in private_report.text
    assert private_report.headers["cache-control"] == "no-store"
    assert "End private session" in private_report.text
    assert report_id not in client.get("/").text
    assert "standard.csv" in client.get("/").text
    for url in (standard["report_url"], result["report_url"]):
        download = client.get(url + "/download")
        assert download.status_code == 200
        assert (
            'attachment; filename="kaaslens-report.html"'
            == download.headers["content-disposition"]
        )
        assert download.headers["cache-control"] == "no-store"
        assert "₹58,750.10" in download.text
        assert "Download CSV" in download.text and "Download PDF" in download.text
        assert "End private session" not in download.text
        assert report_id not in download.text
    assert len(list((tmp_path / "sessions").iterdir())) == 1
    assert len(list((tmp_path / "reports").iterdir())) == 1
    assert list((tmp_path / "uploads").iterdir()) == []
    assert list((tmp_path / "data").iterdir()) == []


def test_private_review_edit_exit_and_expiry_leave_rules_and_standard_intact(
    client, tmp_path
):
    rules_store.save_rules(
        [{"category": "Dining", "patterns": ["cafe"], "txn_type": "debit"}]
    )
    rules_path = tmp_path / "data" / "rules.json"
    existing_rules = rules_path.read_bytes()
    standard = client.post(
        "/analyze", files={"files": ("saved.csv", PRIVACY_CSV)}
    ).json()
    saved_id = standard["report_url"].rsplit("/", 1)[-1]
    response = client.post(
        "/analyze",
        files={"files": ("private.csv", PRIVACY_CSV)},
        data={"mode": "private"},
    )
    assert response.status_code == 200
    session_id = response.json()["report_url"].rsplit("/", 1)[-1]
    url = f"/review/{session_id}"
    page = client.get(url)
    assert page.headers["cache-control"] == "no-store"
    assert 'id="remember-rules"' not in page.text
    assert (
        client.post(
            url, json={"overrides": {"1": "Dining"}, "remember": True}
        ).status_code
        == 400
    )
    edited = client.post(url, json={"overrides": {"1": "Dining"}})
    assert edited.status_code == 200 and edited.headers["cache-control"] == "no-store"
    assert (
        fast_api.private_sessions[session_id].data["df"].at[1, "category"] == "Dining"
    )
    assert rules_path.read_bytes() == existing_rules
    assert client.delete(f"/api/sessions/{session_id}").status_code == 200
    for path in (f"/report/{session_id}", f"/report/{session_id}/download", url):
        response = client.get(path)
        assert (
            response.status_code == 404
            and response.headers["cache-control"] == "no-store"
        )
    assert client.post(url, json={"overrides": {"1": "Dining"}}).status_code == 404
    next_private = client.post(
        "/analyze",
        files={"files": ("temporary.csv", PRIVACY_CSV)},
        data={"mode": "private"},
    ).json()
    next_id = next_private["report_url"].rsplit("/", 1)[-1]
    fast_api.private_sessions[next_id].touched -= const.PRIVATE_IDLE_SECONDS + 1
    assert client.get(next_private["report_url"]).status_code == 404
    assert client.get(f"/report/{saved_id}").status_code == 200
    assert rules_path.read_bytes() == existing_rules
    assert not fast_api.private_sessions


def test_standard_remember_rules_matches_merchant_and_direction(client, tmp_path):
    rules_store.save_rules(
        [{"category": "Dining", "patterns": ["cafe"], "txn_type": "debit"}]
    )
    result = client.post(
        "/analyze",
        files={
            "files": (
                "saved.csv",
                PRIVACY_CSV.replace(
                    "XYZ unmatched test (shop).", "UPI/Swiggy/1234567890"
                ),
            )
        },
    ).json()
    session_id = result["report_url"].rsplit("/", 1)[-1]
    page = client.get(f"/review/{session_id}")
    assert 'id="remember-rules"' in page.text
    assert (
        client.post(
            f"/review/{session_id}",
            json={"overrides": {"1": "Dining"}, "remember": True},
        ).status_code
        == 200
    )
    from app.categorization.categorizer import categorize_transaction

    description = "UPI/Swiggy/9999999999"
    assert categorize_transaction(description, -1, "debit") == "Dining"
    assert categorize_transaction("UPI/Another/1234567890", -1, "debit") == "Other"
    assert "1234567890" not in rules_store.RULES_FILE.read_text()
    assert categorize_transaction(description, 1, "credit") == "Other Income"
    assert categorize_transaction("Cafe", -1, "debit") == "Dining"
    assert client.delete(f"/api/sessions/{session_id}").status_code == 200
    assert client.get(result["report_url"]).status_code == 404
    assert rules_store.RULES_FILE.exists()


def test_retention_settings_apply_to_live_reports_and_startup(client, tmp_path):
    assert client.get("/api/settings").json() == {
        "retention_days": const.ARTIFACT_RETENTION_DAYS
    }
    assert (
        client.post("/api/settings", json={"retention_days": True}).status_code == 400
    )
    assert client.post("/api/settings", json={"retention_days": 0}).status_code == 400
    result = client.post("/analyze", files={"files": ("old.csv", VALID_CSV)}).json()
    identifier = result["report_url"].rsplit("/", 1)[-1]
    session = tmp_path / "sessions" / f"{identifier}.pkl"
    report = tmp_path / "reports" / f"report_{identifier}.html"
    old = fast_api.time.time() - 2 * 86400
    os.utime(session, (old, old))
    os.utime(report, (old, old))
    assert client.get(result["report_url"]).status_code == 200
    assert client.post("/api/settings", json={"retention_days": 1}).status_code == 200
    assert not session.exists() and not report.exists()
    recent = client.post("/analyze", files={"files": ("recent.csv", VALID_CSV)}).json()
    private = client.post(
        "/analyze",
        files={"files": ("private.csv", VALID_CSV)},
        data={"mode": "private"},
    ).json()
    preview = client.post(
        "/preview", files={"files": ("draft.csv", VALID_CSV)}, data={"mode": "private"}
    ).json()
    upload = tmp_path / "uploads" / "1234567890_0.csv"
    upload.write_text("interrupted upload")
    unrelated = tmp_path / "uploads" / "my-statement.csv"
    unrelated.write_text("user file")
    with TestClient(fast_api.app) as restarted:
        assert restarted.get("/api/settings").json() == {"retention_days": 1}
        assert restarted.get(recent["report_url"]).status_code == 200
        assert restarted.get(private["report_url"]).status_code == 404
        assert restarted.get(f"/preview/{preview['preview_id']}").status_code == 410
        assert not upload.exists() and unrelated.exists()
        recent_id = recent["report_url"].rsplit("/", 1)[-1]
        recent_session = tmp_path / "sessions" / f"{recent_id}.pkl"
        os.utime(recent_session, (old, old))
        assert restarted.get(recent["report_url"]).status_code == 404


def test_private_mode_cannot_be_changed_during_confirmation_and_cancel_clears_preview(
    client, tmp_path
):
    assert (
        client.post(
            "/preview",
            files={"files": ("test.csv", VALID_CSV)},
            data={"mode": "invalid"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/analyze",
            files={"files": ("test.csv", VALID_CSV)},
            data={"mode": "invalid"},
        ).status_code
        == 400
    )
    preview = client.post(
        "/preview", files={"files": ("test.csv", VALID_CSV)}, data={"mode": "private"}
    ).json()
    assert (
        client.post(
            "/analyze",
            data={
                "preview_id": preview["preview_id"],
                "revision": preview["revision"],
                "mode": "standard",
            },
        ).status_code
        == 400
    )
    assert client.delete(f"/preview/{preview['preview_id']}").status_code == 200
    assert client.get(f"/preview/{preview['preview_id']}").status_code == 410
    assert list((tmp_path / "uploads").iterdir()) == []
    assert not fast_api.private_sessions


@pytest.mark.parametrize("route", ["/preview", "/analyze"])
@pytest.mark.parametrize("valid", [True, False])
def test_large_upload_never_rolls_to_disk_even_when_rejected(
    client, tmp_path, monkeypatch, route, valid
):
    import tempfile

    def fail_rollover(self):
        pytest.fail("Multipart upload rolled to a disk file")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", fail_rollover)
    content = VALID_CSV + ((" " * 100_000 + "\n") * 11 if valid else "\n" * 1_100_000)
    response = client.post(
        route, files={"files": ("large.csv", content)}, data={"mode": "private"}
    )
    assert response.status_code == (200 if valid else 422)
    if valid and route == "/preview":
        assert (
            client.delete(f"/preview/{response.json()['preview_id']}").status_code
            == 200
        )
    if valid and route == "/analyze":
        identifier = response.json()["report_url"].rsplit("/", 1)[-1]
        assert client.delete(f"/api/sessions/{identifier}").status_code == 200
    assert list((tmp_path / "uploads").iterdir()) == []
    assert list((tmp_path / "sessions").iterdir()) == []
    assert list((tmp_path / "reports").iterdir()) == []


def test_private_capacity_and_idle_access(client, monkeypatch):
    monkeypatch.setattr(const, "MAX_PRIVATE_SESSIONS", 1)
    first = client.post(
        "/analyze", files={"files": ("one.csv", VALID_CSV)}, data={"mode": "private"}
    ).json()
    identifier = first["report_url"].rsplit("/", 1)[-1]
    session = fast_api.private_sessions[identifier]
    session.touched -= const.PRIVATE_IDLE_SECONDS / 2
    before = session.touched
    assert client.get(first["report_url"]).status_code == 200
    assert session.touched > before
    preview = client.post(
        "/preview", files={"files": ("two.csv", VALID_CSV)}, data={"mode": "private"}
    ).json()
    assert confirm_import(client, preview).status_code == 409
    assert client.delete(f"/api/sessions/{identifier}").status_code == 200
    assert confirm_import(client, preview).status_code == 200


def test_incomplete_multipart_closes_memory_upload(client, tmp_path, monkeypatch):
    import starlette.formparsers as formparsers

    original = formparsers.SpooledTemporaryFile
    opened = []

    def track_file(*args, **kwargs):
        file = original(*args, **kwargs)
        opened.append(file)
        return file

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", track_file)
    body = (
        b'--test\r\nContent-Disposition: form-data; name="files"; filename="test.csv"\r\n\r\n'
        + b"a" * 1_100_000
    )
    response = client.post(
        "/preview",
        content=body,
        headers={"Content-Type": "multipart/form-data; boundary=test"},
    )
    assert response.status_code == 400
    assert opened and all(file.closed and not file._rolled for file in opened)
    assert list((tmp_path / "uploads").iterdir()) == []


def test_failed_private_confirmation_does_not_persist_and_can_retry(
    client, tmp_path, monkeypatch
):
    preview = client.post(
        "/preview",
        files={"files": ("private.csv", VALID_CSV)},
        data={"mode": "private"},
    ).json()
    renderer = fast_api.render_report

    def fail_render(*args, **kwargs):
        raise RuntimeError("synthetic private detail")

    monkeypatch.setattr(fast_api, "render_report", fail_render)
    response = confirm_import(client, preview)
    assert (
        response.status_code == 500 and "synthetic private detail" not in response.text
    )
    assert not fast_api.private_sessions
    assert list((tmp_path / "reports").iterdir()) == []
    assert list((tmp_path / "sessions").iterdir()) == []
    monkeypatch.setattr(fast_api, "render_report", renderer)
    assert confirm_import(client, preview).status_code == 200


def test_phase5_account_registration_independent_of_rules_and_history(client, tmp_path):
    body = {"nickname": "Main", "bank": "HDFC", "masked_number": "123456789"}
    assert client.post("/api/accounts", json=body).status_code == 400
    body["masked_number"] = "XXXX1234"
    registered = client.post("/api/accounts", json=body).json()["accounts"][0]
    assert registered["masked_number"] == "****1234"
    identifier = registered["id"]
    body["nickname"] = "Primary"
    assert (
        client.put(f"/api/accounts/{identifier}", json=body).json()["accounts"][0][
            "nickname"
        ]
        == "Primary"
    )
    report = client.post("/analyze", files={"files": ("salary.csv", VALID_CSV)}).json()[
        "report_url"
    ]
    assert client.post("/api/rules/reset").status_code == 200
    assert client.delete(f"/api/sessions/{report.rsplit('/', 1)[1]}").status_code == 200
    assert client.get("/api/accounts").json()["accounts"][0]["id"] == identifier
    assert client.delete(f"/api/accounts/{identifier}").json()["accounts"] == []
    assert client.get("/api/accounts").json()["accounts"] == []
    assert (tmp_path / "data" / "accounts.json").exists()


PHASE5_OUT = """Date,Description,Debit,Credit,Reference No
01/01/2024,Salary,,60000,SAL00001
02/01/2024,Zomato purchase,20000,,BUY00001
03/01/2024,Transfer out,10000,,TRN000001
"""
PHASE5_IN = """Date,Description,Debit,Credit,Reference No
04/01/2024,Transfer in,,10000,TRN000001
"""


def phase5_preview(client, incoming=PHASE5_IN, **form):
    accounts = []
    for bank in ("HDFC", "SBI"):
        accounts = client.post(
            "/api/accounts",
            json={"nickname": bank, "bank": bank, "masked_number": "****1234"},
        ).json()["accounts"]
    preview = client.post(
        "/preview",
        files=[("files", ("out.csv", PHASE5_OUT)), ("files", ("in.csv", incoming))],
        data=form,
    ).json()
    url = f"/preview/{preview['preview_id']}"
    # Matching references without assigned ownership do not mark transfers.
    assert preview["transfers"] == []
    for index, account in enumerate(accounts):
        preview = client.post(
            url,
            json={
                "revision": preview["revision"],
                "action": "account",
                "file": index,
                "table": 0,
                "account_id": account["id"],
            },
        ).json()
    return preview, url


def test_phase5_registered_reference_transfer_and_date_selection(client):
    from app.analysis.analyzer import analyze

    preview, url = phase5_preview(client, date_to="2024-01-03")
    assert preview["can_confirm"]
    assert preview["transaction_count"] == 3
    group = preview["transfers"][0]
    assert group["certain"] and len(group["decision"]) == 2
    session = (
        client.post(
            "/analyze",
            data={"preview_id": preview["preview_id"], "revision": preview["revision"]},
        )
        .json()["report_url"]
        .rsplit("/", 1)[1]
    )
    result = analyze(fast_api._load_session(session)["df"])
    assert (
        result.cash_in,
        result.cash_out,
        result.net_cash_flow,
        result.net_savings,
    ) == (60000, 30000, 30000, 40000)
    assert (
        len(result.accounts) == 1
        and result.transactions["treatment"].tolist().count("transfer") == 1
    )
    assert client.get(url).status_code == 410


def test_phase5_uncertain_transfer_and_reversible_private_treatment(client, tmp_path):
    from app.analysis.analyzer import analyze

    incoming = PHASE5_IN.replace("04/01/2024", "03/01/2024").replace(
        "TRN000001", "OTHER0001"
    )
    preview, url = phase5_preview(client, incoming, mode="private")
    group = preview["transfers"][0]
    assert not preview["can_confirm"] and group["decision"] is None
    assert (
        client.post(
            "/analyze",
            data={"preview_id": preview["preview_id"], "revision": preview["revision"]},
        ).status_code
        == 422
    )
    preview = client.post(
        url,
        json={
            "revision": preview["revision"],
            "action": "transfer",
            "group": group["id"],
            "marked": [],
        },
    ).json()
    assert preview["can_confirm"]
    session = (
        client.post(
            "/analyze",
            data={"preview_id": preview["preview_id"], "revision": preview["revision"]},
        )
        .json()["report_url"]
        .rsplit("/", 1)[1]
    )
    data = fast_api._load_session(session)
    assert (data["df"]["treatment"] == "transfer").sum() == 0
    debit = data["df"].index[data["df"]["description"] == "Transfer out"][0]
    url = f"/treatment/{session}"
    assert (
        client.post(url, json={"overrides": {str(debit): "refund"}}).status_code == 400
    )
    assert (
        client.post(url, json={"overrides": {str(debit): "transfer"}}).status_code
        == 200
    )
    result = analyze(fast_api._load_session(session)["df"])
    assert (result.cash_in, result.cash_out, result.total_expenses) == (
        70000,
        30000,
        20000,
    )
    assert (
        client.post(url, json={"overrides": {str(debit): "purchase"}}).status_code
        == 200
    )
    assert analyze(fast_api._load_session(session)["df"]).total_expenses == 30000
    assert not list((tmp_path / "sessions").iterdir())
    assert not list((tmp_path / "reports").iterdir())
    assert not (tmp_path / "data" / "rules.json").exists()


def test_phase5_refund_category_correction(client):
    from app.analysis.analyzer import analyze

    content = "Date,Description,Amount\n01/02/2024,Unknown refund,500\n"
    report = client.post("/analyze", files={"files": ("refund.csv", content)}).json()[
        "report_url"
    ]
    session = report.rsplit("/", 1)[1]
    result = analyze(fast_api._load_session(session)["df"])
    assert result.total_income == 0 and result.total_expenses == -500
    assert result.by_category[0].category == "Unallocated refunds"
    url = f"/treatment/{session}"
    assert (
        client.post(
            url,
            json={
                "overrides": {"0": {"treatment": "refund", "refund_category": "Dining"}}
            },
        ).status_code
        == 200
    )
    assert (
        analyze(fast_api._load_session(session)["df"]).by_category[0].category
        == "Dining"
    )
    assert client.post(url, json={"overrides": {"0": "income"}}).status_code == 200
    assert analyze(fast_api._load_session(session)["df"]).total_income == 500


def test_dashboard_edit_preserves_row_identity_and_does_not_reclassify_peers(
    client, monkeypatch
):
    monkeypatch.setattr(fast_api, "generate_report", generate_report)
    csv = """Date,Description,Amount
03/02/2024,UPI/Swiggy/1234567890,-500
01/02/2024,UPI/Swiggy/9876543210,-20000
04/02/2024,Swiggy refund,500
"""
    result = client.post("/analyze", files={"files": ("purchases.csv", csv)}).json()
    url = result["report_url"]
    session_id = url.split("/")[-1]
    review = f"/review/{session_id}"
    html = client.get(url).text
    assert "₹20,000.00" in html and "₹20,500.00" in html and "₹500.00" in html
    frame = fast_api._load_session(session_id)["df"]
    idx = frame.index[frame.amount == -500][0]
    assert f'data-idx="{idx}" data-cat="Dining"' in html
    info = client.get(f"{review}/categories/{idx}").json()
    assert info["merchant"] == "Swiggy" and info["matches"][0].endswith("Dining")
    saved = client.post(
        review, json={"overrides": {str(idx): "Shopping"}, "remember": True}
    ).json()
    assert saved["rules"] == [
        {
            "category": "Shopping",
            "txn_type": "debit",
            "patterns": ["Swiggy"],
            "source": "merchant",
        }
    ]
    future = client.post("/analyze", files={"files": ("future.csv", csv)}).json()
    imported = fast_api._load_session(future["report_url"].split("/")[-1])["df"]
    assert imported.loc[imported.amount < 0, "category"].tolist() == [
        "Shopping",
        "Shopping",
    ]
    assert imported.loc[imported.amount > 0, "refund_category"].item() == "Dining"
    current = fast_api._load_session(session_id)["df"]
    assert current.loc[current.amount == -500, "category"].item() == "Shopping"
    assert current.loc[current.amount == -20000, "category"].item() == "Dining"
    refund = current.index[current.amount == 500][0]
    assert client.post(review, json={"overrides": {str(refund): "Shopping"}}).is_success
    assert (
        fast_api._load_session(session_id)["df"].at[refund, "refund_category"]
        == "Shopping"
    )
    assert client.request(
        "DELETE", "/api/rules/merchant", json=saved["rules"][0]
    ).is_success
    assert (
        client.request(
            "DELETE", "/api/rules/merchant", json=saved["rules"][0]
        ).status_code
        == 409
    )
    assert (
        client.get(f"{review}/categories/{idx}").json()["matches"][0].endswith("Dining")
    )


@pytest.mark.parametrize(
    "description", ["UPI", "UPI/Someone@bank/1234567890", "XYZ unmatched test (shop)."]
)
def test_generic_review_does_not_save_narrations(client, description):
    csv = f"Date,Description,Amount\n01/02/2024,{description},-100\n"
    result = client.post("/analyze", files={"files": ("one.csv", csv)}).json()
    session_id = result["report_url"].split("/")[-1]
    response = client.post(
        f"/review/{session_id}", json={"overrides": {"0": "Dining"}, "remember": True}
    )
    assert "more specific" in response.json()["notice"]
    assert not rules_store.RULES_FILE.exists()
    assert fast_api._load_session(session_id)["df"].at[0, "category"] == "Dining"


@pytest.mark.parametrize("scope", ["credit", "debit", "both"])
@pytest.mark.parametrize(
    ("pattern", "case_sensitive"),
    [
        ("Shop.", False),
        ("case:Shop.", True),
        (r"re:Shop\.", False),
        (r"re:case:Shop\.", True),
    ],
)
def test_settings_check_uses_categorizer_order_and_syntax(
    client, pattern, case_sensitive, scope
):
    from app.categorization.categorizer import categorize_transaction

    rules = [
        {"category": name, "patterns": [pattern], "txn_type": scope}
        for name in ("First", "Second")
    ]
    assert client.post("/api/rules", json=rules).is_success
    for direction in ("credit", "debit"):
        for description in ("Shop.", "shop.", "ShopX"):
            check = client.post(
                "/api/rules/check",
                json={
                    "rules": rules,
                    "description": description,
                    "direction": direction,
                },
            ).json()
            expected = (
                scope in (direction, "both")
                and description.endswith(".")
                and (not case_sensitive or description == "Shop.")
            )
            assert check["conflicts"]
            assert check["matches"] == (["1. First", "2. Second"] if expected else [])
            assert (
                categorize_transaction(description, 1, direction) == "First"
            ) == expected
    assert client.get("/api/rules").json() == rules


def test_full_history_and_corrected_summary(client, tmp_path):
    statement = "Date,Description,Amount\n2024-01-01,Pay,150.25\n2024-01-02,Shop,-25.10"
    result = client.post("/analyze", files={"files": ("saved.csv", statement)}).json()
    sid = result["report_url"].split("/")[-1]
    session = fast_api._load_session(sid)
    assert session["summary"]["savings"] == 125.15
    for i in range(11):
        key = f"{i:010x}"
        fast_api._save_session(key, {**session, "source_files": [f"test<{i}>.csv"]})
        (tmp_path / "reports" / f"report_{key}.html").write_text("report")
    home = client.get("/").text
    assert home.count('class="session-entry"') == 3
    assert 'id="more-reports"' not in home
    assert 'href="/report">View all reports' in home
    assert 'class="session-delete"' not in home
    library = client.get("/report")
    assert library.headers["cache-control"] == "no-store"
    assert library.text.count('class="session-entry"') == 10
    assert 'id="more-reports"' in library.text
    assert 'href="/report" aria-current="page"' in library.text
    assert 'id="history-search"' in library.text
    assert library.text.count('<strong class="total"><span>₹') == 30
    assert 'aria-expanded="false" aria-controls="recent-sessions"' in home
    assert home.count('<strong class="total"><span>₹') == 9
    assert client.post(
        f"/treatment/{sid}", json={"overrides": {"1": "transfer"}}
    ).is_success
    history = client.get("/api/history")
    assert history.headers["cache-control"] == "no-store"
    assert history.text.count('class="session-entry"') == 12
    assert "test&lt;0&gt;.csv" in history.text
    assert history.text.count('<strong class="total"><span>₹') == 36
    assert 'Net savings<strong class="total"><span>₹150.25' in history.text
    assert 'Net savings<strong class="total"><span>₹125.15' in history.text


@pytest.mark.parametrize("mode", ["standard", "private"])
def test_resume_pending_review_and_expiration(client, tmp_path, mode):
    data = client.post(
        "/preview",
        data={"mode": mode},
        files={
            "files": (
                "draft.csv",
                "Date,Description,Amount\n2026-01-01,Pay,120\nbad,Store,-10",
            )
        },
    ).json()
    route = f"/preview/{data['preview_id']}"
    fields = {"row:0:0:3": ["2026-01-03", "Edited", "-15"]}
    request = {"revision": data["revision"], "drafts": fields}
    saved = client.post(route + "/drafts", json=request)
    assert saved.is_success
    assert client.post(route + "/drafts", json=request).status_code == 409
    for url in ("/settings", "/accounts", "/report", "/"):
        response = client.get(url)
        assert response.is_success
        assert "draft.csv" not in response.text
        assert "Edited" not in response.text
    resumed = client.get(route).json()
    assert resumed["mode"] == mode and resumed["drafts"] == fields
    assert resumed["transaction_count"] == 1
    assert resumed["revision"] == saved.json()["revision"]
    assert resumed["idle_seconds"] == 900
    corrected = client.post(
        route,
        json={
            "revision": resumed["revision"],
            "action": "correct",
            "file": 0,
            "table": 0,
            "row": 3,
            "date": "2026-01-03",
            "description": "Edited",
            "amount": "-15",
        },
    )
    assert corrected.is_success
    restored = client.get(route).json()
    assert restored["drafts"] == {}
    assert restored["transaction_count"] == 2
    assert restored["debit_total"] == 15
    assert restored["sample"][1]["description"] == "Edited"
    assert not any((tmp_path / "sessions").iterdir())
    assert not any((tmp_path / "reports").iterdir())
    fast_api.previews[data["preview_id"]].touched -= 901
    assert client.get(route).status_code == 410
    assert client.post(route + "/drafts", json=request).status_code == 410


def test_resume_accounts_and_discard(client):
    data = client.post("/preview", files={"files": ("review.csv", VALID_CSV)}).json()
    route = f"/preview/{data['preview_id']}"
    account = client.post(
        "/api/accounts",
        json={
            "nickname": "Test",
            "bank": "Example",
            "masked_number": "****2345",
        },
    ).json()["accounts"][0]
    updated = client.get(route).json()
    assert updated["accounts"] == [account]
    assert updated["revision"] > data["revision"]
    assert client.get(route).json()["revision"] == updated["revision"]
    assigned = client.post(
        route,
        json={
            "action": "account",
            "file": 0,
            "table": 0,
            "account_id": account["id"],
            "revision": updated["revision"],
        },
    ).json()
    assert assigned["files"][0]["tables"][0]["account_id"] == account["id"]
    client.delete(f"/api/accounts/{account['id']}")
    removed = client.get(route).json()
    assert removed["accounts"] == []
    assert removed["files"][0]["tables"][0]["account_id"] == ""
    assert client.delete(route).is_success
    assert client.get(route).status_code == 410


def test_draft_limits_and_confirmation(client):
    data = client.post("/preview", files={"files": ("review.csv", VALID_CSV)}).json()
    route = f"/preview/{data['preview_id']}"
    for invalid in ({"password": ["secret"]}, {"dates": [{}]}, []):
        assert (
            client.post(
                route + "/drafts",
                json={"revision": data["revision"], "drafts": invalid},
            ).status_code
            == 400
        )
    assert (
        client.post(
            route + "/drafts",
            json={"revision": data["revision"], "drafts": {"dates": ["x" * 140000]}},
        ).status_code
        == 413
    )
    assert client.get(route).json()["drafts"] == {}
    draft = client.post(
        route + "/drafts",
        json={"revision": data["revision"], "drafts": {"dates": ["2024-01-01", ""]}},
    ).json()
    assert (
        client.post(
            "/analyze",
            json={"preview_id": data["preview_id"], "revision": data["revision"]},
        ).status_code
        == 409
    )
    pending = client.post(
        "/analyze",
        json={"preview_id": data["preview_id"], "revision": draft["revision"]},
    )
    assert pending.status_code == 422 and "pending edits" in pending.json()["error"]
    applied = client.post(
        route,
        json={
            "revision": draft["revision"],
            "action": "dates",
            "date_from": "2024-01-01",
        },
    ).json()
    assert applied["drafts"] == {}
    result = client.post(
        "/analyze",
        json={"preview_id": data["preview_id"], "revision": applied["revision"]},
    ).json()
    assert client.get(route).status_code == 410
    assert "review.csv" in client.get("/report").text
    assert "drafts" not in fast_api._load_session(result["report_url"].split("/")[-1])


@pytest.mark.parametrize("mode", ["standard", "private"])
@pytest.mark.parametrize("operation", ["remove", "replace"])
def test_hidden_sheet_drafts_survive_visible_saves(client, tmp_path, mode, operation):
    book = write_workbook(
        tmp_path / "pending.xlsx",
        {
            "First": [
                ["Date", "Description", "Amount"],
                ["bad", "Memo", -10],
                ["2026-01-01", "Pay", 20],
            ],
            "Second": [["Date", "Description", "Amount"], ["2026-02-01", "Store", -2]],
        },
    )
    data = client.post(
        "/preview", data={"mode": mode}, files={"files": (book.name, book.read_bytes())}
    ).json()
    path = f"/preview/{data['preview_id']}"
    edits = {
        "row:0:0:2": ["2026-01-02", "Correction", "-10"],
        "mapping:0:0": ["1", "0", "1", "2"],
    }
    sheet = {"action": "select", "file": 0, "table": 0}
    saved = client.post(
        path + "/drafts", json={"revision": data["revision"], "drafts": edits}
    ).json()
    hidden = client.post(
        path, json={**sheet, "selected": False, "revision": saved["revision"]}
    ).json()
    assert hidden["drafts"] == {} and hidden["can_confirm"]
    assert hidden["draft_limits"]["groups"] == 510
    # Each request fits on its own, but the hidden edits count against both limits.
    for overflow in (
        {f"row:0:1:{i}": ["x"] for i in range(511)},
        {"row:0:1:2": ["x" * (hidden["draft_limits"]["bytes"] - 5)]},
    ):
        response = client.post(
            path + "/drafts", json={"revision": hidden["revision"], "drafts": overflow}
        )
        assert (
            response.status_code == 413 and "Apply or undo" in response.json()["error"]
        )
    dates = {"dates": ["2025-01-01", ""]}
    changed = client.post(
        path + "/drafts", json={"revision": hidden["revision"], "drafts": dates}
    ).json()
    assert client.get(path).json()["drafts"] == dates
    restored = client.post(
        path, json={**sheet, "selected": True, "revision": changed["revision"]}
    ).json()
    assert restored["drafts"] == edits | dates
    revision = client.post(
        path, json={**sheet, "selected": False, "revision": restored["revision"]}
    ).json()["revision"]
    if operation == "remove":
        response = client.post(
            path, json={"revision": revision, "action": "remove", "file": 0}
        )
    else:
        response = client.post(
            path + "/files/0",
            data={"revision": revision},
            files={
                "file": ("new.csv", VALID_CSV),
            },
        )
    assert response.is_success and response.json()["drafts"] == dates
    assert fast_api.previews[data["preview_id"]].drafts == dates


def test_draft_limit_keeps_revision_and_allows_single_correction(client):
    csv = "Date,Description,Amount\n2026-01-01,Salary,100\nbad,Shop,-5\nbad,Food,-20"
    data = client.post("/preview", files={"files": ("pending.csv", csv)}).json()
    path = f"/preview/{data['preview_id']}"
    fields = {"row:0:0:4": ["2026-02-01", "Meal", "-20"]}
    saved = client.post(
        path + "/drafts", json={"revision": data["revision"], "drafts": fields}
    ).json()
    for drafts in (
        {"dates": ["x" * 140000]},
        {f"row:0:0:{i}": ["x"] for i in range(513)},
    ):
        response = client.post(
            path + "/drafts", json={"revision": saved["revision"], "drafts": drafts}
        )
        assert response.status_code == 413
        assert client.get(path).json()["drafts"] == fields
    applied = client.post(
        path,
        json={
            "revision": saved["revision"],
            "action": "correct",
            "file": 0,
            "table": 0,
            "row": 3,
            "date": "2026-01-02",
            "description": "Market",
            "amount": "-5",
        },
    ).json()
    assert applied["counts"]["corrected"] == 1
    assert applied["drafts"] == fields


def test_pdf_review_cannot_be_bypassed(client, caplog):
    from test_pdf_importer import spatial_pdf

    content = spatial_pdf(
        [
            ["Date", "Description", "Details", "Amount"],
            ["01/02/2024", "Private marker", "Alternate", "-25.15"],
        ]
    )
    files = {"files": ("ledger.pdf", content)}
    assert client.post("/analyze", files=files).status_code == 422
    data = client.post("/preview", files=files).json()
    assert not data["can_confirm"]
    route = f"/preview/{data['preview_id']}"
    updated = update_import(
        client,
        data,
        action="mapping",
        file=0,
        table=0,
        header_row=1,
        mapping={"date": 0, "description": 2, "amount": 3},
    )
    assert updated["sample"][0]["description"] == "Alternate"
    assert confirm_import(client, data).status_code == 409
    restored = update_import(
        client,
        updated,
        action="mapping",
        file=0,
        table=0,
        header_row=1,
        mapping={"date": 0, "description": 1, "amount": 3},
    )
    assert restored["sample"][0]["description"] == "Private marker"
    assert client.delete(route).is_success and client.get(route).status_code == 410
    assert "Private marker" not in caplog.text and "%PDF-" not in caplog.text


def test_report_periods_survive_restart_and_revalidate_treatment(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(fast_api, "generate_report", generate_report)
    csv = (
        "Date,Description,Amount\n2024-01-30,Salary,123.45\n2024-03-31,Salary,234.56\n"
    )
    url = client.post("/analyze", files={"files": ("pay.csv", csv)}).json()[
        "report_url"
    ]
    sid = url.split("/")[-1]
    path = tmp_path / "sessions" / f"{sid}.pkl"
    modified = path.stat().st_mtime_ns
    choices = {
        "mode": "salary",
        "primary": {"2024-01": "0"},
        "allocations": {"0": False, "1": True},
        "opening": "456.78",
        "corrections": ["2024-02-29"],
    }
    payload = {"revision": 0, "choices": choices}
    assert client.post(url + "/periods", json=payload).json() == {"revision": 1}
    assert client.post(url + "/periods", json=payload).status_code == 409
    assert path.stat().st_mtime_ns == modified
    with TestClient(fast_api.app) as restarted:

        def preferences(suffix=""):
            html = restarted.get(url + suffix).text
            return json.loads(
                html.split('id="period-preferences">', 1)[1].split("</script>", 1)[0]
            )

        assert preferences() == {"revision": 1, "choices": choices}
        assert preferences("/download") == {"choices": choices}
        assert preferences("/download?revision=1") == {"choices": choices}
        assert restarted.get(url + "/download?revision=0").status_code == 409
        assert path.stat().st_mtime_ns == modified
        for idx in ("0", "1"):
            assert restarted.post(
                "/treatment/" + sid, json={"overrides": {idx: "transfer"}}
            ).is_success
        assert preferences() == {
            "revision": 3,
            "stale": True,
            "choices": {
                "mode": "calendar",
                "primary": {},
                "allocations": {},
                "opening": "456.78",
                "corrections": [],
            },
        }
        assert restarted.get(url + "/download?revision=1").status_code == 409
        assert preferences("/download") == {
            "stale": True,
            "choices": preferences()["choices"],
        }
        assert restarted.delete("/api/sessions/" + sid).is_success
        assert restarted.get(url + "/download").status_code == 404
        assert restarted.post(url + "/periods", json=payload).status_code == 404
        assert not path.exists()


def test_report_periods_reject_bad_references_and_preserve_failed_save(
    client, tmp_path, monkeypatch
):
    url = client.post("/analyze", files={"files": ("sample.csv", VALID_CSV)}).json()[
        "report_url"
    ]
    path = next((tmp_path / "sessions").glob("*.pkl"))
    before = path.read_bytes()
    choices = {
        "mode": "budget",
        "primary": {},
        "allocations": {},
        "opening": "",
        "corrections": [],
    }

    def save(**changes):
        return client.post(
            url + "/periods", json={"revision": 0, "choices": {**choices, **changes}}
        ).status_code

    for changes in (
        {"mode": "salary"},
        {"mode": "unknown"},
        {"primary": {"2024-02": "0"}},
        {"primary": {"2024-01": "1"}},
        {"allocations": {"0": 1}},
        {"allocations": {"1": True}},
        {"opening": "-1"},
        {"opening": "1.005"},
        {"opening": "90071992547409.92"},
        {"corrections": ["2024-02-30"]},
        {"corrections": ["2024-02-28"]},
        {"extra": "text"},
    ):
        assert save(**changes) == 400

    def fail_replace(*args):
        raise OSError("Simulated failure")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_replace)
        assert save() == 500
    assert list(path.parent.iterdir()) == [path]
    assert path.read_bytes() == before
    assert save() == 200


def test_return_state_is_bounded_ephemeral_and_report_specific(client):
    first = "/report/" + "a" * 32 + "/return"
    second = "/report/" + "b" * 32 + "/return"
    assert client.post(first, json={}).status_code == 404
    (fast_api.REPORT_DIR / ("report_" + "a" * 32 + ".html")).touch()
    assert client.post(first, json={"search": "x" * 16384}).status_code == 413
    assert client.post(first, json=[]).status_code == 400
    payload = {"search": "Example"}
    key = client.post(first, json=payload).json()["key"]
    assert client.post(second + "/" + key).json()["state"] is None
    assert json.loads(client.post(first + "/" + key).json()["state"]) == payload
    assert client.post(first + "/" + key).json()["state"] is None
    key = client.post(first, json=payload).json()["key"]
    fast_api.report_returns[key] = ("a" * 32, 0, "{}")
    assert client.post(first + "/" + key).json()["state"] is None

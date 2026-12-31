"""Exercise the local app with isolated storage, synthetic statements and a real browser."""

import os
import re
import socket
import time
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from threading import Thread

import pdfplumber
import pytest
import uvicorn
from playwright.sync_api import (
    FilePayload,
    Browser,
    ConsoleMessage,
    Page,
    expect,
    sync_playwright,
)

import app.categorization.rules_store as rules
import app.fast_api as api

STATEMENT = b"""Date,Description,Debit,Credit
01/01/2024,ACH-CR SALARY,,12345.67
02/01/2024,Example kiosk INR 321.09,321.09,
"""


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            channel=os.getenv("KAASLENS_BROWSER_CHANNEL")
        )
        yield browser
        browser.close()


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    # Redirect retention cleanup as well as writes before the app lifespan starts.
    for name in ("UPLOAD_DIR", "REPORT_DIR", "SESSION_DIR", "DATA_DIR"):
        folder = tmp_path / name
        folder.mkdir()
        monkeypatch.setattr(api, name, folder)
    monkeypatch.setattr(rules, "DATA_DIR", api.DATA_DIR)
    monkeypatch.setattr(rules, "RULES_FILE", api.DATA_DIR / "rules.json")

    with socket.create_server(("127.0.0.1", 0)) as listener:
        server = uvicorn.Server(
            uvicorn.Config(api.app, access_log=False, log_level="warning")
        )
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    pytest.fail("Temporary server failed to start")
                time.sleep(0.01)
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


@pytest.fixture
def page(
    browser: Browser, server: str, request: pytest.FixtureRequest
) -> Iterator[Page]:
    with browser.new_context(base_url=server) as context:
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def check_console(msg: ConsoleMessage) -> None:
            if msg.type != "error":
                return
            # Chromium also logs HTTP errors for the deliberately failed preview requests.
            if "/preview" in msg.location["url"] and msg.text.startswith(
                "Failed to load resource"
            ):
                if "503" in msg.text or "410" in msg.text:
                    return
                if request.node.name.startswith(
                    ("test_pdf_review_and_reopen", "test_outlined_heading")
                ) and ("400" in msg.text or "422" in msg.text):
                    return
            if (
                request.node.name == "test_period_opening_and_retry"
                and msg.location["url"].endswith("/periods")
                and "503" in msg.text
            ):
                return
            if (
                request.node.name == "test_private_back_after_expiry"
                and "/report/" in msg.location["url"]
                and "404" in msg.text
            ):
                return
            errors.append(msg.text)

        page.on("console", check_console)
        page.goto("/")
        yield page
        assert not errors


def preview(page: Page, mode: str = "standard") -> None:
    page.locator(f'input[value="{mode}"]').check()
    page.locator("#file-input").set_input_files(
        {"name": "sample.csv", "mimeType": "text/csv", "buffer": STATEMENT}
    )
    page.locator("#analyze-btn").click()
    expect(page.locator("#preview-panel")).to_be_visible()


@pytest.mark.parametrize("mode", ["standard", "private"])
def test_resume_pending_edits_and_view(page: Page, mode: str) -> None:
    page.set_viewport_size({"width": 390, "height": 740})
    preview(page, mode)
    page.locator('[data-section="counts"] summary').click()
    page.locator('[data-section="dates"] summary').click()
    field = page.locator('[data-draft="dates"] input').first
    field.fill("2024-01-02")
    page.evaluate("scrollTo(0, 180)")
    assert page.evaluate("scrollY") == 180
    page.get_by_role("link", name="Accounts").click()
    page.locator(".destinations a").first.click()
    expect(field).to_have_value("2024-01-02")
    expect(page.locator('[data-section="counts"]')).to_have_js_property("open", True)
    expect(page.locator("#confirm-btn")).to_be_disabled()
    assert page.evaluate("scrollY") == 180
    page.reload()
    expect(field).to_have_value("2024-01-02")
    page.get_by_role("button", name="Apply date filter").click()
    expect(page.locator("#confirm-btn")).to_be_enabled()
    expect(page.locator(".preview-table tbody tr")).to_have_count(1)


@pytest.mark.parametrize("restart", [False, True])
def test_repeated_restore_failure(page: Page, restart: bool) -> None:
    preview(page)
    page.get_by_role("link", name="Reports", exact=True).click()
    page.route("**/preview/*", lambda route: route.fulfill(status=503), times=2)
    page.locator(".destinations a").first.click()
    retry = page.get_by_role("button", name="Retry", exact=True)
    fresh = page.get_by_role("button", name="Start a new import")
    expect(retry).to_be_visible()
    expect(fresh).to_be_hidden()
    retry.click()
    expect(fresh).to_be_visible()
    page.once("dialog", lambda dialog: dialog.dismiss())
    fresh.click()
    expect(fresh).to_be_visible()
    if restart:
        page.once("dialog", lambda dialog: dialog.accept())
        with page.expect_response(
            lambda response: response.request.method == "DELETE"
        ) as deletion:
            fresh.click()
        assert deletion.value.ok
        expect(page.locator("#selection-panel")).to_be_visible()
        expect(page.locator("#import-progress")).to_be_hidden()
        page.reload()
        preview(page)
    else:
        retry.click()
        expect(page.locator("#preview-panel")).to_be_visible()


def test_expired_preview_returns_to_file_selection(page: Page) -> None:
    preview(page)
    page.get_by_role("link", name="Accounts").click()
    page.route("**/preview/*", lambda route: route.fulfill(status=410), times=1)
    page.locator(".destinations a").first.click()
    expect(page.locator("#error-box")).to_contain_text("expired")
    expect(page.locator("#resume-panel")).to_be_hidden()
    expect(page.locator("#selection-panel")).to_be_visible()
    expect(page.locator("#import-progress")).to_be_hidden()


def test_failed_autosave_keeps_edits_until_retry(page: Page) -> None:
    preview(page)
    page.route(
        "**/preview/*/drafts", lambda route: route.fulfill(status=503, json={}), times=1
    )
    page.locator('[data-section="dates"] summary').click()
    field = page.locator('[data-draft="dates"] input').first
    field.fill("2024-01-02")
    expect(page.locator("#retry-save")).to_be_visible()
    expect(field).to_have_value("2024-01-02")
    page.locator("#retry-save").click()
    expect(page.locator("#draft-status")).to_contain_text("Saved temporarily")
    page.reload()
    expect(field).to_have_value("2024-01-02")


def test_expiry_warning_does_not_poll(page: Page) -> None:
    page.set_viewport_size({"width": 390, "height": 740})
    page.clock.install()
    preview(page)
    warning = page.locator("#preview-expiry")
    requests: list[str] = []
    page.on(
        "request",
        lambda request: (
            requests.append(request.url) if "/preview/" in request.url else None
        ),
    )
    page.clock.fast_forward("12:50")
    expect(warning).to_be_hidden()
    page.clock.fast_forward("00:11")
    expect(warning).to_be_visible()
    assert requests == []
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    warning.get_by_role("button", name="Keep reviewing").click()
    expect(warning).to_be_hidden()
    assert len(requests) == 1
    page.get_by_role("link", name="Reports", exact=True).click()
    page.clock.fast_forward("13:01")
    expect(warning).to_be_visible()
    assert len(requests) == 1
    warning.get_by_role("link", name="Return to Import").click()
    expect(page.locator("#preview-panel")).to_be_visible()
    expect(warning).to_be_hidden()
    page.clock.fast_forward("13:01")
    expect(warning).to_be_visible()
    page.clock.fast_forward("02:00")
    expect(warning).to_be_hidden()
    expect(page.locator("#import-progress")).to_be_hidden()
    assert len(requests) == 2


def pdf_text(page: Page) -> str:
    with pdfplumber.open(BytesIO(page.pdf(format="A4"))) as pdf:
        return "\n".join(sheet.extract_text() for sheet in pdf.pages)


@pytest.mark.parametrize("mode", ["standard", "private"])
def test_amount_visibility_and_history(page: Page, mode: str) -> None:
    preview(page, mode)
    page.locator("#confirm-btn").click()
    toggle = page.locator("#toggle-totals")
    income = page.locator('[data-kind="income"] .total span').first
    expect(page.locator("#report")).to_be_visible()
    expect(income).to_be_hidden()
    expect(page.locator("#pdf")).to_have_accessible_name("Download PDF · Masked")
    masked = pdf_text(page)
    assert "Financial dashboard" in masked
    assert "12,345.67" not in masked and "321.09" not in masked
    expect(page.locator("#transactions")).to_be_visible()
    toggle.click()
    expect(income).to_have_text("₹12,345.67")
    expect(income).to_be_visible()
    expect(page.locator("#pdf")).to_have_accessible_name("Download PDF · Full")
    page.locator("#txn-search").fill("SALARY")
    expect(page.locator("#txn-table tbody tr")).to_have_count(1)
    full = pdf_text(page)
    assert "12,345.67" in full and "321.09" in full and "Example kiosk" in full
    page.reload()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(income).to_be_hidden()
    if mode == "private":
        page.locator("#end-private").click()
        expect(page.locator("#selection-panel")).to_be_visible()
    page.get_by_role("link", name="Reports", exact=True).click()
    entries = page.locator(".session-entry")
    expect(page.get_by_role("heading", name="Reports", exact=True)).to_be_visible()
    if mode == "private":
        expect(entries).to_have_count(0)
    else:
        expect(entries).to_have_count(1)
        amount = entries.locator(".total span").first
        expect(amount).to_be_hidden()
        toggle.click()
        expect(amount).to_be_visible()
        page.reload()
        expect(amount).to_be_hidden()


def test_category_and_treatment_changes(page: Page) -> None:
    preview(page)
    page.locator("#confirm-btn").click()
    page.get_by_role("link", name="Review uncategorized", exact=False).click()
    page.locator("#review-search").fill("kiosk")
    page.locator(".cat-select").select_option("Dining")
    page.locator("#save-btn").click()
    expect(page.locator("#txn-table tbody")).to_contain_text("Dining")
    page.get_by_role("link", name="Review transfers and refunds").click()
    debit = page.get_by_label("Treatment for Example kiosk")
    credit = page.get_by_label("Treatment for ACH-CR")
    debit.select_option("transfer")
    credit.select_option("refund")
    expect(page.locator("#status")).to_have_text("2 pending changes")
    debit.select_option("purchase")
    expect(page.locator("#status")).to_have_text("1 pending change")
    page.locator("#search").fill("kiosk")
    expect(credit).to_be_hidden()
    page.locator("#save").click()
    page.wait_for_url("**/report/*")
    expect(page.locator("#txn-table tbody")).to_contain_text("Refund")


@pytest.mark.parametrize("mode", ["standard", "private"])
def test_pdf_review_and_reopen(page: Page, mode: str, tmp_path: Path) -> None:
    from test_pdf_importer import statement_pdf

    page.locator(f'input[value="{mode}"]').check()
    locked = statement_pdf("fixture-key", invalid=True)
    page.locator("#file-input").set_input_files(
        {"name": "bank.pdf", "mimeType": "application/pdf", "buffer": locked}
    )
    page.locator("#dropzone").evaluate("""zone => {
        const dataTransfer = new DataTransfer();
        for (const name of ["broken.pdf","remove.pdf"])
            dataTransfer.items.add(new File(["broken"],name,{type:"application/pdf"}));
        zone.dispatchEvent(new DragEvent("drop",{dataTransfer}));
    }""")
    page.locator("#analyze-btn").click()
    password = page.locator('input[type="password"]')
    expect(password).to_have_count(1)
    password.fill("wrong")
    page.get_by_text("Unlock PDF", exact=True).click()
    expect(page.get_by_text("Incorrect PDF password", exact=False)).to_be_visible()
    expect(page.locator("#confirm-btn")).to_be_disabled()
    password.fill("fixture-key")
    page.get_by_text("Unlock PDF", exact=True).click()
    expect(password).to_have_count(0)
    page.locator(".remove-file").last.click()
    expect(page.locator(".remove-file")).to_have_count(2)
    row = page.locator('[data-draft^="row:"]').first
    expect(row).to_contain_text("PDF page 2, line 4")
    row.get_by_text("Skip row").click()
    row.get_by_text("Restore original").click()
    row.locator('input[type="date"]').fill("2024-01-06")
    row.get_by_text("Save correction").click()
    expect(row).to_contain_text("Corrected")
    picker = page.locator('#preview-panel input[type="file"]')
    picker.set_input_files(
        {"name": "bad.pdf", "mimeType": "application/pdf", "buffer": b"bad"}
    )
    with page.expect_response(lambda res: "/files/" in res.url and res.status == 422):
        page.get_by_text("Replace file").click()
    expect(row).to_contain_text("Corrected")
    picker.set_input_files(
        {
            "name": "copy.csv",
            "mimeType": "text/csv",
            "buffer": b"Date,Description,Debit,Credit\n05/01/2024,UPI Coffee Shop,25.15,\n",
        }
    )
    page.get_by_text("Replace file").click()
    page.locator('[data-draft^="overlap:"] input').last.check()
    page.get_by_text("Save overlap decision").click()
    expect(page.locator("#confirm-btn")).to_be_enabled()
    page.reload()
    expect(page.locator("#confirm-btn")).to_be_enabled()
    expect(password).to_have_count(0)
    storage = page.evaluate("JSON.stringify([localStorage,sessionStorage])")
    assert all(
        token not in storage
        for token in ("fixture-key", "%PDF-", "JVBER", "UPI Coffee")
    )
    dates = page.locator('[data-section="dates"]')
    if not dates.evaluate("el => el.open"):
        dates.locator("summary").click()
    dates.locator("input").first.fill("2024-01-05")
    dates.get_by_text("Apply date filter").click()
    expect(page.locator(".preview-table tbody tr")).to_have_count(2)
    page.locator("#confirm-btn").click()
    page.locator("#toggle-totals").click()
    expect(page.locator("#txn-table tbody tr")).to_have_count(2)
    page.locator("#daily").scroll_into_view_if_needed()
    page.wait_for_function("document.querySelector('#daily').data?.length")
    assert sum(
        page.evaluate("document.querySelector('#daily').data[0].y")
    ) == pytest.approx(125.25)
    page.locator("#daily").evaluate(
        "el => el.emit('plotly_click',{points:[{pointNumber:0,data:el.data[0]}]})"
    )
    expect(page.locator("#txn-table tbody tr")).to_have_count(1)
    page.locator("#txn-table tbody button").first.click()
    page.locator("#correction select").first.select_option("Dining")
    page.locator("#correction button[type=submit]").click()
    expect(page.locator("#txn-table tbody")).to_contain_text("Dining")
    expect(page.locator('[data-kind="expenses"] .total').first).to_contain_text(
        "125.25"
    )
    if mode == "private":
        page.locator("#end-private").click()
        expect(page.locator("#selection-panel")).to_be_visible()
    page.get_by_role("link", name="Reports", exact=True).click()
    expect(page.locator(".session-entry")).to_have_count(int(mode == "standard"))
    if mode == "standard":
        page.locator(".session-item").click()
        expect(page.locator("#txn-table tbody")).to_contain_text("Dining")
    for path in tmp_path.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            assert (
                b"fixture-key" not in content
                and locked not in content
                and b"%PDF-" not in content
            )


def printed_report(page: Page, button: bool, target: Path) -> str:
    charts = page.locator("#dashboard-content:not([hidden]) .plotly-graph-div").count()
    if button:
        if page.locator("#comparison-panel").is_visible():
            assert charts == 0
        elif page.locator("#share").count():
            assert charts == 4
        # Let Chromium print while the real button's decoded images are mounted.
        page.evaluate("""() => {
            window.print = () => new Promise(resolve => window.finishPrint = resolve);
        }""")
        page.locator("#pdf").click()
        page.wait_for_function("!!window.finishPrint")
        expect(page.locator("#toggle-totals")).to_be_disabled()
        expect(page.locator("#period-controls")).to_have_js_property("inert", True)
        expect(page.locator(".print-chart")).to_have_count(charts)
    try:
        page.pdf(path=target, format="A4", print_background=True)
    finally:
        if button:
            page.evaluate("() => { window.finishPrint(); delete window.finishPrint; }")
    expect(page.locator(".print-chart")).to_have_count(0)
    expect(page.locator("#toggle-totals")).to_be_enabled()
    expect(page.locator("#period-controls")).to_have_js_property("inert", False)
    with pdfplumber.open(target) as pdf:
        texts = []
        for sheet in pdf.pages:
            text = sheet.extract_text()
            assert "Charts unavailable" not in text
            assert len(text.strip()) > 22
            for word in sheet.extract_words():
                assert 27 < word["x0"] < word["x1"] < sheet.width - 27, word
                assert 26 < word["top"] < word["bottom"] < sheet.height - 5, word
            if "MARK" in text or "RRRRR" in text:
                assert "Description" in text and "Amount" in text
            texts.append(text)
        if button:
            assert sum(len(sheet.images) for sheet in pdf.pages) >= charts
        return "\n".join(texts)


@pytest.mark.parametrize("mode", ["standard", "private"])
@pytest.mark.parametrize("ext", ["pdf", "xlsx", "csv"])
def test_print_matrix(page: Page, tmp_path: Path, mode: str, ext: str) -> None:
    from test_excel_importer import write_workbook
    from test_pdf_importer import statement_pdf

    content = STATEMENT
    amount = "321.09"
    if ext == "pdf":
        content = statement_pdf()
        amount = "100.10"
    if ext == "xlsx":
        rows = [line.split(",") for line in STATEMENT.decode().splitlines()]
        content = write_workbook(
            tmp_path / "sample.xlsx", {"Ledger": rows}
        ).read_bytes()
    page.locator(f'input[value="{mode}"]').check()
    page.locator("#file-input").set_input_files(
        {
            "name": f"sample.{ext}",
            "mimeType": "application/octet-stream",
            "buffer": content,
        }
    )
    page.locator("#analyze-btn").click()
    page.locator("#confirm-btn").click()
    expect(page.locator("#report")).to_be_visible()
    for full in (False, True):
        if full:
            page.locator("#toggle-totals").click()
            page.locator("#txn-search").fill("Salary")
        for button in (False, True):
            text = printed_report(page, button, tmp_path / f"{full}-{button}.pdf")
            assert ("Full report" if full else "Masked report") in text
            assert ("Treatment" in text) == full
            assert (amount in text) == full
            assert ("₹" in text) == full
    expect(page.locator("#txn-table tbody tr")).to_have_count(1)
    if mode == "standard":
        (saved,) = api.REPORT_DIR.glob("*.html")
        saved.write_text("old copy", encoding="utf8")
        page.reload()
        expect(page.locator(".print-label")).to_have_count(1)


def test_long_offline_print_and_retry(page: Page, tmp_path: Path) -> None:
    import csv

    rules.save_rules(
        [
            {
                "category": "Meals and refreshments during long international journeys",
                "patterns": ["Repeat Cafe"],
                "txn_type": "debit",
            }
        ]
    )
    lines = ["Date,Description,Amount"]
    for i in range(112):
        label = "subset" if i < 55 else "other"
        detail = "R" * 3200 + " ENDREF" if i == 72 else "Example"
        lines.append(f"2024-{1 + i % 12:02}-01,MARK{i:03} {label} {detail},10.25")
    lines += ["2024-01-01,Repeat Cafe,-25.15"] * 2
    page.locator("#file-input").set_input_files(
        {
            "name": "many.csv",
            "mimeType": "text/csv",
            "buffer": "\n".join(lines).encode(),
        }
    )
    page.locator("#analyze-btn").click()
    page.locator("#confirm-btn").click()
    with page.expect_download() as download:
        page.get_by_text("Download HTML").click()
    offline = tmp_path / "offline.html"
    download.value.save_as(offline)
    page.context.set_offline(True)
    page.goto(offline.resolve().as_uri())
    expect(page.locator("#report")).to_be_visible()
    hidden = printed_report(page, False, tmp_path / "masked.pdf")
    assert "MARK" not in hidden and "₹" not in hidden
    page.locator("#toggle-totals").click()
    page.locator("#txn-search").fill("subset")
    page.locator(".pager .next").first.click()
    expect(page.locator("#txn-table tbody tr")).to_have_count(5)
    with page.expect_download() as filtered:
        page.locator("#csv").click()
    with filtered.value.path().open(encoding="utf-8-sig") as stream:
        entries = list(csv.DictReader(stream))
    assert len(entries) == 55 and all(row["amount"] == "10.25" for row in entries)
    page.evaluate("""() => {
        const original = HTMLImageElement.prototype.decode;
        HTMLImageElement.prototype.decode = function() {
            HTMLImageElement.prototype.decode = original;
            return Promise.reject(new Error("test"));
        };
    }""")
    errors = []

    def dismiss_failure(dialog):
        errors.append(dialog.message)
        dialog.dismiss()

    page.once("dialog", dismiss_failure)
    page.locator("#pdf").click()
    expect(page.locator("#pdf")).to_be_enabled()
    assert errors and "retry" in errors[0]
    expect(page.locator(".print-chart")).to_have_count(0)
    for button in (True, False):
        text = printed_report(page, button, tmp_path / f"long-{button}.pdf")
        for i in range(112):
            assert text.count(f"MARK{i:03}") == 1
        assert "ENDREF" in text
        assert text.count("+₹10.25") == 112 and text.count("−₹25.15") == 2
        assert "1,097.70" in text
        expect(page.locator("#txn-table tbody tr")).to_have_count(5)
        expect(page.locator("#txn-search")).to_have_value("subset")
    page.locator("#toggle-totals").click()
    masked = printed_report(page, True, tmp_path / "remasked.pdf")
    assert "MARK" not in masked and "25.15" not in masked and "₹" not in masked


def test_outlined_heading_replacement(page: Page) -> None:
    from test_pdf_importer import outlined_ledger

    page.locator("#file-input").set_input_files(
        {
            "name": "incomplete.pdf",
            "mimeType": "application/pdf",
            "buffer": outlined_ledger(debit="15.25"),
        }
    )
    page.locator("#analyze-btn").click()
    expect(page.locator("#preview-panel")).to_contain_text("Cannot verify PDF")
    expect(page.locator("#confirm-btn")).to_be_disabled()
    page.locator('#preview-panel input[type="file"]').set_input_files(
        {
            "name": "complete.pdf",
            "mimeType": "application/pdf",
            "buffer": outlined_ledger(),
        }
    )
    page.get_by_text("Replace file").click()
    expect(page.locator("#preview-panel")).to_contain_text("PDF page 3, line 2")
    page.locator("#confirm-btn").click()
    page.locator("#toggle-totals").click()
    expect(page.locator("#financial-summary")).to_contain_text("975.10")
    expect(page.locator("#txn-table tbody tr")).to_have_count(2)


def test_empty_expense_print(page: Page, tmp_path: Path) -> None:
    page.locator("#file-input").set_input_files(
        {
            "name": "income.csv",
            "mimeType": "text/csv",
            "buffer": b"Date,Description,Amount\n2024-01-02,Salary,2020.10\n",
        }
    )
    page.locator("#analyze-btn").click()
    page.locator("#confirm-btn").click()
    expect(page.locator("#report")).to_be_visible()
    text = printed_report(page, False, tmp_path / "income.pdf")
    assert "No purchases or refunds to summarize" in text and "2020.10" not in text


def period_report(
    page: Page, transactions: bytes, *, december_only: bool = False
) -> None:
    page.locator("#file-input").set_input_files(
        {
            "name": "paydays.csv",
            "mimeType": "text/csv",
            "buffer": b"Date,Description,Amount\n" + transactions,
        }
    )
    if december_only:
        page.locator(".date-options summary").click()
        page.locator("#date-from").fill("2024-12-01")
        page.locator("#date-to").fill("2024-12-31")
    page.locator("#analyze-btn").click()
    page.locator("#confirm-btn").click()
    # The report shell arrives before the embedded scripts populate the ledger.
    page.locator("#txn-table tbody tr").first.wait_for()


def test_salary_and_reconciliation(page: Page) -> None:
    period_report(page, b"2024-12-01,Rent,-45000.00\n2024-12-31,NEFT Salary,85000.00\n")
    expect(
        page.get_by_role("button", name="Edit category for NEFT Salary")
    ).to_have_text("Salary")
    page.locator("#toggle-totals").click()
    cash = page.locator('#financial-summary [data-kind="all"]')
    expect(cash).to_contain_text("40,000.00")
    result = page.evaluate("""() => {
        // Fixed memberships keep this check independent of payday selection.
        const assign = row => row.salary ? "2025-01" : row.month;
        const opening = {key:"2024-12", paise:8000000};
        const periods = summarizePeriods(rows, assign, opening);
        const [actual] = summarizePeriods(rows);
        const extra = [
          ["100.01","Salary","credit","refund"],
          ["200.02","Salary","credit","transfer"],
          ["300.03","Income","credit","income"],
          ["-0.01","Salary","debit","purchase"],
          ["0.00","Salary","credit","income"]
        ].map(([amount,cat,type,treatment],i)=>reportingEntry(
            {idx:String(i+2),date:"2024-12-31",amount,cat,type,treatment},i+2
        ));
        const mixed = rows.concat(extra);
        return {salary:mixed.filter(r=>r.salary).map(r=>r.id), actual,
            budget:periods.find(p=>p.key==="2024-12"),
            january:periods.find(p=>p.key==="2025-01"),
            zero:financialTotals(rows.filter(r=>!r.salary)), all:financialTotals(mixed),
            mixed:summarizePeriods(mixed, assign, opening),
            payday:summarizePeriods(mixed, row=>row.date < "2024-12-31" ? "leading" : "payday")};
    }""")
    expect(cash).to_contain_text("40,000.00")
    assert result["salary"] == ["1"]
    assert result["actual"]["savings"] == 4_000_000
    assert result["actual"]["rate"] == "47.1%"
    assert result["budget"]["savings"] == 3_500_000
    assert result["budget"]["income"] == 8_000_000
    assert result["january"]["income"] == 8_500_000
    assert result["january"]["entries"][0]["date"] == "2024-12-31"
    assert result["budget"]["adjustment"] == 8_000_000
    assert result["january"]["adjustment"] == 0
    assert result["zero"]["rate"] is None
    assert result["all"]["income"] == 8_530_003
    assert result["all"]["expenses"] == 4_490_000
    payday = {period["key"]: period for period in result["payday"]}
    assert payday["leading"]["savings"] == -4_500_000
    assert payday["payday"]["savings"] == 8_540_003
    assert payday["payday"]["adjustment"] == 0
    mixed = result["mixed"]
    assert sum(period["income"] for period in mixed) == 16_530_003
    assert sorted(row["id"] for period in mixed for row in period["entries"]) == list(
        "0123456"
    )


def test_settings_default_conflicts(page: Page) -> None:
    page.goto("/settings")
    status = page.locator("#matches")
    expect(status).to_have_text("No obvious conflicts")
    page.get_by_text("Test a payment").click()
    page.locator("#example").fill("NEFT/example")
    for direction, category in (("credit", "Income"), ("debit", "UPI & Transfers")):
        page.locator("#example-direction").select_option(direction)
        page.get_by_role("button", name="Check rules").click()
        expect(status).to_have_text(
            re.compile(r"^First match wins\. \d+\. " + category + "$")
        )

    page.locator("#example").fill("")
    page.get_by_role("button", name="Rule 1", exact=True).click()
    page.locator(".pattern-input").first.fill("NEFT")
    page.get_by_role("button", name="Check rules").click()
    expect(status).to_contain_text("Rule conflicts (1)")
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Reset to defaults").click()
    expect(status).to_have_text("No obvious conflicts")


def test_settings_confirm_pattern_removal(page: Page) -> None:
    saved = [{"category": "Dining", "patterns": ["Cafe", "Deli"], "txn_type": "debit"}]
    assert page.request.post("/api/rules", data=saved).ok
    page.goto("/settings")
    page.get_by_role("button", name="Rule 1", exact=True).click()
    patterns = page.locator(".pattern-input")
    patterns.first.fill("Example Cafe")
    remove = page.get_by_role("button", name="Remove pattern").first

    page.once("dialog", lambda dialog: dialog.dismiss())
    with page.expect_event("dialog") as prompt:
        remove.click()
    assert prompt.value.type == "confirm"
    assert 'Remove pattern "Example Cafe" from "Dining"?' == prompt.value.message
    expect(patterns).to_have_count(2)
    expect(patterns.first).to_have_value("Example Cafe")
    expect(page.locator("#dirty")).to_be_visible()

    page.once("dialog", lambda dialog: dialog.accept())
    remove.click()
    expect(patterns).to_have_count(1)
    expect(patterns.first).to_be_visible()
    expect(patterns.first).to_have_value("Deli")
    assert page.request.get("/api/rules").json() == saved
    page.locator("#save-rules").click()
    expect(page.locator("#dirty")).to_be_hidden()
    page.reload()
    page.get_by_role("button", name="Rule 1", exact=True).click()
    expect(patterns).to_have_count(1)
    expect(patterns.first).to_have_value("Deli")


def test_legacy_salary_review(page: Page) -> None:
    page.goto("/settings")
    expect(page.get_by_label("Category name").first).to_have_value("Salary")
    page.get_by_text("Test a payment").click()
    page.locator("#example").fill("ACH-CR SALARY")
    page.locator("#example-direction").select_option("credit")
    page.get_by_role("button", name="Check rules").click()
    expect(page.locator("#matches")).to_contain_text("1. Salary then 2. Income")
    page.get_by_role("button", name="Lower priority").first.click()
    page.locator("#save-rules").click()
    expect(page.locator("#matches")).to_contain_text("1. Income then 2. Salary")
    page.goto("/")
    preview(page)
    page.locator("#confirm-btn").click()
    button = page.get_by_role("button", name="Edit category for ACH-CR")
    expect(button).to_have_text("Income")
    assert page.request.post("/api/rules/reset").ok
    page.reload()
    expect(button).to_have_text("Income")
    legacy_rules = [
        {"category": "Income", "patterns": ["ACH-CR"], "txn_type": "credit"}
    ]
    assert page.request.post("/api/rules", data=legacy_rules).ok
    button.click()
    page.locator("#category").select_option("Salary")
    if page.locator("#remember").is_visible():
        page.locator("#remember").uncheck()
    page.get_by_role("button", name="Save category").click()
    expect(button).to_have_text("Salary")
    page.reload()
    expect(button).to_have_text("Salary")
    assert page.request.get("/api/rules").json() == legacy_rules
    page.get_by_role("link", name="Review transfers and refunds").click()
    credit = page.get_by_label("Treatment for ACH-CR")
    credit.select_option("transfer")
    page.locator("#save").click()
    expect(page.locator("#txn-table tbody")).to_contain_text("Internal transfer")
    assert page.evaluate("rows.every(r => !r.salary)")


def test_salary_review_with_missing_rule(page: Page) -> None:
    # An older rule set need not contain any salary pattern.
    assert page.request.post("/api/rules", data=[]).ok
    preview(page)
    page.locator("#confirm-btn").click()
    page.get_by_role("link", name="Review uncategorized").click()
    page.get_by_label("Category for ACH-CR").select_option("Salary")
    page.locator("#save-btn").click()
    expect(page.get_by_role("button", name="Edit category for ACH-CR")).to_have_text(
        "Salary"
    )
    assert page.evaluate("rows.filter(r => r.salary).length") == 1
    assert page.request.post("/api/rules/reset").ok
    page.get_by_role("link", name="Review transfers and refunds").click()
    credit = page.get_by_label("Treatment for ACH-CR")
    credit.select_option("refund")
    expect(page.locator('.refund-category option[value="Salary"]')).to_have_count(0)
    response = page.request.post(
        page.url,
        data={"overrides": {"0": {"treatment": "refund", "refund_category": "Salary"}}},
    )
    assert response.status == 400
    page.locator("#save").click()
    expect(page.locator("#txn-table tbody")).to_contain_text("Unallocated refunds")
    assert page.evaluate("rows.every(r => !r.salary)")


def checked_budget(
    page: Page, income: int, adjustment: int = 0, **choices: object
) -> dict:
    """Reconcile each edit against independently supplied income and opening pay."""
    result = page.evaluate(
        """choices => {
        const snapshot = () => rows.map(r => [r.id, r.date, r.paise]);
        const before = snapshot();
        const {periods, nextMonth, opening} = budgetMonths(rows, choices);
        return {before, after:snapshot(), periods, nextMonth, opening};
    }""",
        choices,
    )
    assert result["before"] == result["after"]
    groups = result["periods"].copy()
    if result["nextMonth"]:
        groups.append(result["nextMonth"])
    assert sum(p["income"] for p in groups) == income + adjustment
    assert sum(p["adjustment"] for p in groups) == adjustment
    assert sorted(
        [row["id"], row["date"], row["paise"]] for p in groups for row in p["entries"]
    ) == sorted(result["before"])
    return result


@pytest.mark.parametrize("filtered", [False, True])
def test_december_budget(page: Page, filtered: bool) -> None:
    statement = b"2024-12-01,Rent,-45000.00\n2024-12-31,Salary,85000.00\n"
    if filtered:
        statement = (
            b"2024-11-29,Salary,80000.00\n" + statement + b"2025-01-02,Fees,-25.00\n"
        )
    period_report(page, statement, december_only=filtered)
    expect(page.locator("#txn-table tbody tr")).to_have_count(2)
    assert not page.evaluate("salaryCycles(rows).available")
    initial = checked_budget(page, 8_500_000)
    assert initial["periods"][0]["rate"] is None
    assert initial["opening"] is None
    result = checked_budget(page, 8_500_000, 8_000_000, opening="80000.00")
    (december,) = result["periods"]
    assert december["key"] == "2024-12"
    assert december["income"] == december["adjustment"] == 8_000_000
    assert december["savings"] == 3_500_000
    assert result["opening"]["label"] == "Manual opening salary"
    assert result["nextMonth"]["key"] == "2025-01"
    assert result["nextMonth"]["income"] == 8_500_000
    assert result["nextMonth"]["entries"][0]["date"] == "2024-12-31"
    assert page.evaluate("financialTotals(rows).savings") == 4_000_000
    assert checked_budget(page, 8_500_000, opening="") == initial


def test_split_salary_allocations(page: Page) -> None:
    period_report(
        page,
        b"""2024-11-01,Fees,-1.12
2024-11-20,Salary advance,100.10
2024-11-29,Salary first,300.03
2024-11-29,Salary second,200.02
2024-11-30,Salary reversal,10.00
2024-12-01,Rent,-50.25
2024-12-15,Other credit,5.07
2024-12-31,Salary December,400.04
""",
    )
    # Amount sorting puts the larger, earlier same-day credit last.
    page.locator('.sort[data-sort="amount"]').click()
    actual = 100_526
    default = checked_budget(page, actual)
    november, december = default["periods"]
    assert (november["income"], november["expenses"]) == (40_013, -888)
    assert (december["income"], december["expenses"]) == (20_509, 5_025)
    assert default["nextMonth"]["income"] == 40_004
    primary = {"2024-11": "1"}
    changed = checked_budget(page, actual, primary=primary)
    assert changed["periods"][1]["income"] == 10_517
    split = checked_budget(
        page,
        actual,
        11,
        primary=primary,
        allocations={"2": True, "7": False},
        opening="0.11",
    )
    assert split["nextMonth"] is None
    assert [p["income"] for p in split["periods"]] == [20_013, 80_524]
    assert [p["adjustment"] for p in split["periods"]] == [11, 0]
    restored = checked_budget(page, actual, allocations={"3": False, "7": False})
    assert restored["nextMonth"] is None
    assert [p["income"] for p in restored["periods"]] == [60_015, 40_511]
    assert checked_budget(page, actual) == default
    for choices, expected in [
        ({}, "2024-11-29"),
        ({"primary": primary, "allocations": {"2": True}}, "2024-11-20"),
    ]:
        assert page.evaluate(
            "c => salaryCycles(rows,c).periods.map(p=>p.key)", choices
        ) == ["2024-11-01", expected, "2024-12-31"]
    assert page.evaluate("""() => {
        const invalid = ["-1", "1.001", "1.", "1e2", " ", "1,000", "₹5", "1x", "90071992547409.92", 5, null];
        return [...invalid.map(opening=>({opening})), {primary:{"2024-11":"7"}},
          {allocations:{"4":true}}, {allocations:{"1":"false"}}, {allocations:{"99":true}}]
          .every(options => {
            try {budgetMonths(rows,options); return false;}
            catch(error) {return error instanceof RangeError;}
          });
    }""")


def test_payday_boundaries_and_corrections(page: Page) -> None:
    period_report(
        page,
        b"""2024-01-01,Leading,-5.00
2024-01-26,Early morning purchase,-10.00
2024-01-26,Salary early,200.00
2024-02-28,Groceries,-20.00
2024-02-29,Leap day purchase,-30.00
2024-03-01,Salary March,300.00
2024-03-01,Bus,-40.00
2024-03-02,Refund,0.25
2024-04-26,Coffee,-10.00
2024-04-26,Salary April,400.00
2024-04-28,Taxi,-15.00
""",
    )
    original = page.evaluate("salaryCycles(rows).periods")
    assert [(p["key"], p["end"], p["status"], p["savings"]) for p in original] == [
        ("2024-01-01", "2024-01-25", "Partial", -500),
        ("2024-01-26", "2024-02-29", "Extended", 14_000),
        ("2024-03-01", "2024-04-25", "Regular", 26_025),
        ("2024-04-26", "2024-04-28", "Partial", 37_500),
    ]
    assert [p["includeInAverage"] for p in original] == [False, False, True, False]
    assert [p["includeInComparison"] for p in original] == [False, True, True, False]
    corrected = page.evaluate(
        'salaryCycles(rows, {corrections:["2024-02-29"]}).periods'
    )
    assert len(corrected) == 5
    assert corrected[1]["end"] == "2024-02-28"
    assert corrected[1]["savings"] == 17_000
    split = corrected[2]
    assert split["corrected"] and split["key"] == split["end"] == "2024-02-29"
    assert split["income"] == 0 and split["rate"] is None
    assert split["expenses"] == 3_000
    assert [p["includeInAverage"] for p in corrected] == [
        False,
        True,
        True,
        True,
        False,
    ]
    for periods in (original, corrected):
        assert all(p["coverage"] == "uncertain" for p in periods)
        assert sum(p["income"] for p in periods) == 90_000
        assert sorted(int(r["id"]) for p in periods for r in p["entries"]) == list(
            range(11)
        )
    assert page.evaluate("""() => [
        ["2024-02-30"], ["2024-2-05"], ["2023-12-31"], ["2024-04-27"],
        ["2024-03-01"], ["2024-03-15"], ["2024-02-10","2024-02-10"],
        ["2024-02-10","2024-02-29"]
    ].every(corrections => {
        try {salaryCycles(rows,{corrections}); return false;}
        catch(error) {return error instanceof RangeError;}
    })""")
    assert page.evaluate("salaryCycles(rows).periods") == original


def test_partial_payday_figures(page: Page) -> None:
    period_report(
        page,
        b"""2024-12-05,Bills,-10.05
2025-01-02,Salary,500.11
2025-01-03,Rent,-100.15
""",
    )
    periods = page.evaluate("salaryCycles(rows).periods")
    assert [p["savings"] for p in periods] == [-1_005, 39_996]
    assert all(
        p["status"] == "Partial"
        and not p["includeInAverage"]
        and not p["includeInComparison"]
        for p in periods
    )
    assert not page.evaluate("salaryCycles(rows.filter(r=>!r.salary)).available")


def test_quiet_months_between_paydays(page: Page) -> None:
    period_report(page, b"2023-12-29,Salary,100.10\n2024-03-28,Salary,200.20\n")
    result = checked_budget(page, 30_030)
    assert [(p["key"], p["income"]) for p in result["periods"]] == [
        ("2023-12", 0),
        ("2024-01", 10_010),
        ("2024-03", 0),
    ]
    assert result["nextMonth"]["income"] == 20_020
    periods = page.evaluate(
        'salaryCycles(rows, {corrections:["2024-02-28","2024-01-30"]}).periods'
    )
    assert [(p["key"], p["end"], p["income"]) for p in periods] == [
        ("2023-12-29", "2024-01-29", 10_010),
        ("2024-01-30", "2024-02-27", 0),
        ("2024-02-28", "2024-03-27", 0),
        ("2024-03-28", "2024-03-28", 20_020),
    ]
    for period in periods[1:3]:
        assert period["corrected"] and period["entries"] == []
        assert period["coverage"] == "uncertain" and period["rate"] is None


def select_period(page: Page, mode: str) -> None:
    page.locator(f'#period-modes [value="{mode}"]').check()
    expect(page.locator("#period-status")).to_contain_text("Saved")


def test_period_salary_tooltip(page: Page) -> None:
    period_report(page, b"2024-01-02,Employer,500\n2024-02-02,Food,-40\n")
    salary = page.get_by_role("radio", name="Salary-to-Salary")
    tooltip = page.locator("#salary-tooltip")
    expect(salary).to_be_disabled()
    expect(tooltip).to_be_hidden()
    salary.hover()
    expect(tooltip).to_be_visible()
    expect(tooltip).to_contain_text("category to Salary and its treatment to Income")
    expect(tooltip).not_to_contain_text("one month")
    tooltip.hover()
    expect(tooltip).to_be_visible()
    page.keyboard.press("Escape")
    expect(tooltip).to_be_hidden()
    page.mouse.move(0, 0)
    page.get_by_role("radio", name="Calendar Month").focus()
    page.keyboard.press("Tab")
    expect(tooltip).to_be_visible()
    page.keyboard.press("Tab")
    expect(tooltip).to_be_hidden()

    page.get_by_role("button", name="Edit category for Employer").click()
    page.locator("#category").select_option("Salary")
    if page.locator("#remember").is_visible():
        page.locator("#remember").uncheck()
    page.get_by_role("button", name="Save category").click()
    expect(salary).to_be_enabled()
    salary.hover()
    expect(tooltip).to_be_hidden()
    select_period(page, "salary")


def test_period_salary_tooltip_both_reasons(page: Page) -> None:
    page.set_viewport_size({"width": 320, "height": 800})
    period_report(page, b"2024-01-02,Food,-40\n")
    tooltip = page.get_by_role("tooltip")
    page.get_by_role("radio", name="Salary-to-Salary").hover()
    expect(tooltip).to_contain_text("at least two months")
    expect(tooltip).to_contain_text("No qualifying payday")
    expect(tooltip).to_be_in_viewport(ratio=1)
    page.get_by_role("radio", name="Budget Month").hover()
    expect(tooltip).to_be_hidden()


def test_period_dashboard_and_drill_downs(page: Page) -> None:
    period_report(
        page,
        b"2024-11-02,November shopping,-100\n2024-11-29,Salary Nov,80000\n"
        b"2024-12-01,Rent,-45000\n2024-12-31,Salary Dec,85000\n",
    )
    page.locator("#toggle-totals").click()
    summary = page.locator("#financial-summary")
    calendar = summary.inner_text()
    cash = page.locator("#monthly-cash").inner_text()
    table = page.locator("#monthly-summary tbody tr")
    records = page.locator("#txn-table tbody tr")
    select_period(page, "budget")
    expect(table).to_have_count(2)
    expect(table.last).to_contain_text("₹80,000.00")
    expect(table.last).to_contain_text("₹35,000.00")
    expect(table.last).to_contain_text("43.8%")
    expect(table.first).to_contain_text("—")
    expect(page.locator("#allocation-summary")).to_contain_text("Jan 2025")
    expect(page.locator("#allocation-summary")).to_contain_text("₹85,000.00")
    expect(summary.locator('[data-kind="all"]')).to_contain_text("₹119,900.00")
    assert page.locator("#monthly-cash").inner_text() == cash
    page.locator("#monthly").scroll_into_view_if_needed()
    page.wait_for_function(
        "document.querySelector('#monthly').data?.[0].y[1] === 80000"
    )
    # Plotly receives real pointer events on a transparent layer above the bars.
    bar = page.locator("#monthly .barlayer .trace").first.locator(".point path").last
    bar.hover(force=True)
    expect(page.locator("#monthly .hoverlayer")).to_contain_text("80,000")
    bar.click(force=True)
    expect(records).to_have_count(1)
    expect(records.first).to_contain_text("Salary Nov")
    expect(records.first).to_contain_text("29 Nov 2024")
    table.last.locator('[data-kind="savings"]').click()
    expect(records).to_have_count(2)
    expect(page.locator("#txn-table tbody")).not_to_contain_text("November shopping")
    page.locator("#allocation-summary button").click()
    expect(records).to_have_count(1)
    expect(records.first).to_contain_text("Salary Dec")
    page.locator('#monthly-cash [data-kind="in"]').last.click()
    expect(records.first).to_contain_text("Salary Dec")
    select_period(page, "salary")
    expect(table.nth(1)).to_contain_text("2024-11-29 – 2024-12-30")
    expect(table.nth(1)).to_contain_text("Regular")
    expect(page.locator("#monthly + p")).to_contain_text("₹45,000.00")
    table.nth(1).locator('[data-kind="savings"]').click()
    expect(records).to_have_count(2)
    select_period(page, "calendar")
    assert summary.inner_text() == calendar
    expect(records).to_have_count(4)
    assert page.locator("#monthly").evaluate("chart => chart.data[0].y") == [
        80000,
        85000,
    ]


def test_period_opening_and_retry(page: Page) -> None:
    period_report(page, b"2024-12-01,Rent,-45000\n2024-12-31,Salary,85000\n")
    expect(page.locator('#period-modes [value="salary"]')).to_be_disabled()
    expect(page.locator("#period-hint")).to_contain_text("multiple months")
    page.get_by_role("radio", name="Salary-to-Salary").hover()
    tooltip = page.get_by_role("tooltip")
    expect(tooltip).to_contain_text("at least two months")
    expect(tooltip).not_to_contain_text("No qualifying payday")
    page.set_viewport_size({"width": 390, "height": 800})
    select_period(page, "budget")
    page.locator("#payday-settings summary").click()
    expect(page.locator("#opening")).to_be_hidden()
    page.locator("#toggle-totals").click()
    expect(page.locator("#financial-summary")).to_contain_text("zero income")
    opening = page.locator("#opening")
    opening.fill("80000.001")
    opening.press("Enter")
    expect(page.locator("#period-error")).to_contain_text("two decimal places")
    page.route("**/periods", lambda route: route.fulfill(status=503), times=1)
    opening.fill("80000")
    opening.press("Enter")
    expect(page.locator("#period-status")).to_contain_text("not saved")
    downloads = []
    page.on(
        "request",
        lambda req: downloads.append(req.url) if "/download" in req.url else None,
    )
    page.locator("#download-html").click()
    expect(page.locator("#retry-periods")).to_be_visible()
    assert not downloads
    page.locator("#retry-periods").click()
    expect(page.locator("#period-status")).to_contain_text("Saved")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.reload()
    expect(page.locator('#period-modes [value="budget"]')).to_be_checked()
    expect(page.locator("#allocation-summary .total span").first).to_be_hidden()
    page.locator("#toggle-totals").click()
    expect(page.locator("#allocation-summary")).to_contain_text("Manual opening salary")
    expect(page.locator("#financial-summary")).to_contain_text("₹35,000.00")
    expect(page.locator("#financial-summary")).to_contain_text("₹40,000.00")
    page.locator('#financial-summary [data-kind="income"]').click()
    expect(page.locator("#scope")).to_contain_text("₹80,000.00")
    expect(page.locator("#txn-table tbody tr")).to_have_count(0)
    select_period(page, "calendar")
    expect(page.locator("#allocation-summary")).to_be_empty()
    expect(page.locator('#financial-summary [data-kind="savings"]')).to_contain_text(
        "₹40,000.00"
    )


def test_period_choices_and_category_review(page: Page) -> None:
    period_report(
        page,
        b"2024-01-01,Rent,-20\n2024-01-28,Salary Early,400\n"
        b"2024-01-31,Salary Late,100\n2024-02-02,Food,-40\n2024-03-29,Salary March,500\n",
    )
    select_period(page, "budget")
    page.locator("#payday-settings summary").click()
    primary = page.locator('#paydays [type="radio"]')
    move = page.locator('#paydays [type="checkbox"]')
    primary.first.check()
    expect(move.first).to_be_checked()
    expect(move.nth(1)).not_to_be_checked()
    move.nth(1).check()
    select_period(page, "salary")
    table = page.locator("#monthly-summary tbody")
    expect(table).to_contain_text("Extended")
    expect(page.locator("#monthly + p")).to_contain_text("No regular cycles")
    page.locator("#boundary").fill("2024-01-29")
    page.locator("#correction-form button").first.click()
    expect(page.locator("#period-error")).to_contain_text("missing month")
    page.locator("#boundary").fill("2024-02-29")
    page.locator("#correction-form button").first.click()
    expect(page.locator("#period-status")).to_contain_text("Saved")
    page.reload()
    expect(table).to_contain_text("2024-01-28 – 2024-02-28")
    expect(table).to_contain_text("Corrected start")
    page.locator("#payday-settings summary").click()
    expect(primary.first).to_be_checked()
    page.locator("#boundaries button").click()
    expect(table).to_contain_text("Extended")
    select_period(page, "budget")
    expect(move.nth(1)).to_be_checked()
    page.get_by_role("button", name="Edit category for Salary Early").click()
    page.locator("#category").select_option("Income")
    if page.locator("#remember").is_visible():
        page.locator("#remember").uncheck()
    page.get_by_role("button", name="Save category").click()
    expect(page.locator("#period-warning")).to_contain_text(
        "Unavailable choices were removed"
    )
    expect(primary).to_have_count(2)
    expect(move.first).to_be_checked()
    expect(page.locator('#period-modes [value="budget"]')).to_be_checked()


def test_period_business_and_legacy_isolation(page: Page) -> None:
    period_report(page, b"2024-01-02,Salary,500\n2024-02-02,Food,-40\n")
    original = page.url
    select_period(page, "salary")
    page.goto("/")
    period_report(page, b"2024-01-02,Invoice,1000\n2024-02-02,Supplies,-40\n")
    business = page.url
    expect(page.locator('#period-modes [value="salary"]')).to_be_disabled()
    expect(page.locator("#period-hint")).to_contain_text("positive Salary credit")
    page.locator("#toggle-totals").click()
    table = page.locator("#monthly-summary tbody")
    calendar = table.inner_text()
    select_period(page, "budget")
    assert table.inner_text() == calendar
    select_period(page, "calendar")
    assert table.inner_text() == calendar
    page.goto(original)
    expect(page.locator('#period-modes [value="salary"]')).to_be_checked()
    page.goto(business)
    expect(page.locator('#period-modes [value="calendar"]')).to_be_checked()
    page.goto("/")
    preview(page)
    page.locator("#confirm-btn").click()
    page.locator("#txn-table tbody tr").first.wait_for()
    legacy = api.REPORT_DIR / f"report_{page.url.split('/')[-1]}.html"
    import pickle

    session_path = api.SESSION_DIR / f"{page.url.split('/')[-1]}.pkl"
    data = pickle.loads(session_path.read_bytes())
    data["df"].attrs.pop("coverage", None)
    session_path.write_bytes(pickle.dumps(data))
    legacy.write_text("older template", encoding="utf8")
    page.reload()
    expect(page.locator('#period-modes [value="calendar"]')).to_be_checked()
    expect(page.locator("#period-status")).to_contain_text("automatically")
    page.locator("#browse-period").select_option(index=1)
    expect(page.locator("#coverage-note")).to_contain_text("uncertain")


def test_period_private_expiry(page: Page, tmp_path: Path) -> None:
    preview(page, "private")
    page.locator("#confirm-btn").click()
    select_period(page, "budget")
    page.locator("#toggle-totals").click()
    page.locator("#payday-settings summary").click()
    page.locator("#opening").fill("7843.21")
    page.locator("#opening").press("Enter")
    expect(page.locator("#period-status")).to_contain_text(
        "Saved for this private session"
    )
    page.reload()
    expect(page.locator('#period-modes [value="budget"]')).to_be_checked()
    expect(page.locator("#opening")).to_have_value("7843.21")
    assert page.evaluate(
        "![localStorage,sessionStorage].some(s=>JSON.stringify(s).includes('7843.21'))"
    )
    offline = tmp_path / "private.html"
    with page.expect_download() as download:
        page.locator("#download-html").click()
    download.value.save_as(offline)
    api.expire_private_sessions(time.monotonic() + api.const.PRIVATE_IDLE_SECONDS + 1)
    assert page.request.get(page.url).status == 404
    assert page.request.get(page.url + "/download").status == 404
    assert page.request.post(page.url + "/periods", data={"revision": 2}).status == 404
    assert not api.private_sessions
    for folder in (api.DATA_DIR, api.REPORT_DIR, api.SESSION_DIR, api.UPLOAD_DIR):
        assert not list(folder.iterdir())
    page.context.set_offline(True)
    page.goto(offline.as_uri())
    expect(page.locator('#period-modes [value="budget"]')).to_be_checked()
    expect(page.locator("#end-private")).to_have_count(0)
    page.locator("#toggle-totals").click()
    expect(page.locator("#allocation-summary")).to_contain_text("₹7,843.21")
    expect(page.locator('#financial-summary [data-kind="savings"]')).to_contain_text(
        "₹7,522.12"
    )


def test_period_offline_snapshot_and_csv(page: Page, tmp_path: Path) -> None:
    import csv

    period_report(
        page,
        b"2024-01-01,Rent,-20\n2024-01-28,Early pay,400.01\n"
        b"2024-01-31,Salary Late,100.02\n2024-02-02,Food,-40\n2024-03-29,Salary March,500.04\n",
    )
    original = page.url
    early = page.get_by_role("button", name="Edit category for Early pay")
    early.click()
    page.locator("#category").select_option("Salary")
    if page.locator("#remember").is_visible():
        page.locator("#remember").uncheck()
    page.get_by_role("button", name="Save category").click()
    expect(early).to_have_text("Salary")
    select_period(page, "budget")
    page.locator("#toggle-totals").click()
    page.locator("#payday-settings summary").click()
    page.locator('#paydays [type="radio"]').first.check()
    page.locator('#paydays [type="checkbox"]').nth(1).check()
    page.locator("#opening").fill("300.05")
    page.locator("#opening").press("Enter")
    select_period(page, "salary")
    page.locator("#boundary").fill("2024-02-29")
    page.locator("#correction-form button").first.click()
    expect(page.locator("#period-status")).to_contain_text("Saved")
    page.reload()
    table = page.locator("#monthly-summary tbody tr")
    expect(table.nth(1)).to_contain_text("2024-01-28 – 2024-02-28")
    with page.expect_download() as download:
        page.get_by_role("link", name="Download HTML").click()
    offline = tmp_path / "cycles.html"
    download.value.save_as(offline)
    page.context.set_offline(True)
    requests = []
    page.on(
        "request",
        lambda req: requests.append(req.url) if req.url.startswith("http") else None,
    )
    page.goto(offline.as_uri())
    expect(page.locator("#period-status")).to_contain_text("open copy")
    expect(page.locator('#period-modes [value="salary"]')).to_be_checked()
    expect(page.locator("#txn-table .edit")).to_have_count(0)
    expect(table.nth(2)).to_contain_text("Corrected start")
    masked = printed_report(page, False, tmp_path / "masked-cycles.pdf")
    assert "Salary-to-Salary" in masked and "Corrected start" in masked
    assert all(
        value not in masked
        for value in ("₹", "460.03", "300.05", "940.07", "Early pay")
    )
    page.locator("#toggle-totals").click()
    expect(table.nth(1)).to_contain_text("₹460.03")
    table.nth(1).locator('[data-kind="savings"]').click()
    expect(page.locator("#txn-table tbody tr")).to_have_count(3)
    full = printed_report(page, False, tmp_path / "cycles.pdf")
    assert (
        "Salary-to-Salary" in full and "Corrected start" in full and "Partial" in full
    )
    assert "₹460.03" in full and "₹940.07" in full and "300.05" not in full
    assert "Salary March" in full
    page.locator('#period-modes [value="budget"]').check()
    expect(table.first).to_contain_text("₹280.05")
    expect(table.nth(1)).to_contain_text("₹500.03")
    expect(page.locator("#allocation-summary")).to_contain_text("₹500.04")
    table.nth(1).locator('[data-kind="income"]').click()
    with page.expect_download() as filtered:
        page.locator("#csv").click()
    with filtered.value.path().open(encoding="utf-8-sig") as stream:
        entries = list(csv.DictReader(stream))
    assert [(r["date"], r["amount"], r["category"]) for r in entries] == [
        ("2024-01-31", "100.02", "Salary"),
        ("2024-01-28", "400.01", "Salary"),
    ]
    page.locator("#payday-settings summary").click()
    page.locator("#opening").fill("999")
    page.locator("#opening").press("Enter")
    expect(table.first).to_contain_text("₹979.00")
    page.locator('#period-modes [value="calendar"]').check()
    expect(table.first).to_contain_text("₹480.03")
    page.reload()
    expect(page.locator('#period-modes [value="salary"]')).to_be_checked()
    expect(page.locator("#opening")).to_have_value("300.05")
    assert not requests
    page.context.set_offline(False)
    page.goto(original)
    expect(page.locator('#period-modes [value="salary"]')).to_be_checked()
    expect(page.locator("#opening")).to_have_value("300.05")


def test_period_budget_print_and_pending_download(page: Page, tmp_path: Path) -> None:
    period_report(
        page,
        b"2024-11-29,Salary excluded,79000\n2024-12-01,Rent,-45000\n2024-12-31,Salary Dec,85000\n",
        december_only=True,
    )
    select_period(page, "budget")
    page.locator("#toggle-totals").click()
    page.locator("#payday-settings summary").click()
    page.locator("#opening").fill("80000")

    # Hold the blur-triggered save until the download click has finished.
    pending = []
    page.route("**/periods", lambda route: pending.append(route), times=1)
    with page.expect_download() as download:
        with page.expect_request("**/periods"):
            page.locator("#download-html").click()
        expect(page.locator("#period-status")).to_contain_text("Saving")
        pending.pop().continue_()
    offline = tmp_path / "budget.html"
    download.value.save_as(offline)
    expect(page.locator('#financial-summary [data-kind="savings"]')).to_contain_text(
        "₹35,000.00"
    )
    page.locator("#allocation-summary button").click()
    full = printed_report(page, True, tmp_path / "budget.pdf")
    for value in (
        "Budget Month",
        "₹80,000.00",
        "₹85,000.00",
        "₹35,000.00",
        "₹40,000.00",
        "43.8%",
    ):
        assert value in full
    assert "Salary excluded" not in full and "Rent" in full and "Salary Dec" in full
    page.context.set_offline(True)
    page.goto(offline.as_uri())
    expect(page.locator('#period-modes [value="budget"]')).to_be_checked()
    expect(page.locator("#opening")).to_have_value("80000")
    page.locator("#monthly").scroll_into_view_if_needed()
    page.wait_for_function(
        "document.querySelector('#monthly').data?.[0].y[0] === 80000"
    )
    expect(page.locator("#monthly .ytick:visible")).to_have_count(0)
    page.evaluate("""() => {
        const capture = Plotly.toImage;
        Plotly.toImage = (fig, options) => {
            if (fig.data[0].name === "Income") window.maskedAxis = fig.layout.yaxis.showticklabels;
            return capture(fig, options);
        };
    }""")
    for button in (False, True):
        masked = printed_report(page, button, tmp_path / f"masked-budget-{button}.pdf")
        assert "Budget Month" in masked and "Manual opening salary" in masked
        assert "Allocated to Jan 2025" in masked and "Transactions omitted" in masked
        for private in (
            "₹",
            "80,000",
            "85,000",
            "35,000",
            "45,000",
            "40,000",
            "43.8%",
            "Salary Dec",
        ):
            assert private not in masked
    assert page.evaluate("window.maskedAxis") is False


def test_comparison_coverage(page: Page) -> None:
    period_report(page, b"2024-12-10,Market,-25\n", december_only=True)
    page.reload()
    page.locator("#txn-table tbody tr").first.wait_for()
    assert page.evaluate("""() => {
        const evidence = JSON.parse($("#statement-coverage").textContent);
        const cycle = {key:"2024-11-29",end:"2024-12-29"};
        return [evidence, periodCoverage({key:"2024-12"}, evidence),
            periodCoverage(cycle, evidence), periodCoverage(cycle),
            periodCoverage(cycle, {gaps:["2024-12-10"]})];
    }""") == [
        {"start": "2024-12-01", "end": "2024-12-31", "gaps": []},
        "uncertain",
        "incomplete",
        "uncertain",
        "incomplete",
    ]
    for start, end, expected in [
        ("", "2024-11-15", "incomplete"),
        ("2024-11-10", "", "incomplete"),
        ("", "", "uncertain"),
    ]:
        response = page.request.post(
            "/analyze",
            multipart={
                "files": {
                    "name": "dates.csv",
                    "mimeType": "text/csv",
                    "buffer": b"Date,Description,Amount\n2024-11-15,Shop,-5\n",
                },
                "date_from": start,
                "date_to": end,
            },
        )
        url = response.json()["report_url"]
        page.goto(url)
        assert (
            page.evaluate(
                'periodCoverage({key:"2024-11"},JSON.parse($("#statement-coverage").textContent))'
            )
            == expected
        )
        evidence = page.locator("#statement-coverage").text_content()
        assert evidence and evidence in page.request.get(url + "/download").text()


def test_comparison_calculations(page: Page) -> None:
    period_report(
        page,
        b"2024-10-12,Zomato,-5000\n2024-11-01,Market,-2000\n2024-11-15,Zomato refund,3000\n2024-12-31,Salary,85000\n2025-01-01,January,-0.01\n2025-01-31,Salary,90000\n",
    )
    pair = page.evaluate("""() => {
      const [oct, nov] = reportingSchedule(rows,{mode:"calendar"},{}).periods;
      return comparePeriods(oct,nov);
    }""")
    assert pair["summary"][3] == {
        "kind": "expenses",
        "before": 500000,
        "after": -100000,
        "change": -600000,
        "percent": "-120.0",
    }
    assert pair["summary"][0]["percent"] is None
    assert page.evaluate("[changePercent(23,2000),changePercent(-23,2000)]") == [
        "1.2",
        "-1.2",
    ]
    assert len(pair["categories"]) == 2
    for side, expected in [("before", 500000), ("after", -100000)]:
        assert sum(c["figures"][2][side] for c in pair["categories"]) == expected
    assert page.evaluate("""() => {
        const {periods,nextMonth}=reportingSchedule(rows,{mode:"budget",opening:"100.50"},{});
        const [oct,nov,dec,jan]=periods;
        return [oct.adjustment,oct.entries.length,dec.income,jan.income,jan.savings,nextMonth.income,
          comparePeriods(nov,oct).summary[3].percent,jan.entries.find(r=>r.salary).date,
          financialTotals([...jan.entries,{treatment:"transfer",paise:99999}]).savings];
    }""") == [10050, 1, 0, 8500000, 8499999, 9000000, None, "2024-12-31", 8499999]
    assert page.evaluate("""() => {
        const [a,b] = reportingSchedule(rows,{mode:"calendar"},{end:"2024-11-15"}).periods;
        const pair=comparePeriods(a,b);
        return [...pair.summary,...pair.categories.flatMap(c=>c.figures)].every(f=>f.change===null && f.percent===null);
    }""")


def test_browse_comparisons(page: Page) -> None:
    period_report(
        page,
        b"2023-12-01,Shop,-10\n2023-12-29,Salary,100\n2024-01-02,Market,-25\n2024-01-30,Salary,200\n2024-03-01,Zomato,-14\n2024-03-28,Salary,300\n",
    )
    page.locator("#toggle-totals").click()
    picker = page.locator("#browse-period")
    summary = page.locator("#financial-summary")
    records = page.locator("#txn-table tbody tr")
    original = summary.inner_text()
    expect(picker).to_have_value("")
    assert page.locator("#browse-controls button").evaluate_all(
        "buttons => buttons.every(button=>button.offsetHeight < 50 && button.scrollWidth<=button.clientWidth)"
    )
    picker.select_option("2023-12")
    expect(page.locator("#previous-period")).to_be_disabled()
    expect(summary).to_contain_text("₹90.00")
    page.locator("#next-period").press("Enter")
    expect(picker).to_have_value("2024-01")
    expect(page.locator("#cash-accounts")).to_contain_text("₹175.00")
    expect(page.locator("#merchants")).to_contain_text("Market")
    expect(records).to_have_count(2)
    assert page.evaluate("figures.daily.data[0].x") == ["2024-01-02"]
    page.locator("#next-period").click()
    expect(page.locator("#coverage-note")).to_contain_text("No confirmed")
    expect(records).to_have_count(0)
    expect(page.locator("#daily")).to_have_count(0)
    picker.select_option("2024-03")
    expect(page.locator("#next-period")).to_be_disabled()
    page.locator("#previous-period").click()
    picker.select_option("")
    assert summary.inner_text() == original
    picker.select_option("2023-12")
    page.locator("#txn-search").fill("no match")
    compare = page.locator("#compare-periods")
    compare.click()
    expect(page.locator("#baseline")).to_have_value("2024-01")
    expect(page.locator("#comparison")).to_have_value("2024-03")
    expect(page.locator('#comparison option[value="2024-01"]')).to_be_disabled()
    page.locator("#baseline").select_option("2023-12")
    table = page.locator("#comparison-table")
    expect(table).to_contain_text("40.0%")
    page.set_viewport_size({"width": 320, "height": 710})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    compare.click()
    expect(picker).to_have_value("2023-12")
    select_period(page, "budget")
    picker.select_option("2023-12")
    page.locator("#next-period").click()
    expect(summary).to_contain_text("₹75.00")
    expect(records).to_have_count(2)
    compare.click()
    expect(page.locator("#baseline")).to_have_value("2024-02")
    expect(table).to_contain_text("₹200.00")
    page.locator("#baseline").select_option("2024-01")
    expect(table).to_contain_text("₹100.00")
    compare.click()
    select_period(page, "salary")
    picker.select_option(index=1)
    expect(page.locator("#coverage-note")).to_contain_text("Incomplete")
    picker.select_option(index=3)
    expect(summary).to_contain_text("Extended")
    compare.click()
    expect(table).to_contain_text("Extended")
    expect(table).not_to_contain_text("Partial")
    page.locator("#payday-settings summary").click()
    page.locator("#boundary").fill("2024-02-29")
    page.locator("#correction-form button").first.click()
    expect(table).to_contain_text("Corrected start")
    expect(page.locator("#navigation-note")).to_contain_text("changed")
    compare.click()
    expect(picker).to_have_value("")
    picker.select_option(index=4)
    expect(records).to_have_count(1)
    expect(summary).to_contain_text("Corrected start")
    page.locator("#next-period").click()
    expect(summary).to_contain_text("Partial")


def test_browse_one_month(page: Page) -> None:
    period_report(page, b"2024-01-05,Market,-1\n")
    expect(page.locator("#compare-periods")).to_be_disabled()
    page.locator("#browse-period").select_option("2024-01")
    expect(page.locator("#next-period")).to_be_disabled()
    expect(page.locator("#previous-period")).to_be_disabled()
    expect(page.locator("#navigation-note")).to_contain_text(
        "upload statements together"
    )


@pytest.mark.parametrize("mode", ["standard", "private"])
def test_comparison_inspection(page: Page, mode: str) -> None:
    if mode == "private":
        page.locator('[value="private"]').first.check()
    page.locator(".date-options summary").click()
    page.locator("#date-to").fill("2025-01-15")
    period_report(
        page,
        b"2024-12-01,Rent,-45000\n2024-12-31,Salary,85000\n2025-01-01,Zomato,-55\n2025-01-03,Zomato refund,25\n2025-01-14,Market,-1\n",
    )
    page.locator("#toggle-totals").click()
    select_period(page, "budget")
    page.locator("#payday-settings summary").click()
    page.locator("#opening").fill("80000")
    page.locator("#opening").press("Enter")
    picker = page.locator("#browse-period")
    picker.select_option("2025-01")
    page.locator("#txn-search").fill("no match")
    page.locator('#financial-summary [data-kind="income"]').click()
    records = page.locator("#txn-table tbody tr")
    expect(records).to_have_count(1)
    expect(records).to_contain_text("31 Dec 2024")
    expect(records).to_contain_text("Allocated to Jan 2025")
    page.locator('#filters [type="reset"]').click()
    expect(records).to_have_count(3)
    page.locator("#compare-periods").click()
    table = page.locator("#comparison-table")
    expect(page.locator("#coverage-note")).to_contain_text("Changes are hidden")
    expect(table.locator("thead th")).to_have_count(3)
    table.locator('button[data-kind="savings"]').first.click()
    expect(page.locator("#scope")).to_contain_text("₹80,000.00")
    expect(records).to_have_count(1)
    expect(records).to_contain_text("Rent")
    dining = table.locator("tbody").filter(has_text="Dining")
    for kind, count in [("purchase", 1), ("refund", 1), ("expenses", 2)]:
        dining.locator(f'button[data-kind="{kind}"]').last.click()
        expect(records).to_have_count(count)
        expect(page.locator("#txn-table tbody")).not_to_contain_text("Market")
    expect(page.locator("#txn-count")).to_contain_text("₹30.00")
    page.get_by_role("button", name="Edit category for Zomato", exact=True).click()
    page.locator("#category").select_option("Groceries")
    if page.locator("#remember").is_visible():
        page.locator("#remember").uncheck()
    page.get_by_role("button", name="Save category").click()
    expect(page.locator("#feedback")).to_contain_text("Category saved")
    expect(page.locator("#baseline")).to_have_value("2024-12")
    expect(page.locator("#comparison")).to_have_value("2025-01")
    expect(dining).to_contain_text("−₹25.00")
    expect(table).to_contain_text("₹84,969.00")
    expect(table.locator("thead th")).to_have_count(3)
    page.locator("#compare-periods").click()
    expect(picker).to_have_value("2025-01")
    expect(records).to_have_count(3)
    if mode == "private":
        url = page.url
        page.locator("#end-private").click()
        page.wait_for_url("**/")
        assert page.request.get(url).status == 404
        for folder in (api.DATA_DIR, api.REPORT_DIR, api.SESSION_DIR, api.UPLOAD_DIR):
            assert not list(folder.iterdir())
        return
    page.reload()
    expect(picker).to_have_value("")
    expect(
        page.get_by_role("button", name="Edit category for Zomato", exact=True)
    ).to_have_text("Groceries")
    picker.select_option("2025-01")
    page.locator('#financial-summary [data-kind="income"]').click()
    page.locator("button.edit").click()
    page.locator("#category").select_option("Income")
    if page.locator("#remember").is_visible():
        page.locator("#remember").uncheck()
    page.get_by_role("button", name="Save category").click()
    expect(page.locator("#feedback")).to_contain_text("Category saved")
    expect(page.locator('#period-modes [value="salary"]')).to_be_disabled()
    expect(picker).to_have_value("2025-01")
    expect(records).to_have_count(0)
    page.locator("#previous-period").click()
    expect(records).to_have_count(2)


@pytest.mark.parametrize("offline", [False, True])
def test_selected_pdf(page: Page, tmp_path: Path, offline: bool) -> None:
    period_report(
        page,
        b"2023-12-10,DecemberShop,-65.43\n2023-12-31,Salary Before,8900.12\n2024-01-02,JanuaryShop INR 35.67,-35.67\n2024-01-27,Salary After,9012.34\n2024-02-29,LeapShop,-14.89\n2024-03-27,CycleEnd,-12\n2024-03-28,Salary March,9234.56\n",
    )
    if offline:
        with page.expect_download() as download:
            page.locator("#download-html").click()
        path = tmp_path / "whole.html"
        download.value.save_as(path)
        page.context.set_offline(True)
        page.goto(path.as_uri())
    picker = page.locator("#browse-period")
    page.locator("#toggle-totals").click()
    for mode, view, key, detail, include, exclude in [
        (
            "calendar",
            "Calendar Month",
            "2024-01",
            "Jan 2024",
            "JanuaryShop",
            "DecemberShop",
        ),
        (
            "budget",
            "Budget Month",
            "2024-01",
            "Jan 2024",
            "JanuaryShop",
            "DecemberShop",
        ),
        (
            "salary",
            "Salary-to-Salary",
            "2024-02-29/2024-03-27",
            "Corrected start",
            "LeapShop",
            "JanuaryShop",
        ),
    ]:
        page.locator(f'#period-modes [value="{mode}"]').check()
        if mode == "budget":
            page.locator("#payday-settings summary").click()
            page.locator("#opening").fill("7788.99")
            page.locator("#opening").press("Enter")
            picker.select_option("2023-12")
            opening = printed_report(page, False, tmp_path / "opening.pdf")
            assert "7,788.99" in opening and "JanuaryShop" not in opening
        if mode == "salary":
            page.locator("#boundary").fill("2024-02-29")
            page.locator("#correction-form button").first.click()
            picker.select_option(index=1)
            partial = printed_report(page, True, tmp_path / "partial.pdf")
            assert (
                "Partial" in partial
                and "DecemberShop" in partial
                and "Salary Before" not in partial
            )
        picker.select_option(key)
        page.locator("#txn-search").fill("no match")
        expect(page.locator("#pdf-scope")).to_contain_text(detail)
        for button in [False, True]:
            output = printed_report(page, button, tmp_path / f"{mode}-{button}.pdf")
            assert view in output and detail in output and "Full report" in output
            assert (
                include in output
                and exclude not in output
                and "Salary March" not in output
            )
            assert "7,788.99" not in output and "9,234.56" not in output
            assert "Coverage is uncertain" in output and "Import review" not in output
            if mode == "budget":
                assert (
                    "31 Dec 2023" in output
                    and "8,864.45" in output
                    and "Salary Before" not in output
                )
            if mode == "salary":
                assert "CycleEnd" in output and "Salary After" not in output
            expect(page.locator("#txn-search")).to_have_value("no match")
            expect(picker).to_have_value(key)
            page.locator("#toggle-totals").click()
            masked = printed_report(
                page, button, tmp_path / f"hidden-{mode}-{button}.pdf"
            )
            assert (
                "Masked report" in masked
                and "₹" not in masked
                and exclude not in masked
            )
            assert all(
                value not in masked
                for value in (
                    "35.67",
                    "8,900.12",
                    "9,012.34",
                    "14.89",
                    "7,788.99",
                    "Salary After",
                )
            )
            page.locator("#toggle-totals").click()
    page.locator("#compare-periods").click()
    for button in [False, True]:
        comparison = printed_report(page, button, tmp_path / f"comparison-{button}.pdf")
        assert "Spending comparison" in comparison and "Net spending" in comparison
        assert "DecemberShop" in comparison and "Salary March" in comparison
        page.locator("#toggle-totals").click()
        masked = printed_report(page, button, tmp_path / "comparison-hidden.pdf")
        assert (
            "₹" not in masked
            and "DecemberShop" not in masked
            and "Net spending" in masked
        )
        page.locator("#toggle-totals").click()


def test_overlapping_comparison_exports(page: Page, tmp_path: Path) -> None:
    import csv

    header = b"Bank,Example Bank\nAccount Number,1234567890\nDate,Description,Amount,Transaction ID\n"
    cafe = b"2024-10-01,Cafe,-25.01,TX-A\n"
    files: list[FilePayload] = [
        {
            "name": "first.csv",
            "mimeType": "text/csv",
            "buffer": header + cafe + b"2024-10-01,Cafe,-25.01,TX-B\n",
        },
        {
            "name": "second.csv",
            "mimeType": "text/csv",
            "buffer": header + cafe + b"2024-11-03,Market,broken,TX-C\n",
        },
    ]
    page.locator("#file-input").set_input_files(files)
    page.locator("#analyze-btn").click()
    expect(page.locator("#confirm-btn")).to_be_disabled()
    page.get_by_role("textbox", name="Signed amount").fill("-12.00")
    page.get_by_role("button", name="Save correction").click()
    expect(page.get_by_text("Excluded copies (1)")).to_be_visible()
    page.locator("#confirm-btn").click()
    page.locator("#toggle-totals").click()
    picker = page.locator("#browse-period")
    picker.select_option("2024-10")
    expect(page.locator("#financial-summary")).to_contain_text("₹50.02")
    page.locator("#next-period").click()
    expect(page.locator("#financial-summary")).to_contain_text("₹12.00")
    page.locator("#compare-periods").click()
    table = page.locator("#comparison-table")
    expect(table).to_contain_text("−₹38.02")
    expect(table).to_contain_text("-76.0%")
    page.locator("#swap-periods").click()
    expect(table).to_contain_text("316.8%")
    table.locator('button[data-kind="purchase"]').nth(1).click()
    expect(page.locator("#txn-table tbody tr")).to_have_count(2)
    with page.expect_download() as filtered:
        page.locator("#csv").click()
    with filtered.value.path().open(encoding="utf-8-sig") as stream:
        assert [(r["date"], r["amount"]) for r in csv.DictReader(stream)] == [
            ("2024-10-01", "-25.01")
        ] * 2
    page.locator("#compare-periods").click()
    expect(picker).to_have_value("2024-11")
    text = printed_report(page, False, tmp_path / "corrected.pdf")
    assert "Market" in text and "Cafe" not in text and "12.00" in text


def test_gap_inside_paydays(page: Page) -> None:
    page.locator("#file-input").set_input_files(
        {
            "name": "gap.csv",
            "mimeType": "text/csv",
            "buffer": b"Date,Description,Amount\n2024-01-27,Salary,700\n2024-02-21,Incomplete,broken\n2024-02-27,Salary,600\n2024-03-27,Salary,500\n",
        }
    )
    page.locator("#analyze-btn").click()
    page.get_by_role("button", name="Skip row").click()
    page.locator("#confirm-btn").click()
    select_period(page, "salary")
    page.locator("#compare-periods").click()
    expect(page.locator("#coverage-note")).to_contain_text(
        "Incomplete coverage for 2024-01-27"
    )
    expect(page.locator("#comparison-table thead th")).to_have_count(3)
    page.locator("#comparison").select_option(index=2)
    expect(page.locator("#comparison-table")).to_contain_text("Partial")
    expect(page.locator("#comparison-table thead th")).to_have_count(3)


def test_selected_retry(page: Page, tmp_path: Path) -> None:
    period_report(
        page,
        b"2023-12-31,Outside,-111\n"
        + b"".join(f"2024-01-03,Inside{i:02},-2\n".encode() for i in range(55))
        + b"2024-01-12,OtherShop,-3\n",
    )
    page.locator("#toggle-totals").click()
    picker = page.locator("#browse-period")
    picker.select_option("2024-01")
    page.locator("#txn-search").fill("Inside")
    page.locator(".pager .next").first.click()
    page.evaluate("""() => {
        const original=HTMLImageElement.prototype.decode;
        HTMLImageElement.prototype.decode=function(){
            HTMLImageElement.prototype.decode=original;
            return Promise.reject(new Error("test"));
        };
    }""")
    errors = []

    def dismiss(dialog):
        errors.append(dialog.message)
        dialog.dismiss()

    page.once("dialog", dismiss)
    page.locator("#pdf").click()
    expect(page.locator("#pdf")).to_be_enabled()
    assert errors and "retry" in errors[0]
    page.evaluate("window.print=()=>{}")
    page.locator("#pdf").click()
    expect(page.locator("#pdf")).to_be_enabled()
    for button in [True, False]:
        output = printed_report(page, button, tmp_path / f"retry-{button}.pdf")
        assert "Outside" not in output and "OtherShop" in output
        assert all(f"Inside{i:02}" in output for i in range(55))
        expect(page.locator("#txn-table tbody tr")).to_have_count(5)
        expect(picker).to_have_value("2024-01")
        expect(page.locator("#txn-search")).to_have_value("Inside")
    picker.select_option("")
    assert "Outside" in printed_report(page, False, tmp_path / "all.pdf")


def test_period_rankings(page: Page) -> None:
    lines = [f"2024-01-02,Vendor{i:02},-100" for i in range(18)]
    lines.extend(f"2024-01-02,UPI/CR/Shop{i:02},-200" for i in range(12))
    lines.extend(["2024-02-01,Cafe,-2", "2024-02-02,UPI/CR/Kiosk,-3"])
    period_report(page, ("\n".join(lines) + "\n").encode())
    picker = page.locator("#browse-period")
    expect(page.locator("#merchants")).not_to_contain_text("Cafe")
    expect(page.locator("#upi")).not_to_contain_text("Kiosk")
    picker.select_option("2024-02")
    expect(page.locator("#merchants")).to_contain_text("Cafe")
    expect(page.locator("#upi")).to_contain_text("Kiosk")
    page.locator("#upi button").click()
    expect(page.locator("#txn-table tbody tr")).to_have_count(1)
    picker.select_option("")
    expect(page.locator("#merchants tbody tr")).to_have_count(15)
    expect(page.locator("#upi tbody tr")).to_have_count(10)


def test_rule_back_restores_dashboard(page: Page) -> None:
    period_report(
        page, b"2024-01-01,Salary,500\n2024-02-02,Swiggy,-40\n2024-02-03,Cafe,-10\n"
    )
    report = page.url
    select_period(page, "budget")
    page.locator("#browse-period").select_option("2024-02")
    search = page.locator("#txn-search")
    search.fill("Swiggy")
    page.get_by_role("button", name="Edit category for Swiggy").click()
    page.locator("#category").select_option("Shopping")
    page.locator("#remember").check()
    page.get_by_role("button", name="Save category").click()
    edit = page.get_by_role("button", name="Edit rule")
    expect(edit).to_be_visible()
    edit.scroll_into_view_if_needed()
    y = page.evaluate("scrollY")
    edit.click()
    page.wait_for_url("**/settings#rule-0")
    expect(page.locator("#body-0 input").first).to_be_visible()
    assert len(page.context.pages) == 1
    page.go_back()
    expect(page).to_have_url(report)
    expect(search).to_have_value("Swiggy")
    expect(page.locator('#period-modes [value="budget"]')).to_be_checked()
    expect(page.locator("#browse-period")).to_have_value("2024-02")
    expect(page.locator("button.edit")).to_have_text("Shopping")
    # Saved-rule feedback is gone on return, so the new bottom may be higher.
    assert y > 0
    page.wait_for_function(
        "y => Math.abs(scrollY-Math.min(y, document.documentElement.scrollHeight-innerHeight))<5",
        arg=y,
        timeout=5000,
    )
    assert page.evaluate(
        "!JSON.stringify([history.state,localStorage,sessionStorage]).includes('Swiggy')"
    )
    with page.expect_download() as download:
        page.locator("#csv").click()
    assert len(download.value.path().read_text(encoding="utf-8-sig").splitlines()) == 2


def test_private_back_after_expiry(page: Page) -> None:
    preview(page, "private")
    page.locator("#confirm-btn").click()
    expect(page.locator("#txn-table tbody tr")).to_have_count(2)
    page.get_by_role("link", name="Settings").click()
    expect(page.locator("#rule-search")).to_be_visible()
    assert len(page.context.pages) == 1
    api.expire_private_sessions(time.monotonic() + api.const.PRIVATE_IDLE_SECONDS + 1)
    page.go_back()
    expect(page.locator("body")).to_contain_text("Report not found")
    expect(page.locator("#txn-table")).to_have_count(0)

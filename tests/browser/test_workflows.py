"""Exercise the local app with isolated storage, synthetic statements and a real browser."""

import os
import socket
import time
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from threading import Thread

import pdfplumber
import pytest
import uvicorn
from playwright.sync_api import Browser, ConsoleMessage, Page, expect, sync_playwright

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
def page(browser: Browser, server: str) -> Iterator[Page]:
    with browser.new_context(base_url=server) as context:
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def check_console(msg: ConsoleMessage) -> None:
            if msg.type != "error":
                return
            # Chromium also logs HTTP errors for the deliberately failed preview requests.
            if "/preview/" in msg.location["url"] and msg.text.startswith(
                "Failed to load resource"
            ):
                if "503" in msg.text or "410" in msg.text:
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
    expect(page.locator("#txn-table tbody")).to_contain_text("Refund")

"""Run the local desktop server with the platform browser host."""

import os
import socket
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from typing import Iterator


@contextmanager
def local_server() -> Iterator[str]:
    import uvicorn
    from app.fast_api import app

    # Reserve the actual socket through startup, including when port 8000 is busy.
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                app, log_config=None, access_log=False, timeout_graceful_shutdown=5
            )
        )
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 20
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Local server did not start")
                time.sleep(0.02)
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(8)
            if thread.is_alive():
                raise RuntimeError("Local server did not stop")


def run_qt_window(url: str, smoke: bool) -> int:
    from PySide6.QtCore import QTimer, QUrl, Qt
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWebEngineCore import (
        QWebEnginePage,
        QWebEngineProfile,
        QWebEngineUrlRequestInterceptor,
        QWebEngineScript,
        QWebEngineSettings,
    )
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox

    class LocalOnly(QWebEngineUrlRequestInterceptor):
        def interceptRequest(self, info):
            target = info.requestUrl()
            if target.scheme() in ("blob", "data", "about"):
                return
            info.block(
                target.scheme() != "http"
                or target.host() != "127.0.0.1"
                or target.port() != origin.port()
            )

    origin = QUrl(url)
    window = QMainWindow()
    window.setWindowTitle("KaasLens")
    window.resize(1200, 850)
    profile = QWebEngineProfile(window)
    guard = LocalOnly(profile)
    profile.setUrlRequestInterceptor(guard)
    view = QWebEngineView(window)
    view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
    page = QWebEnginePage(profile, view)
    page.settings().setAttribute(
        QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False
    )
    view.setPage(page)
    window.setCentralWidget(view)
    toolbar = window.addToolBar("Navigation")
    toolbar.setMovable(False)
    back = page.action(QWebEnginePage.WebAction.Back)
    back.setShortcut(QKeySequence.StandardKey.Back)
    toolbar.addAction(back)

    def download(item):
        name = Path(item.suggestedFileName()).name
        if name not in ("kaaslens-report.html", "financial-transactions.csv"):
            item.cancel()
            return
        if smoke:
            path = str(Path(os.environ["KAASLENS_DATA_DIR"]) / name)
        else:
            path, _ = QFileDialog.getSaveFileName(window, "Save export", name)
        if not path:
            item.cancel()
            return
        item.setDownloadDirectory(str(Path(path).parent))
        item.setDownloadFileName(Path(path).name)
        if smoke:

            def next_export():
                if not item.isFinished():
                    return
                if name == "financial-transactions.csv":
                    page.runJavaScript(
                        "document.getElementById('download-html').click()"
                    )
                else:
                    page.runJavaScript("downloadPdf()")

            item.isFinishedChanged.connect(next_export)
        item.accept()

    profile.downloadRequested.connect(download)

    # Qt sends printRequested before asynchronous PDF rendering finishes.
    # Keep the dashboard's print layout locked until the completion signal.
    script = QWebEngineScript()
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setSourceCode("""
        const requestPrint = window.print.bind(window);
        window.print = () => new Promise((resolve, reject) => {
          window.finishDesktopPrint = ok => {
            delete window.finishDesktopPrint;
            if (ok) resolve(); else reject(new Error("PDF export failed"));
          };
          requestPrint();
        });
    """)
    page.scripts().insert(script)

    smoke_complete = False

    def printed(path: str, ok: bool):
        nonlocal smoke_complete
        page.runJavaScript(
            "window.finishDesktopPrint?.(" + ("true" if ok else "false") + ")"
        )
        if smoke:
            if not ok:
                QApplication.exit(2)
                return
            import pdfplumber

            with pdfplumber.open(path) as document:
                text = " ".join(p.extract_text() for p in document.pages)
            if "Masked report" not in text or "Example Salary" in text:
                QApplication.exit(3)
                return
            smoke_complete = True
            QApplication.exit(0)

    def print_report():
        if smoke:
            path = str(Path(os.environ["KAASLENS_DATA_DIR"]) / "test.pdf")
        else:
            path, _ = QFileDialog.getSaveFileName(
                window, "Save as PDF", "kaaslens-report.pdf", "PDF (*.pdf)"
            )
        if path:
            page.printToPdf(path)
        else:
            printed("", True)

    page.pdfPrintingFinished.connect(printed)
    page.printRequested.connect(print_report)
    save_pdf = toolbar.addAction(
        "Save as PDF",
        lambda: page.runJavaScript(
            "if (typeof downloadPdf === 'function') downloadPdf()"
        ),
    )
    save_pdf.setShortcut(QKeySequence.StandardKey.Print)
    save_pdf.setEnabled(False)

    def loaded(ok: bool):
        save_pdf.setEnabled(ok and page.url().path().startswith("/report/"))
        if not ok:
            if smoke:
                QApplication.exit(2)
            else:
                QMessageBox.warning(
                    window,
                    "KaasLens",
                    "Could not open this page. Go back or restart KaasLens.",
                )
            return
        if smoke:
            if page.url().path() == "/":
                page.runJavaScript("""
                    const data = new FormData();
                    data.append("files", new File(["Date,Description,Amount\\n2024-01-01,Example Salary,1000\\n2024-01-02,Cafe,-25\\n"], "example.csv"));
                    fetch("/analyze", {method:"POST",body:data}).then(r=>r.json()).then(d=>location.assign(d.report_url));
                """)
            elif page.url().path().startswith("/report/"):
                page.runJavaScript("""
                    if (document.querySelectorAll('#txn-table tbody tr').length === 2) {
                        document.getElementById('csv').click();
                    }
                """)

    view.loadFinished.connect(loaded)
    if smoke:
        QTimer.singleShot(60000, lambda: QApplication.exit(2))
    window.show()
    view.load(QUrl(url + "/"))
    result = QApplication.exec()
    # The page must be destroyed before its off-the-record profile.
    from shiboken6 import delete

    delete(view)
    if smoke:
        root = Path(os.environ["KAASLENS_DATA_DIR"])
        if (
            not smoke_complete
            or b"Example Salary"
            not in (root / "financial-transactions.csv").read_bytes()
            or b"plotly-source" not in (root / "kaaslens-report.html").read_bytes()
        ):
            return 4
    return result


def verify_imports(url: str, fixtures: Path) -> None:
    """Exercise packaged readers against synthetic test inputs in a disposable profile."""
    import httpx

    with httpx.Client(base_url=url, trust_env=False, timeout=45) as client:
        for suffix in ("xls", "xlsx", "pdf"):
            source = fixtures / f"example.{suffix}"
            result = client.post(
                "/analyze", files={"files": (source.name, source.read_bytes())}
            )
            result.raise_for_status()
            report = client.get(result.json()["report_url"] + "/download")
            report.raise_for_status()
            if (
                b"plotly-source" not in report.content
                or b"transaction-source" not in report.content
            ):
                raise RuntimeError("Incomplete offline report")


def run_window(url: str, smoke: bool) -> int:
    if sys.platform == "win32":
        from app.windows_desktop import run_window as run_webview

        with TemporaryDirectory() as tmp:
            result = run_webview(url, Path(tmp) / "browser", smoke)
        if result:
            raise RuntimeError("WebView2 initialization or verification failed")
        return 0
    return run_qt_window(url, smoke)


def main() -> int:
    if sys.argv[1:] == ["--pdf-worker"]:
        from app.statements.pdf_importer import _worker

        _worker()
        return 0
    os.environ["KAASLENS_DESKTOP"] = "1"
    smoke = sys.argv[1:2] == ["--smoke-test"]
    if sys.platform != "win32":
        from PySide6.QtWidgets import QApplication

        application = QApplication(["KaasLens"])
        application.setApplicationName("KaasLens")
    try:
        if smoke:
            with TemporaryDirectory() as profile:
                os.environ["KAASLENS_DATA_DIR"] = profile
                with local_server() as url:
                    if len(sys.argv) == 3:
                        verify_imports(url, Path(sys.argv[2]))
                    return run_window(url, True)
        with local_server() as url:
            return run_window(url, False)
    except Exception:
        if smoke:
            raise
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                0,
                "Could not start KaasLens. Check the Microsoft Edge WebView2 Runtime, .NET Framework and access to your local profile. See docs/desktop.md for setup.",
                "KaasLens",
                16,
            )
            return 1
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.critical(
            None,
            "KaasLens",
            "Could not start KaasLens. Check access to your local profile and restart.",
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

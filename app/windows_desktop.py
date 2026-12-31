"""Windows desktop host using the installed WebView2 runtime."""

import re
import time
from pathlib import Path
from threading import Event

from app.const import data_root


def allowed_request(url: str, origin: str) -> bool:
    # WebView2 supplies absolute, canonical URLs, including the port.
    return (
        url.startswith((origin + "/", "blob:" + origin + "/", "data:"))
        or url == "about:blank"
    )


def export_name(path: str) -> str | None:
    # Edge adds " (n)" when the user's Downloads folder already has the file.
    name = re.sub(r" \(\d+\)(?=\.[^.]+$)", "", Path(path).name)
    return (
        name if name in {"kaaslens-report.html", "financial-transactions.csv"} else None
    )


def run_window(origin: str, cache: Path, smoke: bool) -> int:
    import webview

    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    webview.settings["ALLOW_FILE_URLS"] = False
    # Install the native guards on an inert bootstrap page before loading any app content.
    window = webview.create_window(
        "KaasLens",
        html="<p>Starting KaasLens…</p>",
        width=1200,
        height=850,
    )
    ready = Event()
    blocked = Event()
    completed = Event()
    profile = data_root()

    def choose(name):
        from System.Windows.Forms import SaveFileDialog, DialogResult

        if smoke:
            return str(profile / name)
        dialog = SaveFileDialog()
        try:
            dialog.FileName = name
            dialog.RestoreDirectory = True
            ext = Path(name).suffix
            dialog.Filter = f"{ext[1:].upper()} (*{ext})|*{ext}"
            if dialog.ShowDialog(window.native) == DialogResult.OK:
                return dialog.FileName
        finally:
            dialog.Dispose()
        return None

    def save_pdf():
        from System import Action

        tasks = []

        def start_print():
            core = window.native.browser.webview.CoreWebView2
            if not core.Source.startswith(origin + "/report/"):
                return
            path = choose("kaaslens-report.pdf")
            if path:
                settings = core.Environment.CreatePrintSettings()
                settings.PageWidth = 210 / 25.4
                settings.PageHeight = 297 / 25.4
                settings.ShouldPrintBackgrounds = True
                tasks.append(core.PrintToPdfAsync(path, settings))

        window.native.Invoke(Action(start_print))
        # Wait on pywebview's bridge thread, never on the WinForms event loop.
        if not tasks:
            return True
        # Reading a pending .NET Result property holds the Python GIL and can
        # deadlock the UI thread on its next Python callback.
        deadline = time.monotonic() + 90
        while not tasks[0].IsCompleted:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)
        return bool(tasks[0].Result)

    def install():
        from System import Action
        from System.Windows.Forms import ToolStrip, ToolStripButton

        form = window.native
        browser = form.browser
        core = browser.webview.CoreWebView2
        core.Settings.IsPasswordAutosaveEnabled = False
        core.Settings.IsGeneralAutofillEnabled = False

        def navigation(_, args):
            if not args.Uri.startswith(origin + "/"):
                args.Cancel = True

        def resource(_, args):
            if not allowed_request(args.Request.Uri, origin):
                args.Response = core.Environment.CreateWebResourceResponse(
                    None, 403, "Blocked", ""
                )
                blocked.set()

        def popup(_, args):
            args.Handled = True

        def download(_, args):
            name = export_name(args.ResultFilePath)
            args.Handled = True
            if not name:
                args.Cancel = True
                return
            # Defer modal UI until WebView2 has returned from the event callback.
            pending = args.GetDeferral()

            def select_file():
                try:
                    path = choose(name)
                    if path:
                        args.ResultFilePath = path
                    else:
                        args.Cancel = True
                finally:
                    pending.Complete()

            form.BeginInvoke(Action(select_file))

        def permission(_, args):
            from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState

            # Only the automated fixture lacks user gestures for sequential exports.
            if (
                smoke
                and str(args.PermissionKind) == "MultipleAutomaticDownloads"
                and args.Uri.startswith(origin + "/")
            ):
                args.State = CoreWebView2PermissionState.Allow
            else:
                args.State = CoreWebView2PermissionState.Deny

        core.PermissionRequested += permission
        core.NavigationStarting += navigation
        core.WebResourceRequested += resource
        core.NewWindowRequested -= browser.on_new_window_request
        core.NewWindowRequested += popup
        core.DownloadStarting -= browser.on_download_starting
        core.DownloadStarting += download
        bar = ToolStrip()
        back = ToolStripButton("← Back")
        back.Enabled = False
        back.Click += lambda *_: core.GoBack()

        pdf = ToolStripButton("Save as PDF")
        pdf.Enabled = False

        def save_report(*_):
            core.ExecuteScriptAsync("if(typeof downloadPdf==='function')downloadPdf()")

        pdf.Click += save_report

        def history(*_):
            back.Enabled = core.CanGoBack
            pdf.Enabled = core.Source.startswith(origin + "/report/")

        core.HistoryChanged += history
        bar.Items.Add(back)
        bar.Items.Add(pdf)
        form.Controls.Add(bar)
        browser.webview.BringToFront()
        if smoke:
            core.AddScriptToExecuteOnDocumentCreatedAsync("""
                const markError = () => sessionStorage.setItem("desktop-error","1");
                window.addEventListener("error", markError);
                window.addEventListener("unhandledrejection", markError);
                const logError = console.error;
                console.error = (...args) => {markError(); logError(...args)};
            """)
        ready.set()

    def exercise():
        from System import Action

        try:
            if not window.events.loaded.wait(25):
                raise RuntimeError("WebView2 did not start")
            if window.gui.renderer != "edgechromium":
                raise RuntimeError("WebView2 unavailable")
            window.native.Invoke(Action(install))
            window.run_js(f"location.replace('{origin}/')")
            if not smoke:
                return

            def wait_for(check):
                until = time.monotonic() + 20
                while time.monotonic() < until:
                    if check():
                        return
                    time.sleep(0.15)
                raise RuntimeError("Desktop check timed out")

            wait_for(
                lambda: window.evaluate_js("!!document.querySelector('#dropzone')")
            )
            port = 49152 if origin.endswith(":49151") else 49151
            window.run_js(f"fetch('http://127.0.0.1:{port}/blocked').catch(()=>{{}})")
            if not blocked.wait(3):
                raise RuntimeError("Request guard not exercised")
            window.run_js("""
              const data = new FormData();
              data.append("files",new File(["Date,Description,Amount\\n2024-01-01,Example Salary,1000\\n2024-01-02,Cafe,-25\\n"],"example.csv"));
              fetch("/analyze",{method:"POST",body:data}).then(r=>r.json()).then(d=>location.assign(d.report_url));
            """)
            wait_for(
                lambda: window.evaluate_js(
                    "document.querySelectorAll('#txn-table tbody tr').length === 2"
                )
            )
            for button, name, marker in (
                ("csv", "financial-transactions.csv", b"Example Salary"),
                ("download-html", "kaaslens-report.html", b"plotly-source"),
                ("pdf", "kaaslens-report.pdf", b"%%EOF"),
            ):
                print("Checking", button, flush=True)
                window.run_js(f"document.getElementById('{button}').click()")
                path = profile / name
                wait_for(lambda: path.exists() and marker in path.read_bytes())
            import pdfplumber

            with pdfplumber.open(profile / "kaaslens-report.pdf") as doc:
                text = " ".join(page.extract_text() for page in doc.pages)
            if "Masked report" not in text or "Example Salary" in text:
                raise RuntimeError("Unexpected PDF content")
            print("Checking settings and Back", flush=True)
            window.run_js("""
                const search=document.getElementById('txn-search');
                search.value='Cafe';
                search.dispatchEvent(new Event('input',{bubbles:true}));
            """)
            wait_for(
                lambda: window.evaluate_js(
                    "document.querySelectorAll('#txn-table tbody tr').length === 1"
                )
            )
            window.load_url(origin + "/settings")
            wait_for(
                lambda: window.evaluate_js(
                    "document.querySelector('#matches')?.textContent === 'No obvious conflicts'"
                )
            )
            window.native.Invoke(
                Action(lambda: window.native.browser.webview.CoreWebView2.GoBack())
            )
            wait_for(
                lambda: window.evaluate_js(
                    "document.querySelector('#txn-search')?.value === 'Cafe'"
                )
            )
            if window.evaluate_js("sessionStorage.getItem('desktop-error')"):
                raise RuntimeError("Page script error in WebView2")
            completed.set()
        except Exception:
            ready.clear()
            if smoke:
                import traceback

                traceback.print_exc()
        finally:
            if smoke or not ready.is_set():
                window.destroy()

    def loaded():
        if ready.is_set():
            window.run_js(
                "window.print=async()=>{if(!await window.pywebview.api.save_pdf())throw Error('Print failed')}"
            )

    window.events.loaded += loaded
    window.expose(save_pdf)
    webview.start(
        exercise, gui="edgechromium", private_mode=True, storage_path=str(cache)
    )
    return 0 if ready.is_set() and (not smoke or completed.is_set()) else 1

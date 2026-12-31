# Third-party software

Apache 2.0 covers KaasLens. Dependencies retain their own licenses. The source lockfile (uv.lock) records exact source dependencies and hashes. The desktop archive carries a build environment inventory and copies the license and notice files supplied in the installed distributions. Build tools in that inventory may never enter the executable.

- Python uses the [PSF license](https://docs.python.org/3/license.html). The [PyInstaller bootloader exception](https://pyinstaller.org/en/stable/license.html) covers frozen applications.
- FastAPI, Jinja2, Uvicorn, pandas, NumPy, Plotly, openpyxl, xlrd and pdfplumber use permissive licenses. Preserve copyright and permission notices. Embedded Plotly.js includes its own header. Check its third-party JavaScript notices separately.
- Windows uses pywebview and pythonnet with the installed [Microsoft Edge WebView2 Runtime](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution). The archive includes WebView2 SDK assemblies and loader DLLs. Check the SDK redistribution terms and required notices for the versions shipped by pywebview before publication.
- macOS and Linux only. Review [Qt WebEngine licensing](https://doc.qt.io/qt-6/qtwebengine-licensing.html) for Qt, Chromium and bundled libraries. The candidate uses dynamically loaded Qt for Python. Preserve the ability to replace these libraries. The source tree supplies the LGPL 3.0, GPL 3.0 and LGPL 2.1 texts in the third_party folder, copied to `licenses/Qt` in the archive. Include corresponding sources, third-party credits and rebuild information for the exact binaries before distribution. See [Qt sources](https://download.qt.io/archive/qt/) and [Qt for Python sources](https://download.qt.io/official_releases/QtForPython/).
- Check licenses for bundled PDFium, OpenSSL, fonts, platform runtime libraries and native extensions on each OS. Review the separate license trees under `licenses/` in the archive.

## Publication check

The generated inventory is a starting point. Compare the actual executable, libraries, plugins and data with upstream redistribution requirements. Resolve missing notices (including wheels with metadata only), corresponding source access and third-party credits for the exact builds before approving a public release. Keep a copy of that review with the release evidence.

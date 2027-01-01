"""Local launch, release evidence and negative privacy checks."""

import hashlib
import os
import shutil
import socket
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
import uvicorn

from app import const, desktop
from scripts import check_privacy, package_desktop, release


def test_desktop_profile(monkeypatch, tmp_path):
    monkeypatch.delenv("KAASLENS_DATA_DIR", raising=False)
    monkeypatch.setenv("KAASLENS_DESKTOP", "1")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert const.data_root().name == "KaasLens"
    assert const.data_root() != const.PROJECT_DIR
    monkeypatch.setenv("KAASLENS_DATA_DIR", str(tmp_path / "isolated"))
    assert const.data_root() == tmp_path / "isolated"
    assert const.TEMPLATES_DIR.is_relative_to(const.PROJECT_DIR)


def test_desktop_loopback_and_shutdown(monkeypatch, tmp_path):
    import app.fast_api as api

    for name in ("DATA_DIR", "UPLOAD_DIR", "SESSION_DIR", "REPORT_DIR"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(api, name, tmp_path / name)
    # The web launcher may already be listening.
    try:
        busy = socket.create_server(("127.0.0.1", 8000))
    except OSError:
        busy = None
    try:
        with desktop.local_server() as url:
            host = urlsplit(url)
            assert host.hostname == "127.0.0.1" and host.port and host.port != 8000
            assert httpx.get(url, trust_env=False).is_success
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", host.port), timeout=1)
    finally:
        if busy:
            busy.close()


def test_desktop_start_failure(monkeypatch):
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets: None)
    with pytest.raises(RuntimeError, match="did not start"):
        with desktop.local_server():
            pytest.fail("Should not enter window")


@pytest.mark.parametrize(
    "path",
    [
        "data/rules.json",
        "Reports/example.html",
        "secret.xlsx",
        ".env.local",
        "backup.pkl",
        "test.PDF",
        "private.csv",
        "uploads/test.txt",
    ],
)
def test_private_files(path):
    assert check_privacy.prohibited(path)
    assert not check_privacy.prohibited("tests/fixtures/axis_reversed_columns.csv")


def test_private_index_fails_without_disclosing_content(tmp_path):
    script = Path(check_privacy.__file__).resolve()

    def run(*cmd):
        return subprocess.run(cmd, cwd=tmp_path, capture_output=True)

    assert not run("git", "init").returncode
    sample = tmp_path / "example.txt"
    sample.write_text("synthetic")
    assert not run("git", "add", ".").returncode
    assert not run(sys.executable, str(script)).returncode
    for path, data in [
        (tmp_path / "sensitive.csv", "hidden-synthetic"),
        (sample, "ghp_" + "x" * 36),
    ]:
        path.write_text(data)
        assert not run("git", "add", ".").returncode
        result = run(sys.executable, str(script))
        assert result.returncode == 1 and b"Sensitive file" in result.stderr
        assert data.encode() not in result.stderr + result.stdout
        if path != sample:
            path.unlink()


def test_history_exception_is_exact_and_history_only(monkeypatch):
    commit, blob, path = b"a" * 40, b"b" * 40, b"data/rules.json"
    fingerprint = hashlib.sha256(b"\0".join((commit, path, blob))).hexdigest()
    monkeypatch.setattr(check_privacy, "REVIEWED_CHANGES", {fingerprint})
    raw = (
        commit
        + b"\0\n:000000 100644 "
        + b"0" * 40
        + b" "
        + blob
        + b" A\0"
        + path
        + b"\0"
    )
    assert not list(check_privacy.history_changes(raw))
    for before, after in [
        (commit, b"c" * 40),
        (blob, b"d" * 40),
        (path, b"data/new.json"),
    ]:
        changed = raw.replace(before, after)
        assert len(list(check_privacy.history_changes(raw + changed))) == 1
    monkeypatch.setattr(
        check_privacy, "git", lambda *args: b"100644 " + blob + b" 0\t" + path + b"\0"
    )
    assert not check_privacy.check()


def test_history_checks_messages_and_rejects_shallow_clones(monkeypatch):
    monkeypatch.setattr(check_privacy, "git", lambda *args: b"true\n")
    with pytest.raises(ValueError, match="full clone"):
        check_privacy.check(history=True)
    monkeypatch.setattr(
        check_privacy,
        "git",
        lambda *args: {
            "rev-parse": b"false\n",
            "for-each-ref": b"tag:commit\ncommit:\n",
        }.get(args[0], b"ghp_" + b"x" * 36),
    )
    assert not check_privacy.check(history=True)


def test_history_rejects_tags_outside_commit_log(monkeypatch):
    replies = {"rev-parse": b"false\n", "for-each-ref": b"tag:blob\n"}
    monkeypatch.setattr(check_privacy, "git", lambda *args: replies[args[0]])
    assert not check_privacy.check(history=True)


def test_windows_packager_excludes_external_search_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    monkeypatch.setenv("PATH", "other-application")
    monkeypatch.setenv("PYTHONPATH", "other-modules")
    env = package_desktop.packaging_environment()
    assert "other-application" not in env["PATH"] and "PYTHONPATH" not in env
    assert str(tmp_path / "System32") in env["PATH"].split(os.pathsep)
    assert os.environ["PATH"] == "other-application"


@pytest.mark.parametrize(
    ("system", "machine"),
    [("linux", "x86_64"), ("darwin", "arm64"), ("win32", "ARM64"), ("win32", "x86")],
)
def test_deferred_release_targets(monkeypatch, system, machine):
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(package_desktop.platform, "machine", lambda: machine)
    with pytest.raises(RuntimeError, match="Windows x64"):
        package_desktop.target()


def test_archive_notices_and_renderer(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(package_desktop.platform, "machine", lambda: "AMD64")
    assert package_desktop.target() == "windows-x64"
    for name in ("LICENSE", "NOTICE", "THIRD_PARTY.md"):
        shutil.copyfile(name, tmp_path / name)
    folder = tmp_path / "licenses"
    for src, dest in package_desktop.supplemental_notices():
        (folder / dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, folder / dest)
    for name in (
        "Python.txt",
        "inventory.txt",
        "pypdfium2/pdfium.txt",
        "plotly/LICENSE.txt",
    ):
        path = folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("fixture")
    assert {p.name for p in folder.glob("*-NOTICES.txt")} == {
        "COMMON-NOTICES.txt",
        "WINDOWS-NOTICES.txt",
    }
    assert "MapLibre-LICENSE.txt" in (folder / "COMMON-NOTICES.txt").read_text(
        encoding="utf8"
    )
    for section in (
        "WebView2-LICENSE.txt",
        "WebView2-NOTICE.txt",
        "proxy_tools-LICENSE.txt",
    ):
        assert section in (folder / "WINDOWS-NOTICES.txt").read_text(encoding="utf8")
    lib = tmp_path / "KaasLens/_internal/webview/lib"
    lib.mkdir(parents=True)
    dll = lib / "WebView2Loader.dll"
    dll.write_bytes(b"fixture")
    monkeypatch.setattr(
        package_desktop,
        "WEBVIEW2",
        {dll.name: hashlib.sha256(b"fixture").hexdigest()},
    )
    package_desktop.verify_notices(tmp_path)
    qt = lib / "QtWebEngineProcess.exe"
    qt.touch()
    with pytest.raises(ValueError, match="Unexpected Qt"):
        package_desktop.verify_notices(tmp_path)
    qt.unlink()
    for filename in ("ucrtbase.dll", "api-ms-win-core-console-l1-1-0.dll"):
        runtime = lib / filename
        runtime.touch()
        with pytest.raises(ValueError, match="Universal CRT"):
            package_desktop.verify_notices(tmp_path)
        runtime.unlink()
    dll.write_bytes(b"changed")
    with pytest.raises(ValueError, match="WebView2 SDK"):
        package_desktop.verify_notices(tmp_path)
    (folder / "COMMON-NOTICES.txt").write_text("changed")
    with pytest.raises(ValueError, match="Incorrect bundled notice"):
        package_desktop.verify_notices(tmp_path)


def test_release_identity():
    version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    sha = "a" * 40
    assert release.validate("v" + version, sha, sha) == version
    with pytest.raises(ValueError):
        release.validate("v0.0.0", sha, sha)
    with pytest.raises(ValueError):
        release.validate("v" + version, sha, "b" * 40)


def test_release_approval_binds_windows_zip(tmp_path):
    for target in release.TARGETS:
        (tmp_path / ("KaasLens-1.0.0-" + target)).write_bytes(b"synthetic")
    sums = release.manifest(tmp_path, "1.0.0")
    expected = release.approval("a" * 40, sums)
    assert "budgets" not in expected and "cycles masking" in expected
    record = {
        "state": "approved",
        "comment": expected,
        "environments": [{"name": "release"}],
    }
    assert release.approved([record], expected)
    assert not release.approved(
        [
            {
                **record,
                "comment": expected.replace("cycles masking", "cycles budgets masking"),
            }
        ],
        expected,
    )
    assert not release.approved([], expected)
    assert not release.approved([{**record, "state": "rejected"}], expected)
    assert not release.approved([record], release.approval("b" * 40, sums))
    assert release.TARGETS == ("windows-x64.zip",)
    extra = tmp_path / "KaasLens-1.0.0-linux-x64.tar.gz"
    extra.write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        release.manifest(tmp_path, "1.0.0")
    extra.unlink()
    windows = tmp_path / "KaasLens-1.0.0-windows-x64.zip"
    windows.write_bytes(b"rebuilt")
    assert not release.approved(
        [record], release.approval("a" * 40, release.manifest(tmp_path, "1.0.0"))
    )
    windows.unlink()
    with pytest.raises(ValueError):
        release.manifest(tmp_path, "1.0.0")


@pytest.mark.parametrize(
    "uri",
    [
        "http://127.0.0.1:12340/",
        "http://127.0.0.1:1234.example/",
        "http://127.0.0.1:1234@outside.invalid/",
        "blob:https://outside.invalid/x",
        "file:///tmp/example",
        "https://outside.invalid/",
        "http://localhost:1234/",
    ],
)
def test_webview_blocks_other_origins(uri):
    from app.windows_desktop import allowed_request

    assert not allowed_request(uri, "http://127.0.0.1:1234")


def test_webview_local_exports():
    from app.windows_desktop import allowed_request, export_name

    origin = "http://127.0.0.1:1234"
    for url in (
        origin + "/report/example",
        "blob:" + origin + "/example",
        "data:image/png;base64,AA==",
        "about:blank",
    ):
        assert allowed_request(url, origin)
    assert export_name("financial-transactions (4).csv") == "financial-transactions.csv"
    assert export_name("kaaslens-report (10).html") == "kaaslens-report.html"
    assert export_name("financial-transactions.csv.exe") is None
    assert export_name("other.html") is None


@pytest.mark.parametrize("platform", ["win32", "linux", "darwin"])
def test_default_desktop_host(monkeypatch, tmp_path, platform):
    from app import windows_desktop

    origin = "http://127.0.0.1:1234"
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("KAASLENS_DATA_DIR", raising=False)
    monkeypatch.setenv("KAASLENS_DESKTOP", "1")
    calls = []

    def webview(url, cache, smoke):
        assert const.data_root() == tmp_path / "KaasLens"
        assert cache.parent.is_dir() and cache.parent != const.data_root()
        calls.append(("webview", url, smoke))
        return 0

    def qt(url, smoke):
        calls.append(("qt", url, smoke))
        return 0

    monkeypatch.setattr(windows_desktop, "run_window", webview)
    monkeypatch.setattr(desktop, "run_qt_window", qt)
    monkeypatch.setattr(sys, "platform", platform)
    assert desktop.run_window(origin, False) == 0
    assert calls == [("webview" if platform == "win32" else "qt", origin, False)]


def test_windows_runtime_error_does_not_fall_back(monkeypatch):
    from app import windows_desktop

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(windows_desktop, "run_window", lambda *args: 1)
    with pytest.raises(RuntimeError, match="WebView2"):
        desktop.run_window("http://127.0.0.1:1234", True)

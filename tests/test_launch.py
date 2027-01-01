"""Local launch, release evidence and negative privacy checks."""

import hashlib
import os
import shutil
import socket
import subprocess
import sys
import tomllib
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlsplit
from zipfile import ZipFile

import httpx
import pytest
import uvicorn

from app import __main__ as launcher, const
from scripts import check_privacy, release


@pytest.mark.skipif(sys.platform != "win32", reason="Windows launcher")
@pytest.mark.parametrize(
    "extracted,expected", [(False, "Extract the entire"), (True, "Install uv")]
)
def test_launcher_setup_guidance(tmp_path, extracted, expected):
    folder = tmp_path / "KaasLens folder"
    folder.mkdir()
    script = "Start KaasLens.bat"
    (folder / script).write_bytes((const.PROJECT_DIR / script).read_bytes())
    if extracted:
        (folder / "uv.lock").touch()
        (folder / "app").mkdir()
        (folder / "app" / "__main__.py").touch()
    result = subprocess.run(
        [os.environ["COMSPEC"], "/d", "/c", "KaasLens folder\\Start KaasLens.bat"],
        cwd=tmp_path,
        env={**os.environ, "PATH": str(tmp_path)},
        input=b"\n",
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 1 and expected.encode() in result.stdout


@pytest.mark.skipif(os.name != "posix" or not shutil.which("make"), reason="POSIX Make")
def test_make_launcher(tmp_path):
    folder = tmp_path / "KaasLens folder"
    folder.mkdir()
    shutil.copyfile(const.PROJECT_DIR / "Makefile", folder / "Makefile")
    make = shutil.which("make")
    assert make

    def invoke(*args):
        return subprocess.run(
            [make, *args],
            cwd=folder,
            env={"PATH": str(folder)},
            capture_output=True,
            text=True,
            timeout=10,
        )

    assert invoke("help").returncode == 0
    result = invoke("run")
    assert result.returncode and "Extract the entire" in result.stderr
    (folder / "app").mkdir()
    for path in ("pyproject.toml", "uv.lock", "app/__main__.py"):
        (folder / path).touch()
    result = invoke()
    assert result.returncode and "Install uv" in result.stderr

    uv = folder / "uv"
    uv.write_text('#!/bin/sh\necho "$@"\n')
    uv.chmod(0o755)
    for args in [(), ("run",)]:
        result = invoke(*args)
        assert result.returncode == 0
        assert (
            result.stdout.splitlines()[-1]
            == "run --locked --no-dev python -m app --open"
        )


def test_user_profile(monkeypatch, tmp_path):
    monkeypatch.delenv("KAASLENS_DATA_DIR", raising=False)
    monkeypatch.setenv("KAASLENS_USER_PROFILE", "1")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local AppData"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    if sys.platform == "win32":
        expected = tmp_path / "Local AppData"
    elif sys.platform == "darwin":
        expected = Path.home() / "Library" / "Application Support"
    else:
        expected = tmp_path / "xdg"
    assert const.data_root() == expected / "KaasLens"
    monkeypatch.setenv("KAASLENS_DATA_DIR", str(tmp_path / "isolated"))
    assert const.data_root() == tmp_path / "isolated"
    assert const.TEMPLATES_DIR.is_relative_to(const.PROJECT_DIR)


def test_open_browser_after_startup_and_shutdown(monkeypatch, tmp_path):
    import app.fast_api as api

    for name in ("DATA_DIR", "UPLOAD_DIR", "SESSION_DIR", "REPORT_DIR"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(api, name, tmp_path / name)
    opened = Event()
    urls = []

    def capture(url):
        urls.append(url)
        opened.set()
        return True

    monkeypatch.setattr(launcher.webbrowser, "open", capture)
    server = launcher.BrowserServer(
        uvicorn.Config(api.app, host="127.0.0.1", port=0, log_config=None)
    )
    try:
        busy = socket.create_server(("127.0.0.1", 8000))
    except OSError:
        busy = None
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    try:
        assert opened.wait(10) and server.started
        (url,) = urls
        host = urlsplit(url)
        assert host.hostname == "127.0.0.1" and host.port and host.port != 8000
        with httpx.Client(base_url=url, trust_env=False) as client:
            assert client.get("/").is_success
            assert (
                client.get("/", headers={"Host": "outside.invalid"}).status_code == 400
            )
            for origin in ("null", "https://outside.invalid", "http://127.0.0.1:8000"):
                assert (
                    client.post("/preview", headers={"Origin": origin}).status_code
                    == 403
                )
            assert (
                client.post(
                    "/preview", headers={"Sec-Fetch-Site": "same-site"}
                ).status_code
                == 403
            )
            assert client.get("/", headers={"Origin": url.rstrip("/")}).is_success
    finally:
        if busy:
            busy.close()
        server.should_exit = True
        thread.join(timeout=10)
    assert not thread.is_alive()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", host.port), timeout=1)


@pytest.mark.parametrize("args,port", [([], 0), (["--port", "8765"], 8765)])
def test_open_profile_and_failed_start(monkeypatch, args, port):
    monkeypatch.setattr(sys, "argv", ["app", "--open", *args])
    monkeypatch.delenv("KAASLENS_DATA_DIR", raising=False)
    monkeypatch.setenv("KAASLENS_USER_PROFILE", "0")

    def failed(server):
        assert server.config.port == port and server.config.host == "127.0.0.1"
        assert const.data_root().name == "KaasLens"

    monkeypatch.setattr(launcher.BrowserServer, "run", failed)
    with pytest.raises(SystemExit, match="could not start"):
        launcher.main()


@pytest.mark.parametrize("args", [["--reload"], ["--port", "0"], ["--port", "65536"]])
def test_invalid_launcher_options(monkeypatch, args):
    monkeypatch.setattr(sys, "argv", ["app", "--open", *args])
    with pytest.raises(SystemExit) as error:
        launcher.main()
    assert error.value.code == 2


def test_browser_failure_shows_manual_url(monkeypatch, capsys):
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: False)
    launcher.open_browser("http://127.0.0.1:1234/")
    assert "Open http://127.0.0.1:1234/ manually" in capsys.readouterr().out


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


def test_release_identity():
    version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    sha = "a" * 40
    assert release.validate("v" + version, sha, sha) == version
    with pytest.raises(ValueError):
        release.validate("v0.0.0", sha, sha)
    with pytest.raises(ValueError):
        release.validate("v" + version, sha, "b" * 40)


def test_source_archive_excludes_untracked_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init"], check=True)
    Path("Start KaasLens.bat").write_text("example")
    shutil.copyfile(const.PROJECT_DIR / "Makefile", "Makefile")
    Path("local.pkl").write_text("synthetic")
    subprocess.run(["git", "add", "Makefile", "Start KaasLens.bat"], check=True)
    tree = subprocess.check_output(["git", "write-tree"], text=True).strip()
    release.archive_source(Path("out"), "1.0.0", tree)
    with ZipFile("out/KaasLens-1.0.0-source.zip") as archive:
        assert archive.namelist() == [
            "KaasLens-1.0.0/",
            "KaasLens-1.0.0/Makefile",
            "KaasLens-1.0.0/Start KaasLens.bat",
        ]


def test_release_approval_binds_source_zip(tmp_path):
    source = tmp_path / "KaasLens-1.0.0-source.zip"
    source.write_bytes(b"synthetic")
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
    extra = tmp_path / "KaasLens-1.0.0-linux-x64.tar.gz"
    extra.write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        release.manifest(tmp_path, "1.0.0")
    extra.unlink()
    source.write_bytes(b"rebuilt")
    assert not release.approved(
        [record], release.approval("a" * 40, release.manifest(tmp_path, "1.0.0"))
    )
    source.unlink()
    with pytest.raises(ValueError):
        release.manifest(tmp_path, "1.0.0")

"""Build a native candidate from a locked desktop-only environment."""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
from importlib.metadata import distributions
from pathlib import Path

# Compared with Microsoft.Web.WebView2 1.0.3856.49 from NuGet. A renderer
# upgrade needs a fresh comparison with the SDK and its license files.
WEBVIEW2 = {
    "Microsoft.Web.WebView2.Core.dll": "8219a3135436c147f8eb02fb831e99596103eebc18b6d7b794ca93f4c67018a2",
    "Microsoft.Web.WebView2.WinForms.dll": "c48f8d729dc531288d2c53a6241effe7922ed1b947850b2442008a945c098c48",
    "runtimes/win-arm64/native/WebView2Loader.dll": "0937030efc718f3da77c5e0978fb5046e381d0bb7b01acaad31a535a1b588a33",
    "runtimes/win-x64/native/WebView2Loader.dll": "eb5335edeaa6f2122c044e82aab2351dc8c9b4e0fe5e578c71922fb61be285e7",
    "runtimes/win-x86/native/WebView2Loader.dll": "04814b2c59314c6452d61b821a4a3a5c5f8e8577b55b985f6a7a4b59f8907ec5",
}


def supplemental_notices():
    for name in ("COMMON-NOTICES.txt", "WINDOWS-NOTICES.txt"):
        yield Path("third_party") / name, Path(name)


def verify_notices(root: Path) -> None:
    for name in ("LICENSE", "NOTICE", "THIRD_PARTY.md"):
        if (root / name).read_bytes() != Path(name).read_bytes():
            raise ValueError("Package notices do not match source")
    folder = root / "licenses"
    for src, dest in supplemental_notices():
        if not src.stat().st_size or (folder / dest).read_bytes() != src.read_bytes():
            raise ValueError(f"Incorrect bundled notice for {dest}")
    for name in ("Python.txt", "inventory.txt"):
        if not (folder / name).stat().st_size:
            raise ValueError("Empty license or build inventory")
    for component, filename in (("pypdfium2", "pdfium.txt"), ("plotly", "LICENSE.txt")):
        if not any(f.stat().st_size for f in (folder / component).rglob(filename)):
            raise ValueError(f"Missing notices for {component}")
    app = root / "KaasLens"
    for path in app.rglob("*"):
        filename = path.name.lower()
        if filename.startswith(("pyside6", "qt6", "qtwebengine")):
            raise ValueError("Unexpected Qt component in Windows package")
        if filename == "ucrtbase.dll" or filename.startswith("api-ms-win-"):
            raise ValueError("Use the system Universal CRT on Windows 10 and later")
    lib = app / "_internal/webview/lib"
    actual = {
        path.relative_to(lib).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in lib.rglob("*.dll")
        if "webview2" in path.name.lower()
    }
    if actual != WEBVIEW2:
        raise ValueError("Review WebView2 SDK files and redistribution notices")


def target() -> str:
    machine = platform.machine().lower()
    if (
        sys.platform != "win32"
        or machine not in {"amd64", "x86_64"}
        or sys.maxsize <= 2**32
    ):
        raise RuntimeError("Desktop releases require Windows x64")
    return "windows-x64"


def notices(root: Path) -> None:
    for name in ("LICENSE", "NOTICE", "THIRD_PARTY.md"):
        shutil.copyfile(name, root / name)
    folder = root / "licenses"
    folder.mkdir()
    for src, dest in supplemental_notices():
        shutil.copyfile(src, folder / dest)
    inventory = [f"Python {platform.python_version()}"]
    shutil.copyfile(
        Path(sys.base_prefix) / "LICENSE.txt",
        folder / "Python.txt",
    )
    for dist in distributions():
        name = dist.metadata["Name"]
        terms = (
            dist.metadata.get("License-Expression")
            or dist.metadata.get("License")
            or "See upstream terms"
        )
        if name.lower().replace("-", "_") == "proxy_tools":
            terms = "BSD source notice (metadata says MIT), see WINDOWS-NOTICES.txt"
        inventory.append(f"{name} {dist.version} -- {terms.splitlines()[0]}")
        for file in dist.files or ():
            if ".." in file.parts or file.is_absolute():
                continue
            if any(
                part.lower().startswith(
                    ("license", "licence", "copying", "notice", "copyright")
                )
                for part in file.parts
            ):
                dest = folder / name / str(file)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(str(dist.locate_file(file)), dest)
    (folder / "inventory.txt").write_text(
        "\n".join(sorted(inventory)) + "\n", encoding="utf8"
    )


def packaging_environment() -> dict[str, str]:
    env = os.environ.copy()
    if sys.platform == "win32":
        # PyInstaller searches PATH for DLLs, including unrelated apps' private copies.
        windows = Path(os.environ["SystemRoot"])
        env["PATH"] = os.pathsep.join(
            map(
                str,
                (
                    Path(sys.executable).parent,
                    sys.base_prefix,
                    Path(sys.base_prefix) / "DLLs",
                    windows / "System32",
                    windows,
                ),
            )
        )
        env.pop("PYTHONPATH", None)
    return env


def build():
    version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    system = target()
    label = f"KaasLens-{version}-{system}"
    Path("build").mkdir(exist_ok=True)
    output = Path("dist")
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="build") as work:
        base = Path(work).resolve()
        options = [
            "--onedir",
            "--name",
            "KaasLens",
            "--noupx",
            "--paths",
            str(Path.cwd()),
            "--distpath",
            str(base / "bundle"),
            "--workpath",
            str(base / "work"),
            "--specpath",
            str(base),
            "--add-data",
            f"{Path('app/templates').resolve()}:app/templates",
            "--collect-data",
            "plotly",
            "--collect-data",
            "pdfminer",
            "--hidden-import",
            "uvicorn.logging",
            "--hidden-import",
            "uvicorn.loops.auto",
            "--hidden-import",
            "uvicorn.protocols.http.auto",
            "--hidden-import",
            "uvicorn.lifespan.on",
            "--exclude-module",
            "pytest",
        ]
        options += [
            "--exclude-module",
            "PySide6",
            "--hidden-import",
            "webview.platforms.edgechromium",
            "--hidden-import",
            "webview.platforms.winforms",
        ]
        # Preserve the worker's redirected standard pipes.
        options += ["--hide-console", "hide-early"]
        subprocess.run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                *options,
                str(Path("app/desktop.py").resolve()),
            ],
            check=True,
            env=packaging_environment(),
        )
        root = base / label
        root.mkdir()
        name = "KaasLens"
        shutil.move(base / "bundle" / name, root / name)
        notices(root)
        verify_notices(root)
        for path in root.rglob("*"):
            rel = path.relative_to(root)
            if path.is_symlink() and not path.resolve().is_relative_to(root):
                raise ValueError("Package contains an external symlink")
            if path.name.lower() in {
                "rules.json",
                "settings.json",
                "accounts.json",
                ".env",
                "sessions",
                "uploads",
                "reports",
            } or path.suffix.lower() in {
                ".pkl",
                ".xlsx",
                ".xls",
                ".pdf",
                ".csv",
                ".key",
            }:
                raise ValueError(f"Unexpected file in desktop bundle ({rel.suffix})")
        shutil.make_archive(
            str(output / label),
            "zip",
            base,
            label,
        )


if __name__ == "__main__":
    build()

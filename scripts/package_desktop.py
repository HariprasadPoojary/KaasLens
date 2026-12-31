"""Build a native candidate from a locked desktop-only environment."""

import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
from importlib.metadata import distributions
from pathlib import Path


def target() -> str:
    machine = platform.machine().lower()
    if sys.platform == "darwin" and machine == "arm64":
        return "macos-arm64"
    if machine in {"x86_64", "amd64"}:
        if sys.platform == "win32":
            return "windows-x64"
        if sys.platform == "linux":
            return "linux-x64"
    raise RuntimeError("Unsupported desktop target")


def notices(root: Path) -> None:
    for name in ("LICENSE", "NOTICE", "THIRD_PARTY.md"):
        shutil.copyfile(name, root / name)
    folder = root / "licenses"
    folder.mkdir()
    if sys.platform != "win32":
        shutil.copytree("third_party", folder / "Qt")
    inventory = [f"Python {platform.python_version()}"]
    shutil.copyfile(
        Path(sys.base_prefix) / "LICENSE.txt"
        if sys.platform == "win32"
        else Path(sys.base_prefix)
        / "lib"
        / f"python{sys.version_info.major}.{sys.version_info.minor}"
        / "LICENSE.txt",
        folder / "Python.txt",
    )
    for dist in distributions():
        name = dist.metadata["Name"]
        terms = (
            dist.metadata.get("License-Expression")
            or dist.metadata.get("License")
            or "See upstream terms"
        )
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
        if sys.platform == "win32":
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
        else:
            options += ["--exclude-module", "app.windows_desktop"]
        if sys.platform == "darwin":
            options += ["--windowed", "--osx-bundle-identifier", "org.kaaslens.desktop"]
        subprocess.run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                *options,
                str(Path("app/desktop.py").resolve()),
            ],
            check=True,
        )
        root = base / label
        root.mkdir()
        name = "KaasLens.app" if sys.platform == "darwin" else "KaasLens"
        shutil.move(base / "bundle" / name, root / name)
        notices(root)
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
            "zip" if sys.platform == "win32" else "gztar",
            base,
            label,
        )


if __name__ == "__main__":
    build()

"""Run the exact extracted package with synthetic inputs and no development environment."""

import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory


def main():
    sys.path[:0] = [str(Path.cwd()), str(Path("tests").resolve())]
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        os.environ["KAASLENS_DATA_DIR"] = str(root / "fixture-profile")
        from test_excel_importer import write_workbook
        from test_pdf_importer import statement_pdf

        for ext in ("xls", "xlsx"):
            write_workbook(
                root / f"example.{ext}",
                {
                    "Example": [
                        ["Date", "Description", "Amount"],
                        ["01/01/2024", "Example Salary", 1000],
                        ["02/01/2024", "Cafe", -25],
                    ]
                },
            )
        (root / "example.pdf").write_bytes(statement_pdf())
        version = tomllib.loads(Path("pyproject.toml").read_text())["project"][
            "version"
        ]
        from scripts.package_desktop import target

        ext = "zip" if sys.platform == "win32" else "tar.gz"
        archive = Path("dist") / f"KaasLens-{version}-{target()}.{ext}"
        shutil.unpack_archive(archive, root / "package")
        (package,) = (root / "package").iterdir()
        for name in ("LICENSE", "NOTICE", "THIRD_PARTY.md"):
            if (package / name).read_bytes() != Path(name).read_bytes():
                raise ValueError("Package notices do not match source")
        exe = {
            "win32": "KaasLens/KaasLens.exe",
            "linux": "KaasLens/KaasLens",
            "darwin": "KaasLens.app/Contents/MacOS/KaasLens",
        }[sys.platform]
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("PYTHON", "UV_", "KAASLENS_", "VIRTUAL_ENV"))
        }
        env["PATH"] = (
            os.defpath
            if sys.platform != "win32"
            else os.environ["SystemRoot"] + "\\System32"
        )
        subprocess.run(
            [str(package / exe), "--smoke-test", str(root)],
            check=True,
            timeout=180,
            cwd=tmp,
            env=env,
        )


if __name__ == "__main__":
    main()

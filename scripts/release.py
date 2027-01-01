"""Bind the release, its evidence and its exact downloads to one revision."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

REPOSITORY = "HariprasadPoojary/KaasLens"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate(tag: str, revision: str, head: str) -> str:
    project = tomllib.loads(Path("pyproject.toml").read_text())["project"]
    version = project["version"]
    lock = tomllib.loads(Path("uv.lock").read_text())["package"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version) or tag != "v" + version:
        raise ValueError("Tag must match the project version")
    if revision != head or not re.fullmatch("[a-f0-9]{40}", head):
        raise ValueError("Revision must be the exact checked-out commit")
    if [p["version"] for p in lock if p["name"] == "kaaslens"] != [version]:
        raise ValueError("Lockfile version mismatch")
    if (
        project["license"] != "Apache-2.0"
        or "Copyright 2026 Hariprasad Poojary" not in Path("NOTICE").read_text()
    ):
        raise ValueError("Check project licensing")
    return version


def source_name(version: str) -> str:
    return f"KaasLens-{version}-source.zip"


def archive_source(folder: Path, version: str, revision: str) -> None:
    """Export only the reviewed Git tree, excluding all local runtime data."""
    folder.mkdir()
    subprocess.run(
        [
            "git",
            "archive",
            "--format=zip",
            f"--prefix=KaasLens-{version}/",
            "-o",
            str(folder / source_name(version)),
            revision,
        ],
        check=True,
    )


def manifest(folder: Path, version: str) -> str:
    name = source_name(version)
    actual = {p.name for p in folder.iterdir()} - {"SHA256SUMS", "RELEASE.md"}
    if actual != {name}:
        raise ValueError("Incomplete or unexpected release files")
    file = folder / name
    if not file.is_file() or file.is_symlink() or not file.stat().st_size:
        raise ValueError("Missing or empty source archive")
    return f"{digest(file)}  {name}\n"


def approval(revision: str, sums: str) -> str:
    evidence = hashlib.sha256(sums.encode()).hexdigest()
    return f"Approve {revision} {evidence} source {sums.split()[0]} launcher imports reports Back exports Settings Private shutdown cycles masking licensing privacy passed"


def approved(reviews: list[dict], expected: str) -> bool:
    return any(
        review["state"] == "approved"
        and review["comment"].strip() == expected
        and any(env["name"] == "release" for env in review["environments"])
        for review in reviews
    )


def main():
    task = sys.argv[1]
    revision = os.environ["REVISION"]
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    version = validate(os.environ["TAG"], revision, head)
    if task == "validate":
        return
    folder = Path("release")
    if task == "stage":
        archive_source(folder, version, revision)
    sums = manifest(folder, version)
    notes = f"""# KaasLens {version}

Analyze CSV, Excel and digital PDF statements in your browser on your own computer.

Download KaasLens-{version}-source.zip, verify it and extract the entire folder. Install [uv](https://docs.astral.sh/uv/getting-started/installation/).

- On Windows, double-click Start KaasLens.bat.
- On macOS with Make, open Terminal in the extracted folder and run `make run`.
- On any supported system, run `uv run --locked --no-dev python -m app --open` from the extracted folder.

First launch may download Python and dependencies. Keep the console open and press Ctrl+C there to stop. Private mode leaves explicit downloads in place.

[Source](https://github.com/{REPOSITORY}/tree/{revision}) · [Setup and verification](https://github.com/{REPOSITORY}/blob/{revision}/README.md#get-started)
"""
    expected = approval(revision, sums)
    if task == "stage":
        (folder / "SHA256SUMS").write_text(sums, newline="\n")
        (folder / "RELEASE.md").write_text(notes, encoding="utf8", newline="\n")
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as out:
            print(
                "### Review the candidate\n\nCheck each item in docs/releasing.md before using this environment approval comment.\n\n```text\n"
                + expected
                + "\n```",
                file=out,
            )
        return
    if (folder / "SHA256SUMS").read_bytes() != sums.encode() or (
        folder / "RELEASE.md"
    ).read_bytes() != notes.encode():
        raise ValueError("Candidate files changed")
    if task == "approve":
        if (
            os.environ["GITHUB_REPOSITORY"] != REPOSITORY
            or os.environ["GITHUB_RUN_ATTEMPT"] != "1"
        ):
            raise ValueError("Use a fresh official release run")
        if not approved(json.load(sys.stdin), expected):
            raise ValueError("Missing release approval for the exact candidate")
    elif task != "verify":
        raise ValueError("Unknown command")


if __name__ == "__main__":
    main()

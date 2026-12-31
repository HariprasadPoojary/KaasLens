"""Reject private paths and common credentials without echoing paths or contents."""

import re
import subprocess
import sys
from pathlib import PurePosixPath

FIXTURES = {
    "tests/fixtures/" + name + ".csv"
    for name in ("axis_reversed_columns", "debit_credit_aliases", "sbi_metadata_split")
}
SECRET = re.compile(
    rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_)[a-zA-Z0-9_]{30,}|AKIA[A-Z0-9]{16}|(?:ECS/)[A-Z]{4,10}\d{10,}|(?:sk-|xox[baprs]-)[\w-]{24,}"
)


def prohibited(name: str) -> bool:
    path = PurePosixPath(name.lower())
    return (
        bool(
            set(path.parts)
            & {
                "data",
                "reports",
                "sessions",
                "uploads",
                "output",
                "dist",
                ".venv",
                ".agents",
                "build",
                "__pycache__",
            }
        )
        or path.name.startswith(".env")
        or (path.name.startswith("report_") and path.suffix in {".htm", ".html"})
        or path.name
        in {
            "rules.json",
            "accounts.json",
            "settings.json",
            "id_rsa",
            "id_ed25519",
            "credentials.json",
        }
        or path.suffix
        in {
            ".xls",
            ".xlsx",
            ".xlsm",
            ".pdf",
            ".pkl",
            ".pickle",
            ".pem",
            ".key",
            ".p12",
            ".pfx",
            ".sqlite",
            ".db",
            ".tmp",
            ".log",
            ".zip",
            ".bak",
            ".pyc",
        }
        or (path.suffix == ".csv" and name not in FIXTURES)
    )


def git(*args):
    return subprocess.check_output(["git", *args])


def check(history: bool = False) -> bool:
    # Read committed/index objects, never local financial files.
    if history:
        if git("rev-parse", "--is-shallow-repository").strip() != b"false":
            raise ValueError("History checks need a full clone")
        entries = git("rev-list", "--objects", "--all").splitlines()
        objects = [line.split(b" ", 1) for line in entries if b" " in line]
        # A renamed file can share an object ID. Check every historical path too.
        names = git(
            "log", "--all", "--format=", "--no-renames", "--name-only", "-z"
        ).split(b"\0")
        if any(prohibited(n.decode(errors="replace")) for n in names if n):
            return False
        if SECRET.search(git("log", "--all", "--format=%B")):
            return False
    else:
        objects = []
        for line in git("ls-files", "--stage", "-z").split(b"\0"):
            if not line:
                continue
            info, name = line.split(b"\t", 1)
            mode, sha, _ = info.split()
            if mode not in {b"100644", b"100755"}:
                return False
            objects.append([sha, name])
    with subprocess.Popen(["git", "cat-file", "--batch"], stdin=-1, stdout=-1) as proc:
        assert proc.stdin and proc.stdout
        for sha, name in objects:
            if prohibited(name.decode(errors="replace")):
                proc.stdin.close()
                return False
            proc.stdin.write(sha + b"\n")
            proc.stdin.flush()
            _, kind, size = proc.stdout.readline().split()
            content = proc.stdout.read(int(size) + 1)
            if kind == b"blob" and SECRET.search(content):
                proc.stdin.close()
                return False
        proc.stdin.close()
    return proc.returncode == 0


if __name__ == "__main__":
    if not check("--history" in sys.argv):
        sys.exit(
            "Sensitive file or pattern found. Inspect the proposed changes privately."
        )

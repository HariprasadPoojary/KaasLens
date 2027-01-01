"""Reject private paths and common credentials without echoing paths or contents."""

import hashlib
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


# ADR-046. Exact commit, path and blob triples from the public history reviewed
# through ef735cb. Never apply these fingerprints to the index or new commits.
REVIEWED_CHANGES = frozenset(
    {
        "ab9b3338c15a5d489d462e554f1ba34e2be979f6ca407c131830feb3c11cdffe",
        "111fd7b4ba6c97ae2d62a246454de3cc5c12b0c8077a92c8fc92d5dde9400d08",
        "14ae37121f02a73b43359f1755d2a3546c860b5ccf01ee980944ed175b138425",
        "18830fd63e6b4ed45d6a96da382e22f1cfa4d2088cd4a1bb2eda7db81a65dfd9",
        "2c3c467f38d98d2105226bf581e6c7f9e26135ccf92d006f8c50ecf1589603d2",
        "3b292ace05a1113f99c3397c2a2367ee26f68c5986ab5a8699842387c237b6d1",
        "3bef91351a8cd9636268fcf3a91ffdc641c8191e483386412c86470be1855462",
        "42eff0b27c0ec0a7e66a275cb4ac9b7b2bb01797342fb06f4083f0288dfff952",
        "5cf7119a834b641b052606b8d2800daed5d1a67157b6043490cc8925be0f6bc7",
        "7f56ff8d454e7016668f63eb0a6abc431d925b604a4741e90958e3418a425584",
        "8e5fce397404259e4eb51edd29d7252f12026dc2aecd624bfa9df9c1e15403be",
        "9cd443faeb8829c6059639f655850f725ee5560e8697c1d6b0c8dd3be371bbc2",
        "a6092439b9e02585d3e90e1e36a93a1097f2d51b44903479b96f43e180cd3cff",
        "b815f1864e5e7287f26b7ed763e85ef760be46e1ddc1ae405ca79eb93389ebc6",
        "c9669384e939789fe964e2292f4c4dfddd76b55e09cce70f7dc8b82ccf479ee0",
        "ec731b1d6deb415309c9248e9ab951f7753cf433e28a6164ac9ed4024840f828",
        "f327c95a8264d4a1fba51a62a8f9f4018f18efce9786fc3329cae1112fdc6f33",
    }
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


def history_changes(raw: bytes):
    # A blob may be added again under the same name. Keep the commit identity
    # until after checking the exception, including each parent of a merge.
    entries = iter(raw.split(b"\0"))
    commit = b""
    for field in entries:
        if not field:
            continue
        if re.fullmatch(rb"[a-f0-9]{40,64}", field):
            commit = field
            continue
        if not commit or not field.lstrip().startswith(b":"):
            raise ValueError("Unexpected history record")
        _, mode, _, sha, status = field.split()
        name = next(entries)
        if status == b"D":
            continue
        fingerprint = hashlib.sha256(b"\0".join((commit, name, sha))).hexdigest()
        if fingerprint not in REVIEWED_CHANGES:
            yield mode, sha, name


def index_changes():
    for line in git("ls-files", "--stage", "-z").split(b"\0"):
        if line:
            info, name = line.split(b"\t", 1)
            mode, sha, _ = info.split()
            yield mode, sha, name


def check(history: bool = False) -> bool:
    # Read committed/index objects, never local financial files.
    if history:
        if git("rev-parse", "--is-shallow-repository").strip() != b"false":
            raise ValueError("History checks need a full clone")
        # A tag directly targeting a file or tree would escape the commit log.
        refs = git("for-each-ref", "--format=%(objecttype):%(*objecttype)")
        if any(ref not in {b"commit:", b"tag:commit"} for ref in refs.splitlines()):
            return False
        if SECRET.search(git("log", "--all", "--format=%B")):
            return False
        changes = history_changes(
            git(
                "log",
                "--all",
                "--raw",
                "--root",
                "--no-abbrev",
                "--no-renames",
                "-m",
                "--format=%H",
                "-z",
            )
        )
    else:
        changes = index_changes()
    objects = set()
    for mode, sha, name in changes:
        if mode not in {b"100644", b"100755"} or prohibited(
            name.decode(errors="replace")
        ):
            return False
        objects.add(sha)
    with subprocess.Popen(["git", "cat-file", "--batch"], stdin=-1, stdout=-1) as proc:
        assert proc.stdin and proc.stdout
        for sha in objects:
            proc.stdin.write(sha + b"\n")
            proc.stdin.flush()
            _, kind, size = proc.stdout.readline().split()
            content = proc.stdout.read(int(size) + 1)
            if kind != b"blob" or SECRET.search(content):
                proc.stdin.close()
                return False
        proc.stdin.close()
    return proc.returncode == 0


if __name__ == "__main__":
    if not check("--history" in sys.argv):
        sys.exit(
            "Sensitive file or pattern found. Inspect the proposed changes privately."
        )

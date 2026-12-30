"""Prevent commits directly on the main branch."""

import subprocess
import sys


def main() -> int:
    result = subprocess.run(
        ["git", "symbolic-ref", "--quiet", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode not in (0, 1):
        print("Cannot determine the current Git branch.", file=sys.stderr)
        return 1
    if result.stdout.strip() == "refs/heads/main":
        print(
            "Commits on main are not allowed. Switch to a feature branch.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

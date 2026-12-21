"""Require a version increase for staged application changes."""

import re
import subprocess
import sys
import tomllib


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], capture_output=True, check=check)


def read_toml(revision: str) -> dict:
    return tomllib.loads(git("show", revision).stdout.decode("utf-8"))


def version(value: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or not re.fullmatch(
        r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", value
    ):
        raise ValueError("project version must have the form MAJOR.MINOR.PATCH")
    major, minor, patch = (int(part) for part in value.split("."))
    return major, minor, patch


def main() -> int:
    try:
        changed = (
            git("diff", "--cached", "--name-only", "--no-renames", "--diff-filter=ACDMRT", "-z")
            .stdout.decode("utf-8")
            .split("\0")
        )
        app_changed = any(path.startswith("app/") or path == "main.py" for path in changed)
        metadata_changed = any(path in {"pyproject.toml", "uv.lock"} for path in changed)
        if not app_changed and not metadata_changed:
            return 0

        project = read_toml(":pyproject.toml")
        new_text = project["project"]["version"]
        new_version = version(new_text)
        lock = read_toml(":uv.lock")
        matches = [
            package
            for package in lock["package"]
            if package.get("name") == project["project"]["name"]
            and package.get("source", {}).get("virtual") == "."
        ]
        if len(matches) != 1 or matches[0].get("version") != new_text:
            raise ValueError(
                "staged uv.lock project version must match staged pyproject.toml; run uv lock and stage both files"
            )

        head = git("rev-parse", "--verify", "HEAD", check=False)
        if head.returncode == 0:
            old_version = version(read_toml("HEAD:pyproject.toml")["project"]["version"])
            if new_version < old_version or (app_changed and new_version == old_version):
                raise ValueError(
                    "staged app changes require a project version greater than HEAD; update pyproject.toml, run uv lock, and stage both files"
                )
        return 0
    except (
        KeyError,
        TypeError,
        ValueError,
        tomllib.TOMLDecodeError,
        subprocess.CalledProcessError,
    ) as exc:
        print(f"Version check failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

"""Exercise the version hook against a real Git index."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_version.py"


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "core.fsmonitor=false", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )

    git("init")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "example.py").write_text("value = 1\n")
    write_version(tmp_path, "0.1.0")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "baseline")
    return tmp_path


def write_version(repo: Path, number: str, lock_number: str | None = None) -> None:
    (repo / "pyproject.toml").write_text(f'[project]\nname = "ledgerlens"\nversion = "{number}"\n')
    (repo / "uv.lock").write_text(
        f'[[package]]\nname = "ledgerlens"\nversion = "{lock_number or number}"\nsource = {{ virtual = "." }}\n'
    )


def stage(repo: Path, *paths: str) -> None:
    subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "add", *paths],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def check(repo: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.update(
        {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "core.fsmonitor",
            "GIT_CONFIG_VALUE_0": "false",
        }
    )
    return subprocess.run(
        [sys.executable, str(SCRIPT)], cwd=repo, env=env, capture_output=True, text=True
    )


def test_app_change_requires_staged_increase_and_matching_lock(repository: Path) -> None:
    (repository / "app" / "example.py").write_text("value = 2\n")
    stage(repository, "app/example.py")
    assert check(repository).returncode == 1

    write_version(repository, "0.1.1")
    assert check(repository).returncode == 1  # Unstaged metadata does not count.
    stage(repository, "pyproject.toml")
    assert "uv.lock" in check(repository).stderr
    stage(repository, "uv.lock")
    assert check(repository).returncode == 0


def test_rejects_decrease_and_allows_non_app_changes(repository: Path) -> None:
    (repository / "notes.md").write_text("Notes\n")
    stage(repository, "notes.md")
    assert check(repository).returncode == 0
    write_version(repository, "0.0.9")
    stage(repository, "pyproject.toml", "uv.lock")
    assert check(repository).returncode == 1


def test_staged_deletion_requires_version_bump(repository: Path) -> None:
    (repository / "app" / "example.py").unlink()
    stage(repository, "app/example.py")
    assert check(repository).returncode == 1

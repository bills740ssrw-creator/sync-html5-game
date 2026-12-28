"""Tests that the repository `.gitignore` keeps generated artifacts out of git.

Audit finding M6: pytest writes its per-run temp directory
(`pytest-of-<user>/`) into the repository root, and it was not ignored, so a
plain `git add -A` could commit generated artifacts (AGENTS.md §4 forbids it).
"""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def _gitignore_patterns() -> set[str]:
    lines = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    return {line.strip() for line in lines if line.strip() and not line.startswith("#")}


def test_pytest_temp_directories_are_ignored() -> None:
    patterns = _gitignore_patterns()
    assert "pytest-of-*/" in patterns, "pytest's temp directory must never be committable"


def test_env_venv_and_node_artifacts_are_ignored() -> None:
    patterns = _gitignore_patterns()
    for pattern in (".env", ".venv/", "node_modules/", "var/"):
        assert pattern in patterns, f"{pattern} must be ignored"

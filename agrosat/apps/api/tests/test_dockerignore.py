"""Tests that the repository `.dockerignore` protects build contexts.

Audit finding H2: the repository had no `.dockerignore`, so every Docker build
sent the whole tree — including `.env`, `.venv` and `node_modules` — to the
Docker daemon. These tests pin the two properties that matter without needing
a Docker installation.
"""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
CHECKER_PATH = REPO_ROOT / "infrastructure" / "docker" / "dockerignore_check.py"


def _load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("dockerignore_check", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def checker() -> ModuleType:
    return _load_checker()


def test_dockerignore_exists_at_repository_root() -> None:
    assert (REPO_ROOT / ".dockerignore").is_file()


def test_secrets_and_local_artifacts_are_excluded(checker: ModuleType) -> None:
    patterns = checker.load_patterns()
    for path in checker.MUST_EXCLUDE:
        assert checker.is_excluded(path, patterns), f"{path} must not enter a build context"


def test_dockerfile_build_inputs_are_included(checker: ModuleType) -> None:
    patterns = checker.load_patterns()
    for path in checker.MUST_INCLUDE:
        assert not checker.is_excluded(path, patterns), f"{path} is required by the image build"


def test_checker_script_exits_successfully(checker: ModuleType) -> None:
    assert checker.main() == 0

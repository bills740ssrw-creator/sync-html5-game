"""Verify that the repository `.dockerignore` keeps secrets and local artifacts
out of Docker build contexts.

Docker is not required to run this: it re-implements the subset of
`.dockerignore` matching used by our file (patterns, `**` wildcards, directory
patterns and `!` negations) and asserts the two properties that matter:

1. **Secrets and local dev files are excluded** — `.env*`, virtualenvs,
   `node_modules`, build caches, VCS metadata and key material.
2. **Build inputs are still included** — the API/web Dockerfiles copy specific
   paths; excluding one of them would break the image build.

Run directly for a human-readable report:

    python infrastructure/docker/dockerignore_check.py
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKERIGNORE = REPO_ROOT / ".dockerignore"

# Paths that must never reach a build context.
MUST_EXCLUDE = (
    ".env",
    ".env.local",
    ".env.production",
    ".venv/pyvenv.cfg",
    "node_modules/typescript/package.json",
    "apps/web/node_modules/next/package.json",
    "apps/web/.next/BUILD_ID",
    ".git/config",
    "packages/api_client/node_modules/.bin/tsc",
    "server.key",
    "credentials.json",
    "local.sqlite3",
)

# Paths the Dockerfiles copy — excluding any of them breaks the image build.
MUST_INCLUDE = (
    "pyproject.toml",
    "README.md",
    "apps/api/app/main.py",
    "apps/api/migrations/env.py",
    "workers/README.md",
    "packages/shared_types/geo.py",
    "packages/crop_catalogue/catalogue.py",
    "packages/api_client/package.json",
    "apps/web/package.json",
    "apps/web/next.config.ts",
    "apps/web/src/app/layout.tsx",
    "apps/web/public/icons/icon-192.png",
    "pnpm-lock.yaml",
    "pnpm-workspace.yaml",
)


def _pattern_to_regex(pattern: str) -> re.Pattern[str]:
    """Translate one dockerignore pattern into a regex over POSIX paths."""
    anchored = pattern.startswith("/")
    body = pattern.lstrip("/").rstrip("/")

    parts: list[str] = []
    index = 0
    while index < len(body):
        char = body[index]
        if body.startswith("**/", index):
            parts.append("(?:.*/)?")
            index += 3
        elif body.startswith("/**", index):
            parts.append("(?:/.*)?")
            index += 3
        elif char == "*":
            parts.append("[^/]*")
            index += 1
        elif char == "?":
            parts.append("[^/]")
            index += 1
        else:
            parts.append(re.escape(char))
            index += 1

    regex = "".join(parts)
    # Unanchored patterns match the basename at any depth.
    regex = "^" + regex if anchored else "^(?:.*/)?" + regex
    # A matched path may be a directory: everything below it is excluded too.
    regex += "(?:/.*)?"
    return re.compile(regex + "$")


def load_patterns(path: Path = DOCKERIGNORE) -> list[str]:
    """Return the effective ignore patterns, honouring `!` negations."""
    patterns: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        patterns.append(line)
    return patterns


def is_excluded(relative_path: str, patterns: list[str]) -> bool:
    """Return True when `relative_path` would be excluded from the context."""
    excluded = False
    for pattern in patterns:
        negate = pattern.startswith("!")
        effective = pattern[1:] if negate else pattern
        if _pattern_to_regex(effective).match(relative_path):
            excluded = not negate
    return excluded


def main() -> int:
    patterns = load_patterns()
    failures: list[str] = []

    for path in MUST_EXCLUDE:
        if not is_excluded(path, patterns):
            failures.append(f"MUST be excluded but is not: {path}")

    for path in MUST_INCLUDE:
        if is_excluded(path, patterns):
            failures.append(f"MUST be included but is excluded: {path}")

    print(f".dockerignore: {DOCKERIGNORE}")
    print(f"patterns: {len(patterns)}")
    print(f"checked: {len(MUST_EXCLUDE)} must-exclude, {len(MUST_INCLUDE)} must-include paths")
    if failures:
        print("\nFAILURES:")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("OK: secrets/local artifacts excluded, build inputs included")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Vercel FastAPI entrypoint for the AgroSat API.

Vercel's Python runtime loads the top-level ``app`` ASGI object from this file
when the project root is the ``agrosat/`` directory. The monorepo keeps the
application, workers and shared packages in sibling folders, so their roots
are added to ``sys.path`` before importing the FastAPI app.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
for _extra in ("apps/api", "workers", "packages"):
    _path = str(_ROOT / _extra)
    if _path not in sys.path:
        sys.path.insert(0, _path)

from app.main import app  # noqa: E402

__all__ = ["app"]

"""Domain service layer.

Business logic lives here, deliberately free of FastAPI/HTTP types so the same
services can be reused by background workers (modular monolith). Boundary
rules are documented in AGENTS.md and docs/ARCHITECTURE.md.
"""

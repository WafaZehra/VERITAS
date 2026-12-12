"""Stage 3: SQLite storage with append-only version history."""

from .db import make_engine
from .repository import Repository, VersionConflictError

__all__ = ["Repository", "VersionConflictError", "make_engine"]

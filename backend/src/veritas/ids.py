"""Opaque, prefixed ids such as ``req_3f9a1c2b7d4e``.

The prefix says what kind of thing an id points at, which keeps graph edges (that only store
ids) readable when you are debugging.
"""

from __future__ import annotations

import uuid


def new_id(prefix: str) -> str:
    """Create a new id like ``"req_3f9a1c2b7d4e"`` (12 random hex characters)."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def id_kind(node_id: str) -> str:
    """Return the prefix of an id, e.g. ``"req"`` for ``"req_3f9a1c2b7d4e"``."""
    return node_id.split("_", 1)[0]

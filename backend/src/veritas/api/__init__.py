"""Stage 6: HTTP API that the web frontend talks to."""

from .app import create_app

__all__ = ["create_app"]

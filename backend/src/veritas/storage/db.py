"""Engine and table definitions.

Every domain model is stored as a JSON ``payload`` (its exact ``model_dump``) next to a few
plain columns we need to query by. That keeps the database and the Pydantic models from
drifting apart: what comes out is validated by the same models that went in.

``requirements`` and ``fragments`` use ``(id, version)`` as the primary key. Rows are only ever
inserted. On SQLite, triggers also make UPDATE and DELETE fail, so append-only history is
enforced by the database itself and not just by convention.
"""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import (
    JSON,
    ForeignKey,
    Integer,
    String,
    create_engine,
    event,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.pool import StaticPool

DEFAULT_URL = "sqlite:///veritas.db"


class Base(DeclarativeBase):
    pass


class ProjectRow(Base):
    __tablename__ = "projects"
    project_id: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class DocumentRow(Base):
    __tablename__ = "source_documents"
    document_id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.project_id"), index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class SegmentRow(Base):
    __tablename__ = "transcript_segments"
    segment_id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("source_documents.document_id"), index=True)
    index: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class SpanRow(Base):
    __tablename__ = "evidence_spans"
    span_id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("source_documents.document_id"), index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class RequirementRow(Base):
    __tablename__ = "requirements"
    requirement_id: Mapped[str] = mapped_column(String, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.project_id"), index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class FragmentRow(Base):
    __tablename__ = "fragments"
    fragment_id: Mapped[str] = mapped_column(String, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.project_id"), index=True)
    kind: Mapped[str] = mapped_column(String, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


_APPEND_ONLY_TABLES = ("requirements", "fragments")


def _install_sqlite_guards(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _record):  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


def _create_append_only_triggers(engine: Engine) -> None:
    with engine.begin() as conn:
        for table in _APPEND_ONLY_TABLES:
            for action in ("UPDATE", "DELETE"):
                conn.execute(
                    text(
                        f"CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()} "
                        f"BEFORE {action} ON {table} "
                        f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
                    )
                )


def make_engine(url: str | None = None, *, create: bool = True) -> Engine:
    """Create an engine (default ``VERITAS_DB_URL`` or ``sqlite:///veritas.db``).

    With ``create=True`` the tables and append-only triggers are created if missing.
    ``sqlite://`` (in memory) is supported for tests.
    """
    url = url or os.environ.get("VERITAS_DB_URL", DEFAULT_URL)
    kwargs: dict[str, Any] = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}  # FastAPI uses worker threads
        if url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool  # one shared in-memory database
    engine = create_engine(url, **kwargs)
    if engine.dialect.name == "sqlite":
        _install_sqlite_guards(engine)
    if create:
        Base.metadata.create_all(engine)
        if engine.dialect.name == "sqlite":
            _create_append_only_triggers(engine)
    return engine

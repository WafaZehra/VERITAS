"""Repository: the only code that talks to the database.

Versioned records (requirements, fragments) are insert-only. ``add_requirement`` accepts
version 1 for a new id, or exactly latest + 1 for an existing id; anything else raises
``VersionConflictError``. There is deliberately no update or delete method.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from veritas.domain.models import (
    ArtifactFragment,
    EvidenceSpan,
    Project,
    Requirement,
    SourceDocument,
    TranscriptSegment,
)

from .db import (
    DocumentRow,
    FragmentRow,
    ProjectRow,
    RequirementRow,
    SegmentRow,
    SpanRow,
)


class VersionConflictError(Exception):
    """Raised when a new version is not exactly one above the stored latest."""


def _dump(model) -> dict:  # type: ignore[no-untyped-def]
    return model.model_dump(mode="json")


class Repository:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # ------------------------------------------------------------------ projects
    def add_project(self, project: Project) -> Project:
        with Session(self.engine) as s, s.begin():
            s.add(ProjectRow(project_id=project.project_id, payload=_dump(project)))
        return project

    def get_project(self, project_id: str) -> Project | None:
        with Session(self.engine) as s:
            row = s.get(ProjectRow, project_id)
            return Project.model_validate(row.payload) if row else None

    def list_projects(self) -> list[Project]:
        with Session(self.engine) as s:
            return [Project.model_validate(r.payload) for r in s.scalars(select(ProjectRow))]

    # ------------------------------------------------------------------ documents
    def add_document(
        self, document: SourceDocument, segments: Sequence[TranscriptSegment] = ()
    ) -> SourceDocument:
        """Save a document and its transcript segments in one transaction."""
        with Session(self.engine) as s, s.begin():
            s.add(
                DocumentRow(
                    document_id=document.document_id,
                    project_id=document.project_id,
                    payload=_dump(document),
                )
            )
            s.flush()
            for seg in segments:
                s.add(
                    SegmentRow(
                        segment_id=seg.segment_id,
                        document_id=seg.document_id,
                        index=seg.index,
                        payload=_dump(seg),
                    )
                )
        return document

    def get_document(self, document_id: str) -> SourceDocument | None:
        with Session(self.engine) as s:
            row = s.get(DocumentRow, document_id)
            return SourceDocument.model_validate(row.payload) if row else None

    def list_documents(self, project_id: str) -> list[SourceDocument]:
        with Session(self.engine) as s:
            rows = s.scalars(select(DocumentRow).where(DocumentRow.project_id == project_id))
            return [SourceDocument.model_validate(r.payload) for r in rows]

    def list_segments(self, document_id: str) -> list[TranscriptSegment]:
        with Session(self.engine) as s:
            rows = s.scalars(
                select(SegmentRow)
                .where(SegmentRow.document_id == document_id)
                .order_by(SegmentRow.index)
            )
            return [TranscriptSegment.model_validate(r.payload) for r in rows]

    # ------------------------------------------------------------------ evidence spans
    def add_spans(self, spans: Iterable[EvidenceSpan]) -> None:
        with Session(self.engine) as s, s.begin():
            self._insert_spans(s, spans)

    @staticmethod
    def _insert_spans(s: Session, spans: Iterable[EvidenceSpan]) -> None:
        for sp in spans:
            s.add(SpanRow(span_id=sp.span_id, document_id=sp.document_id, payload=_dump(sp)))

    def get_spans(self, span_ids: Sequence[str]) -> list[EvidenceSpan]:
        """Spans in the order of ``span_ids`` (unknown ids are skipped)."""
        if not span_ids:
            return []
        with Session(self.engine) as s:
            rows = s.scalars(select(SpanRow).where(SpanRow.span_id.in_(span_ids)))
            by_id = {r.span_id: EvidenceSpan.model_validate(r.payload) for r in rows}
        return [by_id[i] for i in span_ids if i in by_id]

    def list_spans(self, document_id: str) -> list[EvidenceSpan]:
        with Session(self.engine) as s:
            rows = s.scalars(select(SpanRow).where(SpanRow.document_id == document_id))
            return [EvidenceSpan.model_validate(r.payload) for r in rows]

    # ------------------------------------------------------------------ requirements
    def add_requirement(self, req: Requirement) -> Requirement:
        with Session(self.engine) as s, s.begin():
            self._insert_requirement(s, req)
        return req

    def add_extraction(
        self, spans: Iterable[EvidenceSpan], requirements: Iterable[Requirement]
    ) -> None:
        """Save evidence spans and requirements together; all or nothing (used by Stage 5)."""
        with Session(self.engine) as s, s.begin():
            self._insert_spans(s, spans)
            s.flush()
            for req in requirements:
                self._insert_requirement(s, req)

    @staticmethod
    def _insert_requirement(s: Session, req: Requirement) -> None:
        latest = s.scalar(
            select(func.max(RequirementRow.version)).where(
                RequirementRow.requirement_id == req.requirement_id
            )
        )
        expected = (latest or 0) + 1
        if req.version != expected:
            raise VersionConflictError(
                f"{req.requirement_id}: expected version {expected}, got {req.version}"
            )
        s.add(
            RequirementRow(
                requirement_id=req.requirement_id,
                version=req.version,
                project_id=req.project_id,
                payload=_dump(req),
            )
        )

    def get_requirement(
        self, requirement_id: str, version: int | None = None
    ) -> Requirement | None:
        """One version, or the latest when ``version`` is omitted."""
        with Session(self.engine) as s:
            q = select(RequirementRow).where(RequirementRow.requirement_id == requirement_id)
            q = q.where(RequirementRow.version == version) if version else q.order_by(
                RequirementRow.version.desc()
            )
            row = s.scalars(q).first()
            return Requirement.model_validate(row.payload) if row else None

    def list_requirement_versions(self, requirement_id: str) -> list[Requirement]:
        with Session(self.engine) as s:
            rows = s.scalars(
                select(RequirementRow)
                .where(RequirementRow.requirement_id == requirement_id)
                .order_by(RequirementRow.version)
            )
            return [Requirement.model_validate(r.payload) for r in rows]

    def list_latest_requirements(self, project_id: str) -> list[Requirement]:
        with Session(self.engine) as s:
            newest = (
                select(
                    RequirementRow.requirement_id,
                    func.max(RequirementRow.version).label("v"),
                )
                .where(RequirementRow.project_id == project_id)
                .group_by(RequirementRow.requirement_id)
                .subquery()
            )
            rows = s.scalars(
                select(RequirementRow).join(
                    newest,
                    (RequirementRow.requirement_id == newest.c.requirement_id)
                    & (RequirementRow.version == newest.c.v),
                )
            )
            return [Requirement.model_validate(r.payload) for r in rows]

    def current_versions(self, project_id: str) -> dict[str, int]:
        """``{requirement_id: latest_version}``; the input ``stale_refs`` expects."""
        with Session(self.engine) as s:
            rows = s.execute(
                select(RequirementRow.requirement_id, func.max(RequirementRow.version))
                .where(RequirementRow.project_id == project_id)
                .group_by(RequirementRow.requirement_id)
            )
            return {rid: v for rid, v in rows}

    # ------------------------------------------------------------------ fragments
    def add_fragment(self, frag: ArtifactFragment) -> ArtifactFragment:
        with Session(self.engine) as s, s.begin():
            latest = s.scalar(
                select(func.max(FragmentRow.version)).where(
                    FragmentRow.fragment_id == frag.fragment_id
                )
            )
            expected = (latest or 0) + 1
            if frag.version != expected:
                raise VersionConflictError(
                    f"{frag.fragment_id}: expected version {expected}, got {frag.version}"
                )
            s.add(
                FragmentRow(
                    fragment_id=frag.fragment_id,
                    version=frag.version,
                    project_id=frag.project_id,
                    kind=str(frag.kind),
                    payload=_dump(frag),
                )
            )
        return frag

    def get_fragment(self, fragment_id: str, version: int | None = None) -> ArtifactFragment | None:
        with Session(self.engine) as s:
            q = select(FragmentRow).where(FragmentRow.fragment_id == fragment_id)
            q = q.where(FragmentRow.version == version) if version else q.order_by(
                FragmentRow.version.desc()
            )
            row = s.scalars(q).first()
            return ArtifactFragment.model_validate(row.payload) if row else None

    def list_fragment_versions(self, fragment_id: str) -> list[ArtifactFragment]:
        with Session(self.engine) as s:
            rows = s.scalars(
                select(FragmentRow)
                .where(FragmentRow.fragment_id == fragment_id)
                .order_by(FragmentRow.version)
            )
            return [ArtifactFragment.model_validate(r.payload) for r in rows]

    def list_latest_fragments(
        self, project_id: str, kind: str | None = None
    ) -> list[ArtifactFragment]:
        with Session(self.engine) as s:
            newest = (
                select(FragmentRow.fragment_id, func.max(FragmentRow.version).label("v"))
                .where(FragmentRow.project_id == project_id)
                .group_by(FragmentRow.fragment_id)
                .subquery()
            )
            q = select(FragmentRow).join(
                newest,
                (FragmentRow.fragment_id == newest.c.fragment_id)
                & (FragmentRow.version == newest.c.v),
            )
            if kind:
                q = q.where(FragmentRow.kind == str(kind))
            return [ArtifactFragment.model_validate(r.payload) for r in s.scalars(q)]

    def stale_fragments(self, project_id: str) -> list[ArtifactFragment]:
        """Latest fragments built from a requirement version that has since been superseded."""
        current = self.current_versions(project_id)
        return [f for f in self.list_latest_fragments(project_id) if f.stale_refs(current)]

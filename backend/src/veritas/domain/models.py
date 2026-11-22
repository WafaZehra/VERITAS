"""Domain models: the typed, versioned vocabulary every module speaks.

Rules baked in here (see docs/architecture.md):

* Every model is frozen. To "change" a versioned record, call ``next_version``.
* Evidence offsets always point into ``SourceDocument.text``.
* A fragment records the exact requirement versions it was built from, so staleness is a
  simple version comparison.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from veritas.ids import new_id

from .enums import (
    AmbiguityKind,
    ArtifactKind,
    DocumentKind,
    Priority,
    RequirementType,
    ReviewStatus,
)
from .evidence import locate_quote


def utcnow() -> datetime:
    return datetime.now(UTC)


class DomainModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class VersionedModel(DomainModel):
    """A record whose history is append-only: version N is never edited, only superseded."""

    version: int = Field(default=1, ge=1)
    created_by: str = "system"
    created_at: datetime = Field(default_factory=utcnow)
    change_note: str = ""

    def next_version(self, *, created_by: str, change_note: str = "", **changes: Any) -> Self:
        """Return a new, validated instance one version higher, with ``changes`` applied."""
        data = self.model_dump()
        data.update(changes)
        data.update(
            version=self.version + 1,
            created_by=created_by,
            change_note=change_note,
            created_at=utcnow(),
        )
        return type(self).model_validate(data)


# --------------------------------------------------------------------------- projects & sources


class Project(DomainModel):
    project_id: str = Field(default_factory=lambda: new_id("proj"))
    name: str = Field(min_length=1)
    description: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class SourceDocument(DomainModel):
    """A meeting transcript or text document. ``text`` is canonical: all offsets point into it."""

    document_id: str = Field(default_factory=lambda: new_id("doc"))
    project_id: str
    kind: DocumentKind
    title: str = Field(min_length=1)
    text: str
    audio_uri: str | None = None  # original recording, when there is one
    created_at: datetime = Field(default_factory=utcnow)
    meta: dict[str, Any] = Field(default_factory=dict)


class TranscriptSegment(DomainModel):
    """One speaker turn. ``char_start``/``char_end`` locate ``text`` inside the document text."""

    segment_id: str = Field(default_factory=lambda: new_id("seg"))
    document_id: str
    index: int = Field(ge=0)
    speaker: str
    text: str
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)

    @model_validator(mode="after")
    def _check_ranges(self) -> Self:
        if self.char_end <= self.char_start:
            raise ValueError("char_end must be greater than char_start")
        if self.start_ms is not None and self.end_ms is not None and self.end_ms < self.start_ms:
            raise ValueError("end_ms must not be before start_ms")
        return self


class EvidenceSpan(DomainModel):
    """An exact stretch of a source document that supports a requirement."""

    span_id: str = Field(default_factory=lambda: new_id("span"))
    document_id: str
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    quote: str

    @model_validator(mode="after")
    def _check_span(self) -> Self:
        if self.char_end <= self.char_start:
            raise ValueError("char_end must be greater than char_start")
        if len(self.quote) != self.char_end - self.char_start:
            raise ValueError("quote length must equal char_end - char_start")
        return self

    def matches(self, document_text: str) -> bool:
        """True if the document still contains exactly this quote at these offsets."""
        return document_text[self.char_start : self.char_end] == self.quote

    @classmethod
    def from_quote(cls, document: SourceDocument, quote: str) -> Self | None:
        """Build a span by locating ``quote`` in the document; ``None`` if it isn't there."""
        location = locate_quote(document.text, quote)
        if location is None:
            return None
        start, end = location
        return cls(
            document_id=document.document_id,
            char_start=start,
            char_end=end,
            quote=document.text[start:end],
        )


# --------------------------------------------------------------------------- requirements


class AmbiguityFlag(DomainModel):
    kind: AmbiguityKind
    description: str


class RequirementRef(DomainModel):
    """Points at one exact version of a requirement."""

    requirement_id: str
    version: int = Field(ge=1)


class Requirement(VersionedModel):
    """One immutable version of a requirement."""

    requirement_id: str = Field(default_factory=lambda: new_id("req"))
    project_id: str
    kind: RequirementType
    statement: str = Field(min_length=1)
    priority: Priority | None = None
    status: ReviewStatus = ReviewStatus.PROPOSED
    evidence_span_ids: list[str] = Field(default_factory=list)
    ambiguities: list[AmbiguityFlag] = Field(default_factory=list)

    @property
    def ref(self) -> RequirementRef:
        return RequirementRef(requirement_id=self.requirement_id, version=self.version)


# --------------------------------------------------------------------------- artifacts


class ArtifactFragment(VersionedModel):
    """One immutable version of a piece of a generated artifact (a story, a section, a task)."""

    fragment_id: str = Field(default_factory=lambda: new_id("frag"))
    project_id: str
    kind: ArtifactKind
    title: str = Field(min_length=1)
    content: str
    # The exact requirement versions this fragment was generated from. If a requirement has
    # moved past the version recorded here, the fragment is stale.
    requirement_refs: list[RequirementRef] = Field(default_factory=list)
    # Meeting notes derive from transcripts rather than requirements.
    document_ids: list[str] = Field(default_factory=list)
    status: ReviewStatus = ReviewStatus.PROPOSED
    meta: dict[str, Any] = Field(default_factory=dict)

    def stale_refs(self, current_versions: Mapping[str, int]) -> list[RequirementRef]:
        """Refs to requirement versions that have since been superseded."""
        return [
            ref
            for ref in self.requirement_refs
            if current_versions.get(ref.requirement_id, ref.version) > ref.version
        ]

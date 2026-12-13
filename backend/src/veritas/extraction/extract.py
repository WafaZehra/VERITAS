"""Requirement extraction with mechanical evidence checking.

The model proposes requirements and the quotes that support them. We never trust a quote: each one
is located in the document by code (``EvidenceSpan.from_quote``). A requirement with no verifiable
quote is rejected and reported, never saved.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, TypeVar

from veritas.domain.enums import AmbiguityKind, Priority, RequirementType
from veritas.domain.models import AmbiguityFlag, EvidenceSpan, Requirement, SourceDocument

from .llm import LLMClient, LLMError
from .prompts import REQUIREMENTS_SYSTEM, transcript_prompt

log = logging.getLogger(__name__)

E = TypeVar("E", bound=StrEnum)


@dataclass(frozen=True)
class RejectedItem:
    statement: str
    quotes: list[str]
    reason: str


@dataclass(frozen=True)
class ExtractionResult:
    requirements: list[Requirement]
    spans: list[EvidenceSpan]
    rejected: list[RejectedItem]


def _enum_or_none(enum_cls: type[E], value: Any) -> E | None:
    if not isinstance(value, str):
        return None
    try:
        return enum_cls(value.strip().lower().replace(" ", "_").replace("-", "_"))
    except ValueError:
        return None


def _quotes_of(item: dict[str, Any]) -> list[str]:
    raw = item.get("quotes", item.get("quote"))
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    return [q for q in raw if isinstance(q, str) and q.strip()]


def _flags_of(item: dict[str, Any]) -> list[AmbiguityFlag]:
    flags: list[AmbiguityFlag] = []
    raw = item.get("ambiguities")
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        kind = _enum_or_none(AmbiguityKind, entry.get("kind"))
        description = entry.get("description")
        if kind and isinstance(description, str) and description.strip():
            flags.append(AmbiguityFlag(kind=kind, description=description.strip()))
    return flags


def extract_requirements(doc: SourceDocument, llm: LLMClient) -> ExtractionResult:
    """Ask the model for requirements, verify every quote, and return what survived."""
    reply = llm.complete_json(REQUIREMENTS_SYSTEM, transcript_prompt(doc.title, doc.text))
    items = reply.get("requirements")
    if not isinstance(items, list):
        raise LLMError('unexpected reply: expected a "requirements" list')

    created_by = f"llm:{getattr(llm, 'name', 'unknown')}"
    requirements: list[Requirement] = []
    spans: list[EvidenceSpan] = []
    rejected: list[RejectedItem] = []
    seen: set[str] = set()

    def reject(statement: str, quotes: list[str], reason: str) -> None:
        log.warning("rejected requirement (%s): %r", reason, statement)
        rejected.append(RejectedItem(statement, quotes, reason))

    for item in items:
        if not isinstance(item, dict):
            continue
        statement = str(item.get("statement") or "").strip()
        quotes = _quotes_of(item)
        if not statement:
            reject("", quotes, "empty statement")
            continue
        kind = _enum_or_none(RequirementType, item.get("kind"))
        if kind is None:
            reject(statement, quotes, f"unknown kind: {item.get('kind')!r}")
            continue
        key = " ".join(statement.lower().split())
        if key in seen:
            continue  # same requirement reported twice
        item_spans: list[EvidenceSpan] = []
        for quote in quotes:
            span = EvidenceSpan.from_quote(doc, quote)
            if span and (span.char_start, span.char_end) not in {
                (s.char_start, s.char_end) for s in item_spans
            }:
                item_spans.append(span)
        if not item_spans:
            reason = "no quotes given" if not quotes else "quote not found in the transcript"
            reject(statement, quotes, reason)
            continue
        seen.add(key)
        requirements.append(
            Requirement(
                project_id=doc.project_id,
                kind=kind,
                statement=statement,
                priority=_enum_or_none(Priority, item.get("priority")),
                evidence_span_ids=[s.span_id for s in item_spans],
                ambiguities=_flags_of(item),
                created_by=created_by,
            )
        )
        spans.extend(item_spans)

    return ExtractionResult(requirements, spans, rejected)

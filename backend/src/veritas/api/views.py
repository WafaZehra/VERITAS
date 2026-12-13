"""Turns stored domain objects into the JSON the frontend shows."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from veritas.domain.models import TranscriptSegment
from veritas.domain.transcript import segments_for_span
from veritas.extraction import RejectedItem
from veritas.storage import Repository


def _seconds(ms: int | None) -> float | None:
    return None if ms is None else round(ms / 1000, 2)


def _segment_view(s: TranscriptSegment) -> dict[str, Any]:
    return {
        "id": s.segment_id,
        "speaker": s.speaker,
        "start": _seconds(s.start_ms),
        "end": _seconds(s.end_ms),
        "text": s.text,
        "char_start": s.char_start,
        "char_end": s.char_end,
    }


def _speakers(segments: Sequence[TranscriptSegment], span: Any) -> list[str]:
    found = segments_for_span(segments, span.char_start, span.char_end)
    return sorted({x.speaker for x in found})


def build_document_view(
    repo: Repository, document_id: str, rejected: Sequence[RejectedItem] = ()
) -> dict[str, Any] | None:
    """Everything the UI needs for one meeting: transcript, requirements with evidence, notes."""
    doc = repo.get_document(document_id)
    if doc is None:
        return None
    segments = repo.list_segments(document_id)
    spans = {s.span_id: s for s in repo.list_spans(document_id)}

    requirements = []
    for req in repo.list_latest_requirements(doc.project_id):
        evidence = [spans[i] for i in req.evidence_span_ids if i in spans]
        if not evidence:
            continue  # belongs to another document of the same project
        requirements.append(
            {
                "id": req.requirement_id,
                "version": req.version,
                "kind": str(req.kind),
                "statement": req.statement,
                "priority": str(req.priority) if req.priority else None,
                "status": str(req.status),
                "ambiguities": [
                    {"kind": str(a.kind), "description": a.description} for a in req.ambiguities
                ],
                "evidence": [
                    {
                        "span_id": sp.span_id,
                        "char_start": sp.char_start,
                        "char_end": sp.char_end,
                        "quote": sp.quote,
                        "speakers": _speakers(segments, sp),
                    }
                    for sp in evidence
                ],
            }
        )

    notes = None
    for frag in repo.list_latest_fragments(doc.project_id, "meeting_notes"):
        if document_id in frag.document_ids:
            notes = {**frag.meta, "markdown": frag.content}
            break

    return {
        "document_id": doc.document_id,
        "project_id": doc.project_id,
        "title": doc.title,
        "text": doc.text,
        "has_audio": doc.audio_uri is not None,
        "segments": [_segment_view(s) for s in segments],
        "requirements": requirements,
        "notes": notes,
        "rejected": [
            {"statement": r.statement, "quotes": r.quotes, "reason": r.reason} for r in rejected
        ],
        "analysis_error": None,
    }

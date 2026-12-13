"""Run extraction and notes on one stored document and save the results."""

from __future__ import annotations

from dataclasses import dataclass

from veritas.domain.models import ArtifactFragment, EvidenceSpan, Requirement, SourceDocument
from veritas.storage import Repository

from .extract import RejectedItem, extract_requirements
from .llm import LLMClient
from .notes import generate_notes


@dataclass(frozen=True)
class ProcessingResult:
    document: SourceDocument
    requirements: list[Requirement]
    spans: list[EvidenceSpan]
    rejected: list[RejectedItem]
    notes: ArtifactFragment


def process_document(repo: Repository, llm: LLMClient, doc: SourceDocument) -> ProcessingResult:
    """Extract requirements and notes, then save everything.

    Both model calls happen before anything is written, so a failed call saves nothing. Running
    this twice on the same document creates a second set of requirements (new ids).
    """
    extraction = extract_requirements(doc, llm)
    notes = generate_notes(doc, llm)
    repo.add_extraction(extraction.spans, extraction.requirements)
    repo.add_fragment(notes)
    return ProcessingResult(
        document=doc,
        requirements=extraction.requirements,
        spans=extraction.spans,
        rejected=extraction.rejected,
        notes=notes,
    )

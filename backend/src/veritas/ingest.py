"""Turn a recording or typed text into a stored SourceDocument plus transcript segments.

Both entry points end in the same place: speaker turns -> ``build_transcript`` (canonical text
and character offsets) -> ``Repository.add_document``. Stage 5 extraction starts from here.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from veritas.domain.enums import DocumentKind
from veritas.domain.models import SourceDocument, TranscriptSegment
from veritas.domain.transcript import Turn, build_transcript
from veritas.ids import new_id
from veritas.storage import Repository
from veritas.stt.base import SpeechToText

_SPEAKER_LINE = re.compile(r"^\s*([^:\n]{1,40}):\s*(.*)$")


def turns_from_text(text: str, default_speaker: str = "Speaker") -> list[Turn]:
    """Parse ``Name: sentence`` lines into turns.

    A line without a ``Name:`` prefix continues the previous turn; with no previous turn it is
    assigned to ``default_speaker``. Blank lines are ignored.
    """
    turns: list[Turn] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        m = _SPEAKER_LINE.match(raw)
        if m:
            turns.append(Turn(speaker=m.group(1).strip(), text=m.group(2)))
        elif turns:
            last = turns[-1]
            turns[-1] = Turn(last.speaker, f"{last.text} {raw.strip()}")
        else:
            turns.append(Turn(speaker=default_speaker, text=raw.strip()))
    return turns


def ingest_turns(
    repo: Repository,
    project_id: str,
    title: str,
    turns: Sequence[Turn],
    *,
    audio_uri: str | None = None,
) -> tuple[SourceDocument, list[TranscriptSegment]]:
    document_id = new_id("doc")
    text, segments = build_transcript(document_id, turns)
    if not segments:
        raise ValueError("nothing to ingest: the transcript is empty")
    doc = SourceDocument(
        document_id=document_id,
        project_id=project_id,
        kind=DocumentKind.MEETING_TRANSCRIPT,
        title=title,
        text=text,
        audio_uri=audio_uri,
    )
    repo.add_document(doc, segments)
    return doc, segments


def ingest_audio(
    repo: Repository,
    stt: SpeechToText,
    project_id: str,
    title: str,
    audio_path: str,
) -> tuple[SourceDocument, list[TranscriptSegment]]:
    turns = stt.transcribe(audio_path)
    return ingest_turns(repo, project_id, title, turns, audio_uri=audio_path)


def ingest_text(
    repo: Repository, project_id: str, title: str, text: str
) -> tuple[SourceDocument, list[TranscriptSegment]]:
    return ingest_turns(repo, project_id, title, turns_from_text(text))

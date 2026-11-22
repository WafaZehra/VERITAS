"""Turn speaker turns into a canonical document text plus offset-aware segments."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .models import TranscriptSegment


@dataclass(frozen=True)
class Turn:
    """One speaker turn, as produced by speech-to-text (Stage 4)."""

    speaker: str
    text: str
    start_ms: int | None = None
    end_ms: int | None = None


def build_transcript(
    document_id: str, turns: Sequence[Turn]
) -> tuple[str, list[TranscriptSegment]]:
    """Render turns as ``"Speaker: text"`` lines and compute each segment's offsets.

    Returns ``(document_text, segments)``. Turn text is stripped, and turns that end up empty
    are skipped. For every segment, ``document_text[seg.char_start:seg.char_end] == seg.text``.
    """
    parts: list[str] = []
    segments: list[TranscriptSegment] = []
    cursor = 0

    for turn in turns:
        text = turn.text.strip()
        if not text:
            continue
        prefix = f"{turn.speaker}: "
        start = cursor + len(prefix)
        segments.append(
            TranscriptSegment(
                document_id=document_id,
                index=len(segments),
                speaker=turn.speaker,
                text=text,
                start_ms=turn.start_ms,
                end_ms=turn.end_ms,
                char_start=start,
                char_end=start + len(text),
            )
        )
        line = f"{prefix}{text}\n"
        parts.append(line)
        cursor += len(line)

    return "".join(parts), segments


def segments_for_span(
    segments: Sequence[TranscriptSegment], char_start: int, char_end: int
) -> list[TranscriptSegment]:
    """Segments overlapping a character range: who said it, and when (for evidence display)."""
    return [s for s in segments if s.char_start < char_end and s.char_end > char_start]

import pytest
from pydantic import ValidationError

from veritas.domain.enums import DocumentKind
from veritas.domain.models import EvidenceSpan, SourceDocument, TranscriptSegment
from veritas.domain.transcript import Turn, build_transcript, segments_for_span

TURNS = [
    Turn("Sara", "We need login.", 0, 1500),
    Turn("Omar", "Also a monthly report.", 1500, 3200),
]


def test_transcript_text_is_one_line_per_turn():
    text, _ = build_transcript("doc_x", TURNS)
    assert text == "Sara: We need login.\nOmar: Also a monthly report.\n"


def test_offsets_match_segment_text():
    text, segments = build_transcript("doc_x", TURNS)
    assert [s.index for s in segments] == [0, 1]
    assert [s.speaker for s in segments] == ["Sara", "Omar"]
    for seg in segments:
        assert text[seg.char_start : seg.char_end] == seg.text


def test_timestamps_are_carried_through():
    _, segments = build_transcript("doc_x", TURNS)
    assert (segments[1].start_ms, segments[1].end_ms) == (1500, 3200)


def test_empty_turns_are_skipped_and_indexes_stay_contiguous():
    turns = [Turn("Sara", "Hello."), Turn("Omar", "   "), Turn("Sara", "Bye.")]
    _, segments = build_transcript("doc_x", turns)
    assert [s.text for s in segments] == ["Hello.", "Bye."]
    assert [s.index for s in segments] == [0, 1]


def test_turn_text_is_stripped():
    text, segments = build_transcript("doc_x", [Turn("Sara", "  hi there \n")])
    assert segments[0].text == "hi there"
    assert text == "Sara: hi there\n"


def test_no_turns_gives_an_empty_transcript():
    assert build_transcript("doc_x", []) == ("", [])


def test_segment_ranges_are_validated():
    base = {"document_id": "doc_x", "index": 0, "speaker": "Sara", "text": "x"}
    with pytest.raises(ValidationError):
        TranscriptSegment(**base, char_start=5, char_end=5)
    with pytest.raises(ValidationError):
        TranscriptSegment(**base, char_start=0, char_end=1, start_ms=900, end_ms=100)


def test_segments_for_span_finds_who_said_it():
    text, segments = build_transcript("doc_x", TURNS)
    start = text.index("monthly")
    hits = segments_for_span(segments, start, start + len("monthly"))
    assert [s.speaker for s in hits] == ["Omar"]


def test_a_span_touching_a_segment_boundary_does_not_overlap_it():
    _, segments = build_transcript("doc_x", TURNS)
    assert segments_for_span(segments, 0, segments[1].char_start) == [segments[0]]


def test_a_span_across_turns_returns_both_speakers():
    text, segments = build_transcript("doc_x", TURNS)
    assert len(segments_for_span(segments, 0, len(text))) == 2


def test_evidence_can_be_traced_back_to_a_speaker():
    doc = SourceDocument(
        project_id="proj_x", kind=DocumentKind.MEETING_TRANSCRIPT, title="Kickoff", text=""
    )
    text, segments = build_transcript(doc.document_id, TURNS)
    doc = doc.model_copy(update={"text": text})

    span = EvidenceSpan.from_quote(doc, "monthly report")
    assert span is not None
    hits = segments_for_span(segments, span.char_start, span.char_end)
    assert [(s.speaker, s.start_ms) for s in hits] == [("Omar", 1500)]

import pytest

from veritas.domain.models import Project
from veritas.domain.transcript import Turn
from veritas.ingest import ingest_audio, ingest_text, turns_from_text
from veritas.storage import Repository, make_engine


class FakeSTT:
    def transcribe(self, audio_path):
        return [Turn("Sara", "We need login.", 0, 900), Turn("Omar", "And a report.", 1000, 1800)]


@pytest.fixture
def repo():
    return Repository(make_engine("sqlite://"))


@pytest.fixture
def project(repo):
    return repo.add_project(Project(name="Demo"))


def test_turns_from_text_parses_and_continues_lines():
    text = "Sara: We need login.\nIt must use email.\n\nOmar: Agreed."
    turns = turns_from_text(text)
    assert [(t.speaker, t.text) for t in turns] == [
        ("Sara", "We need login. It must use email."),
        ("Omar", "Agreed."),
    ]


def test_turns_from_text_without_speakers():
    turns = turns_from_text("plain notes")
    assert [(t.speaker, t.text) for t in turns] == [("Speaker", "plain notes")]


def test_ingest_audio_stores_document_and_segments(repo, project):
    doc, segs = ingest_audio(repo, FakeSTT(), project.project_id, "Kickoff", "rec.wav")
    assert repo.get_document(doc.document_id) == doc
    assert repo.list_segments(doc.document_id) == segs
    assert doc.audio_uri == "rec.wav"
    assert all(doc.text[s.char_start : s.char_end] == s.text for s in segs)
    assert segs[0].start_ms == 0 and segs[1].end_ms == 1800


def test_ingest_text_and_empty_input(repo, project):
    doc, segs = ingest_text(repo, project.project_id, "Notes", "Sara: Hi there.\nOmar: Hello.")
    assert [s.speaker for s in segs] == ["Sara", "Omar"]
    assert doc.audio_uri is None
    with pytest.raises(ValueError):
        ingest_text(repo, project.project_id, "Empty", "   \n ")

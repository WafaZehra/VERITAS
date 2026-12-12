import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from veritas.domain.models import (
    ArtifactFragment,
    EvidenceSpan,
    Project,
    Requirement,
    SourceDocument,
)
from veritas.domain.transcript import Turn, build_transcript
from veritas.storage import Repository, VersionConflictError, make_engine


@pytest.fixture
def repo():
    return Repository(make_engine("sqlite://"))


@pytest.fixture
def project(repo):
    return repo.add_project(Project(name="Demo"))


def _meeting(repo, project):
    doc_id = "doc_test00000001"
    turns = [Turn("Sara", "We need login with email."), Turn("Omar", "And a monthly report.")]
    text_, segs = build_transcript(doc_id, turns)
    doc = SourceDocument(
        document_id=doc_id,
        project_id=project.project_id,
        kind="meeting_transcript",
        title="Kickoff",
        text=text_,
    )
    repo.add_document(doc, segs)
    return doc, segs


def test_project_round_trip(repo, project):
    assert repo.get_project(project.project_id) == project
    assert repo.get_project("proj_missing") is None
    assert repo.list_projects() == [project]


def test_document_and_segments_round_trip(repo, project):
    doc, segs = _meeting(repo, project)
    assert repo.get_document(doc.document_id) == doc
    assert repo.list_segments(doc.document_id) == segs
    assert [d.document_id for d in repo.list_documents(project.project_id)] == [doc.document_id]


def test_spans_round_trip_keep_order(repo, project):
    doc, _ = _meeting(repo, project)
    a = EvidenceSpan.from_quote(doc, "monthly report")
    b = EvidenceSpan.from_quote(doc, "login with email")
    repo.add_spans([a, b])
    assert repo.get_spans([b.span_id, a.span_id]) == [b, a]
    assert repo.get_spans([]) == []
    assert all(s.matches(doc.text) for s in repo.list_spans(doc.document_id))


def test_requirement_versions_are_kept(repo, project):
    v1 = repo.add_requirement(
        Requirement(project_id=project.project_id, kind="functional", statement="Email login.")
    )
    v2 = repo.add_requirement(v1.next_version(created_by="pm", statement="SSO login."))
    assert repo.get_requirement(v1.requirement_id).version == 2
    assert repo.get_requirement(v1.requirement_id, 1).statement == "Email login."
    assert [r.version for r in repo.list_requirement_versions(v1.requirement_id)] == [1, 2]
    assert repo.list_latest_requirements(project.project_id) == [v2]
    assert repo.current_versions(project.project_id) == {v1.requirement_id: 2}


def test_version_must_be_next(repo, project):
    v1 = repo.add_requirement(
        Requirement(project_id=project.project_id, kind="functional", statement="A.")
    )
    with pytest.raises(VersionConflictError):
        repo.add_requirement(v1)  # version 1 again
    with pytest.raises(VersionConflictError):
        repo.add_requirement(v1.next_version(created_by="pm").next_version(created_by="pm"))


def test_database_refuses_update_and_delete(repo, project):
    v1 = repo.add_requirement(
        Requirement(project_id=project.project_id, kind="functional", statement="A.")
    )
    with pytest.raises(DBAPIError), repo.engine.begin() as conn:
        conn.execute(text("UPDATE requirements SET project_id = 'x'"))
    with pytest.raises(DBAPIError), repo.engine.begin() as conn:
        conn.execute(text("DELETE FROM requirements"))
    assert repo.get_requirement(v1.requirement_id, 1) == v1


def test_extraction_is_all_or_nothing(repo, project):
    doc, _ = _meeting(repo, project)
    span = EvidenceSpan.from_quote(doc, "monthly report")
    good = Requirement(
        project_id=project.project_id,
        kind="functional",
        statement="Monthly report.",
        evidence_span_ids=[span.span_id],
    )
    bad = Requirement(  # version 2 for an id that has no version 1
        project_id=project.project_id, kind="functional", statement="Orphan.", version=2
    )
    with pytest.raises(VersionConflictError):
        repo.add_extraction([span], [good, bad])
    assert repo.list_spans(doc.document_id) == []  # rolled back
    assert repo.list_latest_requirements(project.project_id) == []
    repo.add_extraction([span], [good])
    assert repo.get_requirement(good.requirement_id) == good


def test_fragments_versions_and_staleness(repo, project):
    req = repo.add_requirement(
        Requirement(project_id=project.project_id, kind="functional", statement="Email login.")
    )
    story = repo.add_fragment(
        ArtifactFragment(
            project_id=project.project_id,
            kind="user_story",
            title="Login",
            content="As a user I can log in.",
            requirement_refs=[req.ref],
        )
    )
    assert repo.stale_fragments(project.project_id) == []
    repo.add_requirement(req.next_version(created_by="pm", statement="SSO login."))
    assert repo.stale_fragments(project.project_id) == [story]
    story2 = repo.add_fragment(story.next_version(created_by="pm", requirement_refs=[]))
    assert repo.get_fragment(story.fragment_id).version == 2
    assert repo.get_fragment(story.fragment_id, 1) == story
    assert [f.version for f in repo.list_fragment_versions(story.fragment_id)] == [1, 2]
    assert repo.list_latest_fragments(project.project_id, "user_story") == [story2]
    assert repo.list_latest_fragments(project.project_id, "plan_task") == []


def test_data_survives_reopen(tmp_path):
    url = f"sqlite:///{tmp_path / 'v.db'}"
    p = Repository(make_engine(url)).add_project(Project(name="Persist"))
    assert Repository(make_engine(url)).get_project(p.project_id) == p

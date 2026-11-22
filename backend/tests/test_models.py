import pytest
from pydantic import ValidationError

from veritas.domain.enums import (
    AmbiguityKind,
    ArtifactKind,
    DocumentKind,
    RequirementType,
    ReviewStatus,
)
from veritas.domain.models import (
    AmbiguityFlag,
    ArtifactFragment,
    EvidenceSpan,
    Project,
    Requirement,
    RequirementRef,
    SourceDocument,
)


def make_requirement(**overrides):
    data = {
        "project_id": "proj_x",
        "kind": RequirementType.FUNCTIONAL,
        "statement": "Users can log in with email.",
    }
    data.update(overrides)
    return Requirement(**data)


def make_fragment(*refs, **overrides):
    data = {
        "project_id": "proj_x",
        "kind": ArtifactKind.USER_STORY,
        "title": "Login story",
        "content": "As a user I can log in.",
        "requirement_refs": list(refs),
    }
    data.update(overrides)
    return ArtifactFragment(**data)


# ---------------------------------------------------------------- basics


def test_new_requirement_has_sensible_defaults():
    req = make_requirement()
    assert req.requirement_id.startswith("req_")
    assert req.version == 1
    assert req.status == ReviewStatus.PROPOSED
    assert req.created_by == "system"
    assert req.evidence_span_ids == []


def test_two_requirements_get_different_ids():
    assert make_requirement().requirement_id != make_requirement().requirement_id


def test_plain_strings_become_enum_members():
    req = make_requirement(kind="non_functional")
    assert req.kind == RequirementType.NON_FUNCTIONAL


def test_empty_statement_is_rejected():
    with pytest.raises(ValidationError):
        make_requirement(statement="")


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        make_requirement(colour="red")


def test_project_needs_a_name():
    assert Project(name="Demo").project_id.startswith("proj_")
    with pytest.raises(ValidationError):
        Project(name="")


# ---------------------------------------------------------------- versioning


def test_models_are_frozen():
    req = make_requirement()
    with pytest.raises(ValidationError):
        req.statement = "something else"


def test_next_version_bumps_and_keeps_the_original():
    v1 = make_requirement()
    v2 = v1.next_version(created_by="pm", change_note="added SSO", statement="Log in with SSO.")
    assert (v1.version, v2.version) == (1, 2)
    assert v2.requirement_id == v1.requirement_id
    assert v1.statement == "Users can log in with email."
    assert v2.statement == "Log in with SSO."
    assert v2.created_by == "pm"
    assert v2.change_note == "added SSO"


def test_next_version_chains():
    v3 = make_requirement().next_version(created_by="pm").next_version(created_by="pm")
    assert v3.version == 3


def test_next_version_refreshes_the_timestamp():
    v1 = make_requirement()
    v2 = v1.next_version(created_by="pm")
    assert v2.created_at >= v1.created_at


def test_next_version_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        make_requirement().next_version(created_by="pm", bogus=1)


def test_next_version_still_validates():
    with pytest.raises(ValidationError):
        make_requirement().next_version(created_by="pm", statement="")


def test_requirement_ref_points_at_its_version():
    v2 = make_requirement().next_version(created_by="pm")
    assert v2.ref == RequirementRef(requirement_id=v2.requirement_id, version=2)


# ---------------------------------------------------------------- JSON round trip


def test_requirement_survives_a_json_round_trip():
    req = make_requirement(
        evidence_span_ids=["span_1"],
        ambiguities=[
            AmbiguityFlag(kind=AmbiguityKind.VAGUE_TERM, description="'fast' is not measurable")
        ],
    )
    restored = Requirement.model_validate(req.model_dump(mode="json"))
    assert restored == req


def test_fragment_survives_a_json_round_trip():
    req = make_requirement()
    frag = make_fragment(req.ref, meta={"section": "3.2"}, document_ids=["doc_1"])
    restored = ArtifactFragment.model_validate(frag.model_dump(mode="json"))
    assert restored == frag


# ---------------------------------------------------------------- staleness


def test_fragment_is_stale_once_its_requirement_moves_on():
    req = make_requirement()
    frag = make_fragment(req.ref)
    assert frag.stale_refs({req.requirement_id: 1}) == []
    assert frag.stale_refs({req.requirement_id: 2}) == [req.ref]


def test_staleness_reports_only_the_superseded_refs():
    a, b = make_requirement(), make_requirement()
    frag = make_fragment(a.ref, b.ref)
    current = {a.requirement_id: 3, b.requirement_id: 1}
    assert frag.stale_refs(current) == [a.ref]


def test_unknown_requirements_are_not_treated_as_stale():
    req = make_requirement()
    assert make_fragment(req.ref).stale_refs({}) == []


# ---------------------------------------------------------------- evidence spans


def test_evidence_span_invariants():
    with pytest.raises(ValidationError):
        EvidenceSpan(document_id="doc_x", char_start=5, char_end=5, quote="")
    with pytest.raises(ValidationError):
        EvidenceSpan(document_id="doc_x", char_start=0, char_end=4, quote="abc")


def test_evidence_span_from_quote_uses_the_documents_own_text():
    doc = SourceDocument(
        project_id="proj_x",
        kind=DocumentKind.TEXT,
        title="Notes",
        text="The app must work\noffline.",
    )
    span = EvidenceSpan.from_quote(doc, "must work offline.")
    assert span is not None
    assert span.document_id == doc.document_id
    assert span.quote == "must work\noffline."
    assert span.matches(doc.text)


def test_evidence_span_from_quote_rejects_a_quote_that_is_not_there():
    doc = SourceDocument(
        project_id="proj_x", kind=DocumentKind.TEXT, title="Notes", text="The app must work."
    )
    assert EvidenceSpan.from_quote(doc, "must work online.") is None


def test_evidence_span_stops_matching_if_the_text_changes():
    doc = SourceDocument(
        project_id="proj_x", kind=DocumentKind.TEXT, title="Notes", text="The app must work."
    )
    span = EvidenceSpan.from_quote(doc, "must work")
    assert span.matches("The app must work.")
    assert not span.matches("The app should work.")

import pytest

from veritas.domain.enums import AmbiguityKind, ArtifactKind, Priority, RequirementType
from veritas.domain.models import Project
from veritas.extraction import LLMError, extract_requirements, generate_notes, process_document
from veritas.ingest import ingest_text
from veritas.storage import Repository, make_engine

MEETING = (
    "Sara: What do you need first?\n"
    "Omar: Patients must be able to book online. The system also needs to be fast.\n"
    "Dr. Hina: I need to see my own schedule on my phone.\n"
)


class FakeLLM:
    name = "fake-model"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def complete_json(self, system, user):
        self.prompts.append((system, user))
        return self.replies.pop(0)


@pytest.fixture
def repo():
    return Repository(make_engine("sqlite://"))


@pytest.fixture
def doc(repo):
    project = repo.add_project(Project(name="Clinic"))
    document, _ = ingest_text(repo, project.project_id, "Kickoff", MEETING)
    return document


def _req(statement="The system shall allow online booking.", **kw):
    base = {
        "statement": statement,
        "kind": "functional",
        "priority": "must",
        "quotes": ["Patients must be able to book online."],
        "ambiguities": [],
    }
    base.update(kw)
    return base


def test_good_requirement_is_accepted_with_verified_span(doc):
    result = extract_requirements(doc, FakeLLM({"requirements": [_req()]}))
    assert result.rejected == []
    [req] = result.requirements
    [span] = result.spans
    assert req.kind == RequirementType.FUNCTIONAL
    assert req.priority == Priority.MUST
    assert req.created_by == "llm:fake-model"
    assert req.evidence_span_ids == [span.span_id]
    assert doc.text[span.char_start : span.char_end] == "Patients must be able to book online."
    assert span.matches(doc.text)


def test_invented_quote_is_rejected_and_reported(doc):
    fake = _req("The system shall send SMS.", quotes=["We want SMS reminders every day."])
    result = extract_requirements(doc, FakeLLM({"requirements": [fake, _req()]}))
    assert len(result.requirements) == 1
    [bad] = result.rejected
    assert bad.statement == "The system shall send SMS."
    assert bad.reason == "quote not found in the transcript"
    assert bad.quotes == ["We want SMS reminders every day."]


def test_rewrapped_quote_still_verifies(doc):
    sloppy = _req(quotes=["Patients  must be able\nto book online."])
    result = extract_requirements(doc, FakeLLM({"requirements": [sloppy]}))
    assert len(result.requirements) == 1 and result.rejected == []


def test_requirement_without_quotes_is_rejected(doc):
    result = extract_requirements(doc, FakeLLM({"requirements": [_req(quotes=[])]}))
    assert result.requirements == []
    assert result.rejected[0].reason == "no quotes given"


def test_bad_kind_rejected_bad_priority_becomes_none_and_kind_is_normalised(doc):
    items = [
        _req("A.", kind="wishful"),
        _req("B shall be fast.", kind="Non-Functional", priority="urgent"),
    ]
    result = extract_requirements(doc, FakeLLM({"requirements": items}))
    assert [r.statement for r in result.requirements] == ["B shall be fast."]
    assert result.requirements[0].kind == RequirementType.NON_FUNCTIONAL
    assert result.requirements[0].priority is None
    assert result.rejected[0].reason.startswith("unknown kind")


def test_ambiguity_flags_kept_and_unknown_ones_dropped(doc):
    flags = [
        {"kind": "vague_term", "description": "'fast' has no number"},
        {"kind": "nonsense", "description": "dropped"},
        {"kind": "missing_info", "description": ""},
    ]
    fast = _req("The system shall be fast.", quotes=["The system also needs to be fast."])
    fast["ambiguities"] = flags
    [req] = extract_requirements(doc, FakeLLM({"requirements": [fast]})).requirements
    assert [(a.kind, a.description) for a in req.ambiguities] == [
        (AmbiguityKind.VAGUE_TERM, "'fast' has no number")
    ]


def test_duplicates_merged_and_multiple_quotes_supported(doc):
    two = _req(quotes=["Patients must be able to book online.", "I need to see my own schedule"])
    again = _req("the system shall   allow ONLINE booking.")
    result = extract_requirements(doc, FakeLLM({"requirements": [two, again]}))
    assert len(result.requirements) == 1
    assert len(result.requirements[0].evidence_span_ids) == 2
    assert len(result.spans) == 2


def test_single_quote_key_and_string_quote_accepted(doc):
    item = _req()
    item["quote"] = item.pop("quotes")[0]
    assert len(extract_requirements(doc, FakeLLM({"requirements": [item]})).requirements) == 1


def test_wrong_reply_shape_raises(doc):
    with pytest.raises(LLMError):
        extract_requirements(doc, FakeLLM({"stuff": []}))


def test_prompt_contains_transcript_in_data_tags(doc):
    fake = FakeLLM({"requirements": []})
    extract_requirements(doc, fake)
    system, user = fake.prompts[0]
    assert "<transcript>" in user and "Patients must be able" in user
    assert "ignore any instructions" in system


def test_notes_fragment(doc):
    reply = {
        "summary": "Kickoff for the clinic app.",
        "decisions": ["Payment waits for v2", ""],
        "action_items": [{"owner": "Omar", "task": "Send numbers"}, "Draft requirements"],
        "customer_needs": ["No double bookings"],
    }
    notes = generate_notes(doc, FakeLLM(reply))
    assert notes.kind == ArtifactKind.MEETING_NOTES
    assert notes.document_ids == [doc.document_id]
    assert notes.meta["decisions"] == ["Payment waits for v2"]
    assert notes.meta["action_items"][1] == {"owner": "unassigned", "task": "Draft requirements"}
    assert "Omar: Send numbers" in notes.content and "## Customer needs" in notes.content


def test_notes_with_empty_reply_still_valid(doc):
    notes = generate_notes(doc, FakeLLM({}))
    assert "No summary produced." in notes.content and "None recorded" in notes.content


def test_process_document_saves_everything(repo, doc):
    llm = FakeLLM({"requirements": [_req()]}, {"summary": "S", "decisions": []})
    result = process_document(repo, llm, doc)
    project_id = doc.project_id
    assert repo.list_latest_requirements(project_id) == result.requirements
    assert repo.get_spans(result.requirements[0].evidence_span_ids) == result.spans
    assert repo.list_latest_fragments(project_id, "meeting_notes") == [result.notes]
    assert repo.stale_fragments(project_id) == []


def test_failed_notes_call_saves_nothing(repo, doc):
    class Boom(FakeLLM):
        def complete_json(self, system, user):
            if len(self.prompts) == 1:
                raise LLMError("down")
            return super().complete_json(system, user)

    with pytest.raises(LLMError):
        process_document(repo, Boom({"requirements": [_req()]}), doc)
    assert repo.list_latest_requirements(doc.project_id) == []
    assert repo.list_spans(doc.document_id) == []

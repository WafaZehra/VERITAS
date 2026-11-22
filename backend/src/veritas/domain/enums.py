"""Controlled vocabularies shared by the whole system."""

from enum import StrEnum


class DocumentKind(StrEnum):
    MEETING_TRANSCRIPT = "meeting_transcript"
    TEXT = "text"  # typed notes or an uploaded requirements document


class RequirementType(StrEnum):
    FUNCTIONAL = "functional"
    NON_FUNCTIONAL = "non_functional"
    CONSTRAINT = "constraint"
    BUSINESS_RULE = "business_rule"


class Priority(StrEnum):
    MUST = "must"
    SHOULD = "should"
    COULD = "could"


class ReviewStatus(StrEnum):
    PROPOSED = "proposed"  # produced by the system, not yet reviewed
    APPROVED = "approved"
    REJECTED = "rejected"


class AmbiguityKind(StrEnum):
    VAGUE_TERM = "vague_term"
    MISSING_INFO = "missing_info"
    CONFLICT = "conflict"
    UNTESTABLE = "untestable"


class ArtifactKind(StrEnum):
    MEETING_NOTES = "meeting_notes"
    SRS_SECTION = "srs_section"
    USER_STORY = "user_story"
    ACCEPTANCE_CRITERION = "acceptance_criterion"
    PLAN_TASK = "plan_task"

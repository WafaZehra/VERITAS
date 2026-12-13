"""Meeting notes: summary, decisions, action items and customer needs, stored as one fragment."""

from __future__ import annotations

from typing import Any

from veritas.domain.enums import ArtifactKind
from veritas.domain.models import ArtifactFragment, SourceDocument

from .llm import LLMClient
from .prompts import NOTES_SYSTEM, transcript_prompt


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [v.strip() for v in value if isinstance(v, str) and v.strip()]


def _actions(value: Any) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    for entry in value if isinstance(value, list) else []:
        if isinstance(entry, str) and entry.strip():
            actions.append({"owner": "unassigned", "task": entry.strip()})
        elif isinstance(entry, dict) and str(entry.get("task") or "").strip():
            owner = str(entry.get("owner") or "").strip() or "unassigned"
            actions.append({"owner": owner, "task": str(entry["task"]).strip()})
    return actions


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {i}" for i in items) if items else "- None recorded"


def _markdown(
    summary: str, decisions: list[str], actions: list[dict[str, str]], needs: list[str]
) -> str:
    action_lines = [a["owner"] + ": " + a["task"] for a in actions]
    return (
        f"## Summary\n{summary or 'No summary produced.'}\n\n"
        f"## Decisions\n{_bullets(decisions)}\n\n"
        f"## Action items\n{_bullets(action_lines)}\n\n"
        f"## Customer needs\n{_bullets(needs)}\n"
    )


def generate_notes(doc: SourceDocument, llm: LLMClient) -> ArtifactFragment:
    reply = llm.complete_json(NOTES_SYSTEM, transcript_prompt(doc.title, doc.text))
    summary = str(reply.get("summary") or "").strip()
    decisions = _strings(reply.get("decisions"))
    actions = _actions(reply.get("action_items"))
    needs = _strings(reply.get("customer_needs"))
    return ArtifactFragment(
        project_id=doc.project_id,
        kind=ArtifactKind.MEETING_NOTES,
        title=f"Meeting notes: {doc.title}",
        content=_markdown(summary, decisions, actions, needs),
        document_ids=[doc.document_id],
        created_by=f"llm:{getattr(llm, 'name', 'unknown')}",
        meta={
            "summary": summary,
            "decisions": decisions,
            "action_items": actions,
            "customer_needs": needs,
        },
    )

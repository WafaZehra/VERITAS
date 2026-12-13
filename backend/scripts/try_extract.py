"""Manual check of Stage 5 against a real LLM (not part of the test suite).

    PowerShell (free Gemini example):
                 $env:GEMINI_API_KEY="your-key"
                 $env:VERITAS_LLM_PROVIDER="gemini"
                 $env:VERITAS_LLM_MODEL="model-id-from-ai-studio"
                 python scripts/try_extract.py samples/meeting_01.txt

Ingests a ``Name: sentence`` text file, runs extraction and notes, saves to a local demo database
and prints every requirement with its verified quote, who said it, and anything rejected.
"""

import argparse
import sys
from pathlib import Path

from veritas.domain.models import Project
from veritas.domain.transcript import segments_for_span
from veritas.extraction import make_llm_client, process_document
from veritas.ingest import ingest_text
from veritas.storage import Repository, make_engine

parser = argparse.ArgumentParser()
parser.add_argument("transcript", help="text file with 'Speaker: sentence' lines")
parser.add_argument("--db", default="sqlite:///demo_extract.db")
args = parser.parse_args()

repo = Repository(make_engine(args.db))
project = repo.add_project(Project(name="Extraction trial"))
text = Path(args.transcript).read_text("utf-8")
doc, segments = ingest_text(repo, project.project_id, "Trial", text)
llm = make_llm_client()
print(f"model: {llm.name}\n")
result = process_document(repo, llm, doc)

spans = {s.span_id: s for s in result.spans}
for req in result.requirements:
    print(f"[{req.kind}/{req.priority or '-'}] {req.statement}")
    for sid in req.evidence_span_ids:
        span = spans[sid]
        found = segments_for_span(segments, span.char_start, span.char_end)
        who = ", ".join(s.speaker for s in found)
        print(f'    evidence ({who}, chars {span.char_start}-{span.char_end}): "{span.quote}"')
    for flag in req.ambiguities:
        print(f"    ambiguity [{flag.kind}]: {flag.description}")
print(f"\n{len(result.requirements)} accepted, {len(result.rejected)} rejected")
for r in result.rejected:
    print(f"  REJECTED ({r.reason}): {r.statement}", file=sys.stdout)
print("\n" + result.notes.content)
print(f"saved in {args.db}")

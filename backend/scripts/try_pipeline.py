"""End-to-end trial: recording (or typed transcript) -> transcript -> requirements + notes.

    PowerShell:
      $env:ASSEMBLYAI_API_KEY="..."     (only needed for audio files)
      $env:GEMINI_API_KEY="..."
      $env:VERITAS_LLM_PROVIDER="gemini"
      $env:VERITAS_LLM_MODEL="model-id-from-ai-studio"
      python scripts/try_pipeline.py recordings\\test.m4a --names Noor,Wafa
      python scripts/try_pipeline.py samples/meeting_01.txt        (text, no audio key needed)

Saves to a local demo database and prints the transcript, each requirement with its verified
quote and speaker, anything the code rejected, and the meeting notes.
"""

import argparse
from pathlib import Path

from veritas.domain.models import Project
from veritas.domain.transcript import segments_for_span
from veritas.extraction import make_llm_client, process_document
from veritas.ingest import ingest_audio, ingest_text
from veritas.storage import Repository, make_engine
from veritas.stt import AssemblyAITranscriber

parser = argparse.ArgumentParser()
parser.add_argument("input", help="audio file, or a .txt file with 'Speaker: sentence' lines")
parser.add_argument("--names", help="comma-separated names for speakers A, B, C... (audio only)")
parser.add_argument("--db", default="sqlite:///demo_pipeline.db")
args = parser.parse_args()

repo = Repository(make_engine(args.db))
project = repo.add_project(Project(name="Pipeline trial"))

path = Path(args.input)
if path.suffix.lower() == ".txt":
    doc, segments = ingest_text(repo, project.project_id, path.stem, path.read_text("utf-8"))
else:
    given = [n.strip() for n in (args.names or "").split(",") if n.strip()]
    names = dict(zip("ABCDEFGH", given, strict=False))
    stt = AssemblyAITranscriber(speaker_names=names)
    doc, segments = ingest_audio(repo, stt, project.project_id, path.stem, str(path))

print("=== TRANSCRIPT ===")
for s in segments:
    stamp = f"[{s.start_ms}-{s.end_ms} ms] " if s.start_ms is not None else ""
    print(f"{stamp}{s.speaker}: {s.text}")

llm = make_llm_client()
print(f"\n=== EXTRACTION (model: {llm.name}) ===")
result = process_document(repo, llm, doc)
spans = {s.span_id: s for s in result.spans}
for req in result.requirements:
    print(f"\n[{req.kind}/{req.priority or '-'}] {req.statement}")
    for sid in req.evidence_span_ids:
        span = spans[sid]
        found = segments_for_span(segments, span.char_start, span.char_end)
        who = ", ".join(x.speaker for x in found)
        print(f'    evidence ({who}, chars {span.char_start}-{span.char_end}): "{span.quote}"')
    for flag in req.ambiguities:
        print(f"    ambiguity [{flag.kind}]: {flag.description}")

print(f"\n{len(result.requirements)} accepted, {len(result.rejected)} rejected by the quote check")
for r in result.rejected:
    print(f"  REJECTED ({r.reason}): {r.statement}")

print("\n=== NOTES ===\n" + result.notes.content)
print(f"saved in {args.db} (document {doc.document_id})")

"""Manual check against the real AssemblyAI API (not part of the test suite).

    set ASSEMBLYAI_API_KEY=your-key            (PowerShell: $env:ASSEMBLYAI_API_KEY="your-key")
    python scripts/try_stt.py path\\to\\meeting.wav [--names Sara,Omar]

Prints the speaker turns, then stores them in a local demo database and prints the transcript
text exactly as Stage 5 will see it.
"""

import argparse

from veritas.domain.models import Project
from veritas.ingest import ingest_audio
from veritas.storage import Repository, make_engine
from veritas.stt import AssemblyAITranscriber

parser = argparse.ArgumentParser()
parser.add_argument("audio")
parser.add_argument("--names", help="comma-separated names for speakers A, B, C...")
parser.add_argument("--db", default="sqlite:///demo_stt.db")
args = parser.parse_args()

names = {}
if args.names:
    names = dict(zip("ABCDEFGH", (n.strip() for n in args.names.split(",")), strict=False))

repo = Repository(make_engine(args.db))
project = repo.add_project(Project(name="STT trial"))
doc, segments = ingest_audio(
    repo, AssemblyAITranscriber(speaker_names=names), project.project_id, "STT trial", args.audio
)
for s in segments:
    print(f"[{s.start_ms}-{s.end_ms} ms] {s.speaker}: {s.text}")
print("\n--- canonical document text ---")
print(doc.text)
print(f"saved as {doc.document_id} in {args.db}")

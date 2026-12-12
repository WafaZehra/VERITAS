# VERITAS

Verified Engineering Requirements, Insights, Traceability & Artifacts Synchronization.

A voice-driven requirements workspace. It listens to a meeting, writes the notes, extracts
requirements with exact source evidence, and generates the SRS, user stories, acceptance
criteria, and a rough plan. When a requirement changes, it finds the affected artifacts and
proposes edits for only those. Only the PM can edit; read-only snapshots can be shared.

## Status

Built one stage at a time. Each stage is a milestone with its own tests.

- [x] **Stage 1**: repo setup, CI, ID helpers, evidence quote checker
- [x] **Stage 2**: typed, versioned data model and transcript builder
- [x] Stage 3: storage (database)
- [x] Stage 4: audio to transcript
- [ ] Stage 5: extraction and meeting notes
- [ ] Stage 6: minimal viewer and end-to-end demo (halfway build)
- [ ] Later: dependency graph and impact analysis, artifact projection, suggested edits, sync,
  sharing, workspace, evaluation, final report

## Try it

**Stage 1: never trust a quote you haven't found in the text.**

```python
>>> from veritas.domain.evidence import locate_quote
>>> text = "Sara: We need login with email.\nOmar: And a monthly report,\nexported as PDF.\n"
>>> locate_quote(text, "monthly report")
(44, 58)
>>> locate_quote(text, "single sign-on")        # not in the meeting: None
```

**Stage 2: requirements are immutable and versioned; evidence is tied to exact text.**

```python
>>> from veritas.domain.models import Requirement, ArtifactFragment, SourceDocument, EvidenceSpan
>>> v1 = Requirement(project_id="proj_1", kind="functional", statement="Users can log in with email.")
>>> v2 = v1.next_version(created_by="pm", statement="Users can log in with SSO.")
>>> (v1.version, v2.version, v1.requirement_id == v2.requirement_id)
(1, 2, True)
>>> v1.statement                                 # version 1 is never edited
'Users can log in with email.'
>>> story = ArtifactFragment(project_id="proj_1", kind="user_story", title="Login", content="As a user I can log in.", requirement_refs=[v1.ref])
>>> story.stale_refs({v1.requirement_id: 2}) == [v1.ref]   # requirement moved on: story is stale
True
>>> doc = SourceDocument(project_id="proj_1", kind="text", title="Notes", text="Sara: We need login with email.\nOmar: And a monthly report.\n")
>>> span = EvidenceSpan.from_quote(doc, "monthly report")
>>> (span.char_start, span.char_end, span.matches(doc.text))
(44, 58, True)
```

## Setup

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
ruff check .
```

Requires Python 3.11 or newer. After pulling a new stage, re-run `pip install -e ".[dev]"`.
Never commit `.env`, recordings, or `.db` files (gitignored).

## Layout (grows each stage)

```
backend/    Python package (src/veritas) and tests
docs/       Architecture notes
.github/    CI workflow and PR template
stt/        ingest.py ( the key goes in ASSEMBLYAI_API_KEY)
```

## Working in GitHub

- `main` is protected: changes land by pull request with CI green.
- One branch and one PR per stage, named like `stage-2-data-model`.
- Each finished stage is tagged (`stage-1`, `stage-2`, ...).

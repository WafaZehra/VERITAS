# VERITAS

Verified Engineering Requirements, Insights, Traceability & Artifacts Synchronization.

A voice-driven requirements workspace. It listens to a meeting, writes the notes, extracts
requirements with exact source evidence, and generates the SRS, user stories, acceptance
criteria, and a rough plan. When a requirement changes, it finds the affected artifacts and
proposes edits for only those. Only the PM can edit; read-only snapshots can be shared.

## Status

Built one stage at a time. Each stage is a milestone with its own tests.

- [x] **Stage 1**: repo setup, CI, ID helpers, evidence quote checker
- [ ] Stage 2: core data model and storage
- [ ] Stage 3: audio to transcript
- [ ] Stage 4: extraction and meeting notes
- [ ] Stage 5: minimal viewer and end-to-end demo (halfway build)
- [ ] Later: artifact projection, impact analysis, suggested edits, sync, sharing, workspace,
  evaluation, final report

## Try it (Stage 1)

An LLM says a requirement came from a sentence in the meeting. We check the sentence is really
there instead of trusting the model:

```python
>>> from veritas.domain.evidence import locate_quote
>>> text = "Sara: We need login with email.\nOmar: And a monthly report,\nexported as PDF.\n"
>>> locate_quote(text, "monthly report")
(44, 58)
>>> locate_quote(text, "monthly report, exported as PDF.")   # re-wrapped line still matches
(44, 76)
>>> locate_quote(text, "single sign-on")                      # not in the meeting: None
```

## Setup (no Docker)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
ruff check .
```

Requires Python 3.11 or newer. Never commit `.env`, recordings, or `.db` files (gitignored).

## Layout (grows each stage)

```
backend/    Python package (src/veritas) and tests
docs/       Architecture notes
.github/    CI workflow and PR template
```

## Working in GitHub

- `main` is protected from Stage 2 on: changes land by pull request with CI green.
- One branch and one PR per stage, named like `stage-2-data-model`.
- Each finished stage is tagged (`stage-1`, `stage-2`, ...).

# Architecture notes

## Pipeline (the target)

```
Meeting audio -> Speech-to-text -> Transcript
              -> Extraction -> Requirements (versioned, each with evidence spans)
              -> Projection -> Artifacts (notes, SRS, stories, criteria, plan tasks)

Requirement change -> impact analysis (graph) -> suggested edits
                   -> PM review (accept / reject / partial) -> new versions
```

## Design rules

1. **Evidence is mechanical.** Every requirement points at an exact quote in the source text.
   Quotes returned by a model are located in the text by code; if the quote is not found it is
   rejected, never stored. *(Implemented: Stage 1 `locate_quote`, Stage 2 `EvidenceSpan`.)*
2. **Never mutate, always version.** Requirements and artifact fragments are frozen; a change
   creates a new version with `next_version()`. *(Implemented: Stage 2. Append-only storage:
   Stage 3.)*
3. **Edges point from dependent to dependency.** Impact analysis walks backwards from a
   changed requirement to everything built from it. *(Planned: with impact analysis.)*
4. **Staleness is a version comparison.** A fragment records the exact requirement versions it
   was built from (`requirement_refs`); if a requirement has moved on, the fragment is stale.
   *(Implemented: Stage 2, `ArtifactFragment.stale_refs`.)*

## Data model (Stage 2)

```
Project
 +-- SourceDocument --< TranscriptSegment     (offsets into the document text)
 |        +-- EvidenceSpan                    (offsets + exact quote)
 +-- Requirement (versioned)   -- evidence_span_ids --> EvidenceSpan
 +-- ArtifactFragment (versioned) -- requirement_refs --> Requirement (exact versions)
```

## Implemented so far

- Stage 1: `ids.py` (prefixed ids) and `domain/evidence.py` (`locate_quote`).
- Stage 2: `domain/enums.py`, `domain/models.py` (frozen, versioned, validated models) and
  `domain/transcript.py` (speaker turns to text with character offsets).

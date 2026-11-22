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
   rejected, never stored. *(Implemented: Stage 1, `domain/evidence.py`.)*
2. **Never mutate, always version.** Requirements and artifacts are append-only; a change
   creates a new version. *(Planned: Stage 2.)*
3. **Edges point from dependent to dependency.** Impact analysis walks backwards from a
   changed requirement to everything built from it. *(Planned: Stage 2 and later.)*
4. **Staleness is a version comparison.** An artifact records the exact requirement versions it
   was built from. *(Planned: Stage 2.)*

## Implemented so far

- Stage 1: `ids.py` (prefixed ids) and `domain/evidence.py` (`locate_quote`).

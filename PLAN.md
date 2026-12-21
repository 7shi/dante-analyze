# dante-analyze plan

Status: the v1 15-pass pipeline (`01-scenes` through `15-digest`) is complete and committed across all
100 cantos, and `dante-corpus` has since completed its six-layer grammatical and entity annotations.
The next milestone is **re-architecting `dante-analyze` onto the completed `dante-corpus` substrate**
as specified in [`REARCHITECTURE.md`](REARCHITECTURE.md).

For current v1 usage and pass summaries, see [`README.md`](README.md) and [`OVERVIEW.md`](OVERVIEW.md).
For LLM engineering principles, read [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Current baseline (v1, committed)

1. `01-scenes` segments all 100 cantos into 1,796 gap-free scenes.
2. `02-markup -> 03-reading -> 04-tags` resolves person references per scene over raw verse text.
3. `05-registry -> 06-speech -> 07-relations -> 08-kg` builds the per-canticle knowledge graph.
4. `09-location -> 10-topography -> 11-presence -> 12-addressee -> 13-cohort -> 14-lock` produces
   the per-scene translation context lock (`14-lock/<canticle>/NN.toml`).
5. `15-digest` generates the bilingual scene digest and verifies 99.5% conformance against the lock.

Items parked during v1 that concerned morphosyntax—`02-markup` pronoun/pro-drop accuracy, pronoun
lexicon checks, and diff-only markup storage—are **superseded upstream** by `dante-corpus` (`morph`,
`case`, `np`, `dep`, `skel`, and `entities`) and will be retired rather than patched in `02-markup`.

## Next milestone — Re-architecture over `dante-corpus`

Follow [`REARCHITECTURE.md`](REARCHITECTURE.md) in staged, measurement-gated steps:

1. **Separate mainline production data from blind transfer experiments**:
   - **Mainline**: consume all reviewed `dante-corpus` views (including `Canto.entities()` canonical
     names and categories) to build a single, reviewable per-canto interpretation store
     (`interpretations/<canticle>/NN.jsonl`), and support post-draft sparse coordinate patches rather
     than leaving one-shot LLM errors uneditable.
   - **Experiments (`experiments/`)**: keep blind runs that withhold `Canto.entities()` canonicals as
     a standalone transfer benchmark for obscure works, evaluated against the reviewed corpus and
     mainline without constraining production data.
2. **Anchor directly to `dante-corpus` coordinates**:
   - Retire `02-markup` and `[1]..[k]` inline tags; anchor coreference to `case()` pronoun/clitic
     slots, `skel()` `[0, 0]` implicit subjects, and unresolved role/deictic `np()` spans; anchor
     relations/frames to `skel()` predicate coordinates; anchor speech/addressee to `quotes()`
     `quote_id`s with code pre-fill from 1st-person predicates, inquits, and vocatives.
   - Keep `01-scenes` (1,796 scenes) intact while feeding full enclosing `dep.sentence_groups` parse
     units as read-only syntactic context across the 66 mid-unit scene boundaries.
3. **Derive KG and context lock by code with hash-based invalidation**:
   - Derive `08-kg` and `14-lock` deterministically from `interpretations/`, and pin
     `dante_corpus` per-view `hashes()` + `01-scenes` digests in each canto header to resolve
     [`KG-PROBLEM.md`](KG-PROBLEM.md).

## Optional digest follow-ups (after cutover)

- Tune `digest show` paragraph grouping.
- Evaluate generating Japanese directly from the lock + reading rather than translating via English.
- Refine `15-digest/conformance.py` handling of liturgical Latin incipits (`WORK` entities in
  `dante-corpus`) and capitalized theological abstractions.

## Durable conventions

- Keep canonical names in **source (Italian) spelling** (`Virgilio`, not `Virgil`).
- Preserve external consumer schemas (`08-kg` JSONL and `14-lock` TOML) across the internal
  re-architecture unless a versioned consumer migration is agreed.
- Put shared code in `dante_analyze/`; never import across numbered pass directories.
- Route LLM generation through `dante_analyze.llm.call_llm` (or structured `llm7shi.Client` helpers),
  validate outputs deterministically by coordinate, retry only failing items, and keep blind
  benchmark runs isolated from reviewed mainline edits.

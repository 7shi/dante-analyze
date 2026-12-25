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

[`REARCHITECTURE.md`](REARCHITECTURE.md) has the design and the order of work. The main purpose is
translation. In short:

1. The corpus gives sentences, arguments and, with its `coref` layer, figures and speakers.
2. Code turns them into facts in a small DSL embedded in Lean: events, arguments, and the contexts in which they
   hold (narration, speech, negation, condition, simile, prophecy).
3. One table per canto, drafted by few questions and corrected by hand, holds the course of the journey: places,
   entrances and exits, scenes.
4. Rules in Lean derive presence, relations and contradictions, and `08-kg` and `14-lock` are written out from the
   result.

First the `coref` layer is finished. Then the design is reviewed, and whether its first stage is built is decided
there. Proposed are a trial on *Inferno* 13, 1 and 5, and one of translating a few verses into Lojban by rule. Blind runs that withhold the entities of the corpus, as a benchmark
for obscure works, may follow after cutover.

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

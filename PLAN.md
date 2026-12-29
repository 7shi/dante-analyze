# dante-analyze plan

Status: the v1 15-pass pipeline (`01-scenes` through `15-digest`) was completed across all 100 cantos. The
passes whose work `dante-corpus` has taken over are being removed little by little, and `dante-corpus` has since completed its grammatical, entity and coreference annotations.
The next milestone is **re-architecting `dante-analyze` onto the completed `dante-corpus` substrate**
as specified in [`REARCHITECTURE.md`](REARCHITECTURE.md).

For current v1 usage and pass summaries, see [`README.md`](README.md) and [`OVERVIEW.md`](OVERVIEW.md).
For LLM engineering principles, read [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Baseline (v1)

1. `01-scenes` segments all 100 cantos into 1,796 gap-free scenes.
2. `02-markup -> 03-reading -> 04-tags` resolved person references per scene. **Removed.**
3. `05-registry -> 06-speech` (**removed**) `-> 07-relations -> 08-kg` built the per-canticle knowledge graph.
4. `09-location -> 10-topography -> 11-presence -> 12-addressee (removed) -> 13-cohort -> 14-lock` produced
   the per-scene translation context lock (`14-lock/<canticle>/NN.toml`).
5. `15-digest` holds the bilingual scene digest and verifies 99.5% conformance against the lock.

The output of `07-relations`, `08-kg`, `11-presence`, `13-cohort`, `14-lock` and `15-digest` stays without the scripts that made it,
until the redesign replaces it. `01-scenes`, `09-location` and `10-topography` can still be run.

## Next milestone — Re-architecture over `dante-corpus`

[`REARCHITECTURE.md`](REARCHITECTURE.md) has the design and the order of work. The main purpose is
translation. In short:

1. The corpus gives sentences, arguments and, with its `coref` layer, figures and speakers.
2. Code reads events off it: arguments with their figures, and the contexts in which they hold (narration, speech, negation,
   condition, simile and others). **Done**: `dante_analyze/events.py`. Nothing is stored.
3. A few verses are translated into Lojban by rule, to see what a translation still lacks. **Next.**
4. The graph of one figure, then a comparison with v1.
5. Then it is decided what else is made: a table of the journey (places, entrances and exits), the lock, the digest.

Facts and rules in Lean are put off until the rules need more than Python gives. Blind runs that withhold the entities of the
corpus, as a benchmark for obscure works, may follow after cutover.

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

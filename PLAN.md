# dante-analyze plan

The design and the order of work are in [`REARCHITECTURE.md`](REARCHITECTURE.md). In short:

1. The corpus gives sentences, arguments, figures and speakers, and code reads events, the graph of figures and presence off it. **Done**, in `dante-corpus`.
2. The journey, the scenes and a view by scene, by rules with exceptions. **Done** for all 100 cantos.
3. The passes of v1 are removed. **Done**.
4. A few verses are translated into Lojban by rule, to see what a translation still lacks. **On hold** until `REARCHITECTURE.md` is reviewed.
5. `dante-dravidian`, which read the output of v1, is adapted.

Open: titles and summaries of the scenes, sections of long scenes, and facts and rules in Lean, each until something needs it. Blind runs that
withhold the entities of the corpus, as a benchmark for obscure works, may follow.

## Durable conventions

- Keep canonical names in **source (Italian) spelling** (`Virgilio`, not `Virgil`).
- Put shared code in `dante_analyze/`.
- Route calls to a model through `dante_analyze.llm.call_llm`, validate the answers by coordinate, retry only failing items, and
  keep blind benchmark runs apart from reviewed edits.
- For LLM engineering principles, read [`ARCHITECTURE.md`](ARCHITECTURE.md).

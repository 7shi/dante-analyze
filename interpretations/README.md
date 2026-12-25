# interpretations — assembly over `dante-corpus` (in transition)

The design is in [`REARCHITECTURE.md`](../REARCHITECTURE.md). The first redesign, which asked a model for whole
scenes, is removed; [`RESULTS.md`](RESULTS.md) keeps its measurements. `inferno/01.jsonl` is its first run, and nothing
reads it.

Who is meant by a word is decided in `dante-corpus` ([`coref/`](../../dante-corpus/coref/README.md)). The assembly
below still reads answer files, and is rewritten to read the finished tables there.

```bash
uv run python interpretations/assemble.py inferno -c 5 --answers DIR            # figures, speech, events, presence
uv run python interpretations/assemble.py inferno -c 5 --answers DIR --doubts   # what to check first
```

[`assembly.py`](../dante_analyze/assembly.py) calls no model, and nothing it makes is a source.

- `tables/verbs.tsv`: the relation label of a verb for its object (`obj`), indirect object (`to`), or companion
  (`con`), drafted for all 100 cantos and edited by hand. A verb with more than one meaning (*prendere*, *fare*)
  is not listed, and its relation has no label.
- `resources/coref/nouns.tsv` of `dante-corpus` tells persons and creatures from things.
- `corrections/<canticle>/NN.tsv`: positions corrected after a check, which win over the answers (`kind`, `coord`,
  `word`, `answer`, `source`, `note`). The `coref` tables take their place.

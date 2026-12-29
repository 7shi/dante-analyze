# interpretations — tables of the redesign over `dante-corpus`

The design is in [`REARCHITECTURE.md`](../REARCHITECTURE.md). Its code is in `dante_analyze/`
([`events.py`](../dante_analyze/events.py), [`presence.py`](../dante_analyze/presence.py)), calls no model and stores nothing.
Who is meant by a word is decided in the `coref` layer of `dante-corpus`
([documentation](../../dante-corpus/docs/COREFERENCE.md)).

- `tables/verbs.tsv`: the relation label of a verb for its object (`obj`), indirect object (`to`), or companion
  (`con`), drafted for all 100 cantos and edited by hand. A verb with more than one meaning (*prendere*, *fare*)
  is not listed, and its relation has no label.
- [`RESULTS.md`](RESULTS.md): measurements of the first redesign, which asked a model for whole scenes and is removed.

Two files are left from earlier attempts, and nothing reads them: `inferno/01.jsonl`, the first run of the first redesign, and
`corrections/inferno/13.tsv`, whose content is in the `coref` layer.

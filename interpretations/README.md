# interpretations — readings of the redesign over `dante-corpus`

The design is in [`REARCHITECTURE.md`](../REARCHITECTURE.md). Who is meant by a word, and
who does what to whom, is in `dante-corpus` ([coreference](../../dante-corpus/docs/COREFERENCE.md),
[events](../../dante-corpus/docs/EVENTS.md)), with the relation labels of verbs that were here.

- [`journey/`](journey/): exceptions to the rules of `dante_analyze/journey.py`, one table per canticle. The journey and the scenes are
  computed from both and not stored. The kinds of exception are described at the head of the module.
- [`RESULTS.md`](RESULTS.md): measurements of the first redesign, which asked a model for whole scenes and is removed.

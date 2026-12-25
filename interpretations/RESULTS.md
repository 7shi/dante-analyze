# Results of the first Stage A design

**Closed on 2026-12-24 after run 5.** There is no run 6; work continues with the redesign discussed in
[`REARCHITECTURE.md`](../REARCHITECTURE.md). No output has been adopted: `inferno/01.jsonl` is still
run 1, which the current `--check` rejects. This file records what the design achieved, as a baseline.

The code was removed on 2026-12-25; the last commit that has it is `3020d9b`.

Design under test: two calls per scene, each asking for all facets at once (`interpret_coref`, then
`interpret_relations`), with the v1 `03-reading` prose as context. Model: `google:gemma-4-31b-it`.
Errors were judged by reading the verse; there is no confirmed answer key.

## Runs

*Inferno* 1 (20 scenes):

| | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 |
|---|---|---|---|---|---|
| Pass 1, calls / seconds | 58 / 4,934 | 26 / 1,588 | 25 / 1,662 | 20 / 1,332 | 20 / 1,372 |
| Pass 2, calls / seconds | 19 / 988 | 18 / 943 | 18 / 985 | 18 / 989 | not run |
| Output tokens, thoughts included | ~211k | ~90k | ~94k | ~83k | ~47k (Pass 1 only) |
| Hard errors | 36 | 0 | 0 | 0 | 0 |
| Relations | 47 | 39 | 41 | 43 | none |
| Digest conformance (v1: 142/142) | 128 | 128 | 130 | 134 | not measured |

The digest was written from v1, so its conformance favours v1.

*Inferno* 5 (15 scenes), run 5 only: Pass 1 took 23 calls and 2,191 s for ~76k output tokens. 14 scenes
passed; 97–107 failed, so Pass 2 ran for neither canto. **Relations have never been produced for canto 5.**

Run outputs and logs are in `tmp/interp-v*` and `tmp/interpretations/`, which Git ignores.

## What works

- *Inferno* 1 fell from 77 calls to 38 and lost its hard errors, as more was settled by code and
  repeated warnings were stopped.
- *Inferno* 5, the 14 passed scenes: 1 clear error in the 71 pronoun and implicit-subject slots the
  model answered; 2 errors and 2 loose bindings in 46 noun phrases; 13 of 14 speakers and 13 of 14
  addressees right. Hard cases are right, such as *questi* (135) → *Paolo* and *cotanto amante* (134) →
  *Lancillotto*.
- *Inferno* 1, run 5 against run 4: *anima* (122) → *Beatrice* and *color ... mesti* (135) as a group of
  its own are now right. One run does not show that the last prompt changes caused it.

## Known defects

*Inferno* 1, run 5:

- 39 *con lui* → *Dio*, should be *Sole* (right in run 4).
- 98 *empie* → `(non-person)`, should be *Lupa*, as in 99 *ha*.
- 30 *'l piè* and 34 *volto*, parts of the body, are bound to *Dante*.

*Inferno* 1, run 4 relations: *Lupa* `relates-to` and `defeats` Dante at 96, where the object is
*altrui*. The `unknown_party` warning added for this has not been tried on a live run.

*Inferno* 5, run 5:

- 88–107: speaker `(unattributed)`, should be *Francesca*; 97–107 then failed for want of a speaker.
- 80 *O anime affannate*: addressee `(none)`, should be *Francesca* and *Paolo*.
- 109 *quell' anime offense* and 114 *costoro* → *anime dannate* (from 7–15), should be *Francesca* and
  *Paolo*; 112 *lasso*, an exclamation, is bound to the same group.
- *Virgilio* is missing from `cast` in 1–15, and *quei due* in 70–78.
- One couple carries three IDs: *quei due*, *anime affannate*, *Francesca e Paolo*.

## Causes found, not fixed

1. **Sets cannot speak or be addressed.** `_assemble_turn2a` accepts only `is_cast_eligible` referents,
   which excludes `set`. This explains the lost addressee at 80. At 88 it may have discarded an answer
   naming the couple, or the model may have given none: raw replies are not logged.
2. **Sets are not offered to later scenes** (`REUSABLE_KINDS`). This may have led to the errors at 109–114.
3. **An accepted answer can be lost.** The second reply for 97–107 was accepted; a soft warning asked for
   a third, which was invalid, and the harness then failed the scene (`dante_corpus/harness/loop.py`).
4. **Soft warnings cost more than they return.** In canto 5 they caused six extra calls, about
   610 s, for one visible improvement (115–126).
5. **A judgement tied to a scene misses evidence outside it.** The feminine *nata fui* (97), which
   identifies the speaker of 88–107, lies in the scene after the one where the speaker is decided.

The v1 reading does not decide the outcome by itself: at *Inferno* 1:135 it is wrong and run 5 is right,
at *Inferno* 5:109–114 it is right and run 5 is wrong.

## Not measured

- Relations with the last changes (`5987d9f`), and any relation in canto 5.
- Any canto other than *Inferno* 1 and 5, and variation between runs of the same code.
- Runs with a fresh reading (`--fresh-reading`) or without one.

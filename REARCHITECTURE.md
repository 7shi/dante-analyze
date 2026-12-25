# Re-architecture: a formal account of the poem over `dante-corpus`

**Status (2026-12-25)**: design. The v1 pipeline (`01-scenes` to `15-digest`) is complete and stays until the new
flow replaces it. The first redesign (two scene-wide model calls) is closed and removed; its results are in
[`interpretations/RESULTS.md`](interpretations/RESULTS.md), its code and the long design document in commit `3020d9b`.

## Goal

Say in a formal language *who did what to whom, where, and on whose word*, for all 100 cantos, and derive
from it what others use:

| Output | Role |
|---|---|
| Fact base | main product: events, figures, contexts, places and presence as facts with verse coordinates |
| `08-kg` | the graph of figures: nodes and edges written out from the facts |
| `14-lock` | who, where and to whom per scene, for translation. Identity only, never meaning or paraphrase |
| `15-digest` | verification: can a scene be retold correctly from the lock? |

`dante-corpus` stops short of AMR and UNL and offers `skel` with `skel.proposition()` (tense, mood, voice, polarity,
clause links) as a light formalization. Of what is missing there, coreference becomes its `coref` layer.
This repository adds contexts, the course of the journey, and rules of inference.

## Flow

```text
dante-corpus              sentences, arguments, figures, speakers
                          ▼
[1] Facts (code)          events, arguments, contexts
                          ▼
[2] Journey (LLM + hand)  places, entrances and exits, similes, prophecies, scenes ◄── the only stored readings
                          ▼
[3] Rules (code)          presence, relations, contradictions
                          ▼
[4] Output (code)         08-kg, 14-lock ──► 15-digest
```

Principles:

1. What the corpus states is never asked of a model. Code does not guess what the corpus leaves open.
2. A model answers one narrow question per call, with a letter and the deciding line.
3. A draft goes in and is corrected. There is one table, not answers and corrections side by side.
4. Everything but the journey is rebuilt from the corpus at any time.
5. Every fact leads back to a verse. About 95% right is enough before correction.

## Facts

An event is an individual, and its arguments and attributes are facts about it (Neo-Davidsonian style), written as in
Datalog. *Inferno* 13:10–11, *le brutte Arpie ... che cacciar de le Strofade i Troiani*:

```prolog
event("inf:13:11.2", "cacciare").
arg("inf:13:11.2", "subj", "Arpie").
arg("inf:13:11.2", "obj", "Troiani").
arg("inf:13:11.2", "obl:di", "Strofadi").
attr("inf:13:11.2", "tense", "remote past").
holds("inf:13:11.2", "narration").
```

The notation is a draft, to be settled by the trial on *Inferno* 13.

- **Predicates are verb lemmas**, which can be checked in the verse. Senses are not chosen.
- **Roles are syntactic.** The subject of a passive is turned into the object, and its agent into the subject.
  Agent, theme and the like are not assigned.
- **A figure** is its canonical name, or the coordinate of its first noun phrase when it has none
  (`inf:13:131.4`). A made-up name varies between cantos and joins people who are not the same. For display the
  words of the verse are used.
- **Things** (*tristo annunzio*) are arguments by coordinate and take no part in rules about figures.
- **A pair or crowd** is a figure with `member` facts.

### Contexts

An event does not simply hold. It holds *in a context*, and contexts are nested:

```prolog
context("inf:q13:93", "speech", "narration").
speaker("inf:q13:93", "Pier della Vigna").
context("inf:neg13:104.7", "negated", "inf:q13:93").
event("inf:13:104.7", "rivestire").
holds("inf:13:104.7", "inf:neg13:104.7").      % ma non però ch'alcuna sen rivesta
```

| Kind | Decided by |
|---|---|
| `speech` | quotes, with speaker and addressee from `coref` |
| `negated` | polarity in `skel.proposition()` |
| `condition` | the marker *se* |
| `content` | a complement clause: what someone sees, believes, wants. Its verb stays with the context |
| `command` | imperative |
| `simile` | *come*, *quale* propose it; its extent is a question where syntax leaves it open |
| `prophecy` | a future in speech proposes it; a question |

This replaces the four `frame` labels of v1, which could not say that something is denied inside a speech. The
modals *potere*, *dovere* and *volere* are attributes of the event, like tense.

### Limits

No scope of quantifiers (*alcuna*, *ciascuno* are marked, not analysed), no word senses, no allegory. AMR and UNL
are possible export formats, not the store: AMR rests on an English lexicon of senses and leaves out tense in its
standard form, UNL needs a mapping to a vocabulary of its own, and neither has verse coordinates.

## Journey

One table per canto holds the readings that are not properties of a word, by verse range. It is drafted by rules and
questions and then edited by hand. Its columns are settled by the trial.

| Item | Draft | Question |
|---|---|---|
| Where the travellers are | holds until the next change | where the narration offers a place |
| Entrance and exit of a figure | enters where it first acts, speaks or is spoken to in the narration | exits, which are often not told |
| Simile, prophecy | from markers and tense | extent, and whether it is one |
| Scene boundary | where place, figures, speaker or topic change; never inside a sentence | speeches too long without a change |
| Scene title | none | always |

Scenes serve the readers of the results. No earlier step works by scene, and only the lock and the digest depend on them.

## Rules

Rules derive facts from facts, so that a result can name the verses it rests on:

```prolog
present(F, E)    :- arg(E, "subj", F), holds(E, "narration"), figure(F).
relates(X, L, Y) :- event(E, V), arg(E, "subj", X), arg(E, "obj", Y), label(V, "obj", L).
```

- **Presence**: from narrated events, speaking and being addressed, between entrance and exit. The first rule
  is a sketch: a figure of a relative clause such as 13:11 acts in the narration, but not on the stage.
- **Relation labels**: the 31 labels of v1 become rules from verb and role
  ([`verbs.tsv`](interpretations/tables/verbs.tsv)). A verb with several meanings has no label. The verb always remains.
- **Contradictions**: someone speaks after leaving; two places at once; a narrated event of a figure nobody saw enter.
- **Paraphrase check**: facts rendered as plain sentences by code show mistakes of the corpus and of `coref`.

The rules start as plain Python. Whether an engine for Datalog is worth a dependency is decided when they are known.

## Outputs

- `08-kg`: `predicate` carries the label if there is one, with the lemma, role, polarity and context beside it.
- `14-lock`: the facts cut by scene: `location`, `region`, `cast`, `cohort`, `speech`, `refer`, `relations`,
  `simile`. `refer` lists every phrase that differs from the name of its figure.
- `10-topography` is adapted to read places from the journey.
- `15-digest` gets the lock and the verse. It no longer gets the v1 reading, which supplied identities of its own and
  so weakened the proof.

What `dante-dravidian` reads, and whether these formats suit it, is checked once the new flow is complete.

## What belongs to `dante-corpus`

Something moves there if all four hold: it can be checked in the verse or a commentary, readers mostly
agree, it can be written with coordinates or a closed list, and more than one project needs it.

| Item | Proposal |
|---|---|
| Coreference, speakers, addressees | **moved**: [`coref/`](../dante-corpus/coref/README.md), in preparation |
| Events with figures filled in (stage A below) | moves once `coref` is part of the corpus: a join of two layers |
| Markers of similes and the clause they govern | likely moves: syntax |
| What *qui*, *quivi*, *là* point to | likely moves: rows of `coref`, and evidence for the place of the travellers |
| Place of the travellers, presence, prophecy, scenes | stays: readings of the story |
| Relation labels, rules, topography, graph, lock, digest | stays |

## Stages

| Stage | Content | Method |
|---|---|---|
| A | events, arguments, attributes, contexts that syntax gives | code |
| B | the journey | rules and few questions |
| C | presence, relations, checks, `08-kg`, `14-lock` | rules |
| D | word senses, semantic roles | put off; verb by verb if a use calls for it |

### Order of work

1. `dante-corpus`: the `coref` layer for all cantos, in its branch `coref`
   ([plan](../dante-corpus/coref/PLAN.md)). Nothing is built here until it is merged, except the trial on
   *Inferno* 1, 5 and 13 that is one of its conditions.
2. Stage A on *Inferno* 13. Settle the notation. Then *Inferno* 1 and 5.
3. Stages B and C on the same three cantos, up to the lock.
4. All cantos; `15-digest`.
5. Cutover: v1 passes `01`–`07`, `09`, `11`–`13` and their code go. Then `dante-dravidian`.

### How it is judged

- **Facts and journey**: about 95% right against the verse and the commentaries in `../dante-la-el/texts/`, on a
  canto that was not used to develop the rules.
- **Relations**: v1 edges without a counterpart are read in the verse; either they or the rules are wrong.
- **Scenes**: boundaries that differ from `01-scenes` are read in the verse. The v1 partition is no key.
- **Lock**: compared with [`ref/inferno-01.toml`](ref/inferno-01.toml) by verse.
- **Digest**: conformance at least 99.5%, as in v1.

## When the corpus changes

Facts, rules and outputs are rebuilt, which takes seconds. The journey keeps the words at its coordinates, so
that a change of the text is noticed; rows that no longer fit are listed, not dropped. Only the digest and
the region boundaries cache model output, by the content they were given. This settles
[`KG-PROBLEM.md`](KG-PROBLEM.md).

## Present code

| Path | State |
|---|---|
| `dante_analyze/assembly.py`, `interpretations/assemble.py` | figures, events, speech and presence from answer files; to be rewritten to read `coref` tables and give facts (stage A) |
| `dante_analyze/corpus_adapter.py` | one canto by position; tells what is pointed at |
| `interpretations/tables/verbs.tsv` | relation labels, a draft |
| `interpretations/corrections/inferno/13.tsv` | used by the present assembly; its content is in the `coref` table |
| `interpretations/inferno/01.jsonl` | run 1 of the first redesign; nothing reads it |
| numbered directories | v1, untouched until cutover |

## Settled by experiment

On *Inferno* 1 and 5, against an answer key:

- **Independent calls** are better than one running conversation, which joined Francesca and Paolo with "the lustful".
- **No prose reading** is needed: with and without it, the same figures were right.
- **Links of syntax**: 38 right, none wrong.
- *Inferno* 13, not seen before, had 80% of its positions right, against 95% in the cantos used for development.

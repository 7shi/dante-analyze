# Re-architecture: a formal account of the poem over `dante-corpus`

**Status (2026-12-25)**: a design on hold. It is reviewed as a whole once the `coref` layer of `dante-corpus` is
complete, and only then is it decided whether and how to go on, stage A included. Until then nothing is built here.
[Coming back](#coming-back-after-coref) says how.

The v1 pipeline (`01-scenes` to `15-digest`) is complete and stays until the new
flow replaces it. The first redesign (two scene-wide model calls) is closed and removed; its results are in
[`interpretations/RESULTS.md`](interpretations/RESULTS.md), its code and the long design document in commit `3020d9b`.

## Coming back after `coref`

**Start**

1. In `../dante-corpus`, see that the pull request of the branch `coref` is merged, and work with its `main`.
   `coref/PLAN.md`, or what became of it in `docs/`, says what the layer holds, how right it is, and how it is read.
2. Here, `git switch rearchitecture && uv sync`. Read this document, then
   [`experiments/lean/`](experiments/lean/README.md) and [`14-lock/README.md`](14-lock/README.md).
3. Expect that `tests/test_assembly.py` fails: the assembly reads the answer files of the generator, which may have moved.

**Working rules**: model runs are started by the maintainer, who gets the full command; commits only when told, without a
`Co-Authored-By` line; pushes likewise. `../dante-la-el` is only read.

**To decide, before anything is built**

| Question | What speaks for doubt |
|---|---|
| Is a fact base needed at all? | With `coref` in the corpus, `skel` and an API that joins them already say who does what to whom. What remains is contexts, the journey and rules |
| Where does stage A go? | It is a join of two layers of the corpus, so it may belong there, or be no more than a function |
| Is Lean worth its cost? | It adds a toolchain and a second language. Its gain lies in the rules and checks, so it depends on how many there are |
| What does a translation need? | It is the main purpose. The [translation trial](#translation-trial) could come first and show it, before a format is chosen |
| Which outputs stay? | `08-kg`, `14-lock` and `15-digest` were shaped by v1. A translation that reads the corpus directly may need less |
| Which parts of the journey are worth having? | Each needs questions and correction for 100 cantos |
| What happens to the present assembly? | Its input format ends with `coref`; its rules for presence and companies may still be of use |

The rest of this document is the proposal to be reviewed.

## Goal

**Translation is the main purpose** of `dante-corpus` and this repository together: whoever translates the poem, by hand, by
rule or with a model, should find settled what the Italian leaves to the reader. The graph and other uses come from the same
data.

To that end, say in a formal language *who did what to whom, where, and on whose word*, for all 100 cantos, and derive
from it what others use. The language is a small DSL embedded in
[Lean](https://lean-lang.org/) ([below](#facts)): the poem is written down as facts, and what follows from them as rules.

```lean
-- che cacciar de le Strofade i Troiani
event 11/2 "cacciare" (subj: Arpie, obj: Troiani) in narration
```

| Output | Role |
|---|---|
| Fact base, in the DSL | main product: events, figures, contexts, places and presence as facts with verse coordinates |
| `08-kg` | the graph of figures: nodes and edges written out from the facts |
| `14-lock` | who, where and to whom per scene, for translation. Identity only, never meaning or paraphrase |
| `15-digest` | verification: can a scene be retold correctly from the lock? |

`dante-corpus` stops short of AMR and UNL and offers `skel` with `skel.proposition()` (tense, mood, voice, polarity,
clause links) as a light formalization. Of what is missing there, coreference becomes its `coref` layer.
This repository adds contexts, the course of the journey, and rules of inference.

**The facts alone are not enough to translate from.** They hold events and figures, not adjectives, adverbs, the modifiers of
nouns or the order of words. A translation gets the syntax of the corpus and the facts together, joined by verse coordinates.
The facts do not repeat what the corpus has.

## Flow

```text
dante-corpus              sentences, arguments, figures, speakers
                          ▼
[1] Facts (code)          events, arguments, contexts, written as Lean files
                          ▼
[2] Journey (LLM + hand)  places, entrances and exits, similes, prophecies, scenes ◄── the only stored readings
                          ▼
[3] Rules (Lean)          presence, relations, contradictions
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

An event is an individual, and its arguments, attributes and context are stated about it (Neo-Davidsonian style). Facts are
**data in a DSL embedded in Lean**, which Python writes from the corpus, one file per canto:

```lean
def pier := speech .PierDellaVigna narration

def canto13 : List Event := [
  -- che cacciar de le Strofade i Troiani
  event 11/2 "cacciare" (subj: Arpie, obj: Troiani) in narration,
  -- ma non però ch'alcuna sen rivesta
  event 104/7 "rivestire" (subj: souls) in negated pier ]
```

The notation is a draft, to be settled by the trial on *Inferno* 13.

- **Predicates are verb lemmas**, which can be checked in the verse. Senses are not chosen.
- **Roles are syntactic.** The subject of a passive is turned into the object, and its agent into the subject.
  Agent, theme and the like are not assigned.
- **A figure** is its canonical name, or the coordinate of its first noun phrase when it has none
  (*Inf.* 13:131.4). A made-up name varies between cantos and joins people who are not the same. For display the
  words of the verse are used.
- **Things** (*tristo annunzio*) are arguments by coordinate and take no part in rules about figures.
- **A pair or crowd** is a figure with members.

### Why Lean

Written with a syntax of our own, the facts read like a DSL, and Lean supplies what we would otherwise have to build: parser,
checker, and a language for the rules. In a [trial](experiments/lean/README.md):

- a misspelt figure, an unknown role and a context put together wrongly did not compile, and the message named the place;
- a rule in the same language gave *Arpie chases Troiani* with its verse;
- four cantos of 149 to 202 predicates, with coordinates in place of figures, took about 3 seconds each.

Besides, properties of the rules can be proved, for instance that what is denied or only said is never taken for what the
poem tells.

- **Facts are data, not axioms.** Lean does not notice when axioms contradict each other, and then anything can be proved.
  As data, contradictions are found by a check and listed. The poem is also full of lies, hearsay and denials, which must
  not be asserted. A passage can still be turned into a proposition where something is to be proved about it.
- **Text and commentary are layers.** Only the literal text is written here. An allegorical reading could be added on top, one
  for each commentator, without touching it.
- **Python stays** for reading the corpus, asking the model and writing `08-kg` and `14-lock` from what Lean prints.
- **Cost**: Lean has to be installed, in a version fixed by a `lean-toolchain` file. No library beyond Lean itself is
  planned.

### Contexts

An event does not simply hold. It holds *in a context*, and contexts are nested: in 13:104 above, a denial inside a
speech of Pier della Vigna, inside the narration.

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

No scope of quantifiers (*alcuna*, *ciascuno* are marked, not analysed), no word senses, no allegory.

### Why not AMR, UNL or Lojban

All three are ready-made languages for the meaning of sentences, and Lojban counts here as one of them. They are not used, for
these reasons:

- **They ask for decisions the verse does not make.** AMR needs a sense for each verb from PropBank, a lexicon of English;
  UNL needs concepts of its own vocabulary and semantic roles; Lojban needs a root with its fixed places, and invites a
  choice between four kinds of cause for a plain *ché*. Such choices are interpretations by a model, hard to check in the verse.
  Here verbs stay lemmas and roles stay syntactic, both from the reviewed corpus.
- **They would replace what is already there.** `skel`, `skel.proposition()` and `coref` give predicates, arguments, tense,
  polarity and figures. A translation into another language of meaning would do that work again, with new mistakes.
- **They lose or lack what is needed.** Standard AMR leaves out tense and number. None of them has verse coordinates, so a
  statement could not be traced back to its words without additions.
- **They describe sentences, not a work.** The same figure over a canto, where the travellers are, and who is present lie
  outside AMR and UNL as such.
- **They do not check content.** AMR and UNL state, but nothing follows from the statements, and nothing says that two of
  them conflict. Lojban rests on predicate logic and can express rules, but has no standard tool that runs or checks them, so
  it would have to be translated into something like Lean anyway. Rules and checks are the use of a formal account here.

They remain possible as export formats, if someone needs them, once senses have been chosen (stage D). Lojban has a use of its
own, as a [language to translate into](#translation-trial).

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

Rules are functions in Lean that derive facts from facts. A result names the verses it rests on:

```lean
def relations (es : List Event) : List (Figure × String × Figure × Pos) :=
  es.filterMap fun e => do return (← e.arg .subj, ← label e.verb, ← e.arg .obj, e.pos)
```

- **Presence**: from narrated events, speaking and being addressed, between entrance and exit. Being
  the subject of a narrated event is not enough: a figure of a relative clause such as 13:11 acts in the narration, but not
  on the stage.
- **Relation labels**: the 31 labels of v1 become rules from verb and role
  ([`verbs.tsv`](interpretations/tables/verbs.tsv)). A verb with several meanings has no label. The verb always remains.
- **Contradictions**: someone speaks after leaving; two places at once; a narrated event of a figure nobody saw enter.
- **Paraphrase check**: facts rendered as plain sentences by code show mistakes of the corpus and of `coref`.

Checks of consistency run when the files are compiled, and what they find is listed rather than stopping the build, since it
may be the poem, the corpus or the rule that is odd.

## Outputs

- `08-kg`: `predicate` carries the label if there is one, with the lemma, role, polarity and context beside it.
- `14-lock`: the facts cut by scene: `location`, `region`, `cast`, `cohort`, `speech`, `refer`, `relations`,
  `simile`. `refer` lists every phrase that differs from the name of its figure.
- `10-topography` is adapted to read places from the journey.
- `15-digest` gets the lock and the verse. It no longer gets the v1 reading, which supplied identities of its own and
  so weakened the proof.

### Translation trial

A few verses are translated into Lojban **by rule**, from the corpus and the facts, as a model case for other languages. It
is not a store of meaning here but a target, and a strict one:

- A parser (`camxes`) decides whether a sentence is well-formed, so nobody has to judge the grammar.
- There is no inflection or agreement, so the trial shows whether the structure gets across and nothing else.
- Speech, denial, clauses of content and pronouns each have a fixed expression, to be compared with the contexts and `coref`.
- *We* with and without the listener are different words, as in Dravidian languages. `coref` has to supply the difference.

**The result is the list of places where the rules could not choose**: what is missing in the corpus, in `coref` or here. The
translation itself matters less, and the whole poem is not the aim. *Inf.* 1:1–3 is one of the passages, since a translation
of it made with a model exists to compare with; the others come from *Inf.* 13, with speech, denial and *we*.

It needs a table from lemmas to Lojban words for these verses. Where a verb has several meanings, the sense has to be chosen,
which is the first real use of stage D. The trial says nothing about agreement, politeness, natural order, style or metre;
those are left to `dante-dravidian`.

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

1. `dante-corpus`: the `coref` layer for all cantos, in its branch `coref` ([plan](../dante-corpus/coref/PLAN.md)).
   **Then this document is reviewed.** The steps below are the present proposal, not a decision.
2. Stage A on *Inferno* 13. Settle the notation in Lean. Then *Inferno* 1 and 5.
3. Stages B and C on the same three cantos, up to the lock.
4. The [translation trial](#translation-trial), and what it shows to be missing.
5. All cantos; `15-digest`.
6. Cutover: v1 passes `01`–`07`, `09`, `11`–`13` and their code go. Then `dante-dravidian`.

### How it is judged

- **Facts and journey**: about 95% right against the verse and the commentaries in `../dante-la-el/texts/`, on a
  canto that was not used to develop the rules.
- **Relations**: v1 edges without a counterpart are read in the verse; either they or the rules are wrong.
- **Scenes**: boundaries that differ from `01-scenes` are read in the verse. The v1 partition is no key.
- **Lock**: compared with [`ref/inferno-01.toml`](ref/inferno-01.toml) by verse.
- **Translation trial**: every place where a rule could not choose is explained, and either supplied or left open on purpose.
- **Digest**: conformance at least 99.5%, as in v1.

## When the corpus changes

Facts and outputs are rebuilt, which takes seconds for a canto and minutes for all. The journey keeps the words at its coordinates, so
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
| `experiments/lean/` | trial of the DSL |
| numbered directories | v1, untouched until cutover |

## Settled by experiment

On *Inferno* 1 and 5, against an answer key:

- **Independent calls** are better than one running conversation, which joined Francesca and Paolo with "the lustful".
- **No prose reading** is needed: with and without it, the same figures were right.
- **Links of syntax**: 38 right, none wrong.
- *Inferno* 13, not seen before, had 80% of its positions right, against 95% in the cantos used for development.

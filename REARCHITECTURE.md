# Re-architecture: from the corpus to a translation

**Status (2026-12-31)**: the analysis over `dante-corpus` is complete for all 100 cantos, and the fifteen passes of v1 are
[removed](OVERVIEW.md#what-became-of-v1). Next is the [translation trial](#translation-trial). Its plan is a proposal and nothing of it is begun.

## Goal

**Translation is the main purpose** of `dante-corpus` and this repository together: whoever translates the poem, by hand, by
rule or with a model, should find settled what the Italian leaves to the reader: who did what to whom, on whose word, where, and who is
there. *Inf.* 13:104 *ma non però ch'alcuna sen rivesta* reads:

```text
104.7 rivestire (subj: one of «l'anima feroce» (94)) [present subjunctive · negative] said by Pier della Vigna > wish > negated
```

**Events alone are not enough to translate from.** They leave out adjectives, adverbs, the modifiers of nouns and the order of
words. A translation gets the syntax of the corpus and the events together, joined by coordinates.

## Flow

```text
dante-corpus      sentences, arguments, figures, speakers;
                  events with contexts, graph of figures, presence
                          ▼
journey (code)    where the travellers are, who comes and goes     ◄── exceptions, by hand
                          ▼
scenes (code)     cut by the journey
                          ▼
view (code)       what each scene holds                            ◄── regions, by hand
                          ▼
translation       the trial, then `dante-dravidian`
```

Only the two tables by hand are stored. Everything else is computed when it is asked for, and no model is used.

Principles:

1. What the corpus states is never asked of a model. Code does not guess what the corpus leaves open.
2. A model answers one narrow question per call, with a letter and the deciding line.
3. A draft goes in and is corrected. There is one table, not answers and corrections side by side.
4. Every statement leads back to a verse. About 95% right is enough before correction.
5. A mistake of the corpus found on the way is corrected there, not worked around here.
6. New work is not built beside outputs whose fate is open.

## Events, graph and presence

They are views of `dante-corpus`, described in [events](../dante-corpus/docs/EVENTS.md) and [graph](../dante-corpus/docs/GRAPH.md). In Python:
`canto("inferno", 5).events()`, `.graph()`, `.presence()`. A third of all events are neither told by the poet nor claimed by a speaker, but
wished, denied, compared or the like, so whoever uses them has to look at the contexts.

## Journey

Computed by `dante_analyze/journey.py`, **by rules with a list of exceptions**. An exception names a verse or a range, how the verse
begins, what holds there and why. `--check` reports those whose verse reads otherwise and those that change nothing. If the same
exception comes again and again, the rule is mended instead.

| Item | Rule | Exceptions are needed for |
|---|---|---|
| Where the travellers are | they go, are brought or are somewhere, told by the poet or said by one of them about what has happened; it holds until the next change, also into the next canto | places that the verse only describes, names a few verses later, or does not name |
| Who comes and goes | on stage from the first verse that shows a figure; it goes where the verse says so | groups that come without a word; those who leave without a verb of going; dreams and carvings |

The guide, and Stazio from *Purg.* 21 to 33, are with Dante by convention, since the verse seldom says so.

There are 200 exceptions: 62 in the *Inferno*, 90 in the *Purgatorio*, 48 in the *Paradiso*. Without them the rules find about 60% of the
boundaries ([measurements](interpretations/README.md#how-far-the-rules-go)), so a reader has gone through every canto. No commentary was consulted for the
boundaries: they are one reading.

`presence()` also counts figures of a story that the narration tells, such as the Trojans of *Inf.* 13:11, since nothing in the grammar tells
them apart. They do not speak with the travellers, so they cut no scene and are listed as `others`.

## Scenes

A scene is a stretch of verse to translate, check or cite, with its place and figures. Events, graph and journey carry verses only, no scene
number, so a boundary can be moved without a new analysis. There are two levels, so that a change of scene is not mixed up with a cut made for length:

| | Scene | Section of a scene |
|---|---|---|
| Cut where | the place changes, or a main figure comes or goes | the topic turns, or another speaks |
| Applied to | the whole canto | only scenes that are too long |
| State | made: 172 in the *Inferno*, 140 in the *Purgatorio*, 86 in the *Paradiso* | **not made**; places where another speaks are listed as `turns` in scenes of 36 verses or more |

- A boundary falls at the end of a sentence and records its reason.
- **A main figure** is one who speaks with the travellers or does something to them, or who has a name and speaks near them. One of a
  group that is there already does not begin a scene.
- Length plays no part. A scene may be a whole canto (*Par.* 6) or three verses (*Inf.* 8:76–78).

**The view** (`dante_analyze/view.py`) shows for each scene the place, the region and its souls, who is on stage, who is seen in a dream, a vision or a
carving (`aside`), who is only mentioned, and in the order of the verse who does what and who speaks to whom. What is said in a quote stands under
the quote, as a claim of its speaker. The region comes from a table by hand, which names the verses it rests on.

## Translation trial

A few verses are translated into Lojban **by rule**, as a model case for other languages. Lojban is not a store of meaning
here but a target, and a strict one:

- A parser decides whether a sentence is well-formed, so nobody has to judge the grammar.
- There is no inflection or agreement, so the trial shows whether the structure gets across and nothing else.
- Speech, denial, clauses of content and pronouns each have a fixed expression, to be compared with the contexts and `coref`.
- *We* with and without the listener are different words, as in Dravidian languages.

**The result is the list of places where the rules could not choose**, that is, what is missing in the corpus or here. The translation itself
matters less, and the whole poem is not the aim. The trial says nothing about agreement, politeness, natural order, style or metre; those are left to `dante-dravidian`.

### Proposed plan

**Passages**, 18 verses:

| Verses | What they try |
|---|---|
| *Inf.* 1:1–3 | the narration, *nostra vita* of everybody, a passive, modifiers of nouns |
| *Inf.* 13:25–33 | three clauses of content in one another (*Cred' ïo ch'ei credette ch'io credesse*), a condition, two speeches, a tree that is somebody |
| *Inf.* 13:103–108 | *we* without the listener, denial and wish, *one of* a group, future, *qui* |

**Steps**

1. **Words by hand**: a table from lemma and sense, by the `sense_id` of the [lexicon](../dante-corpus/resources/glossary/lexicon.tsv), to a Lojban word, and
   which of its places the subject, the object and the others fill.
2. **Rules in Python**: from the syntax, the events and `coref` of a sentence to Lojban. Where they cannot choose they do not guess, but
   write a gap with its coordinate and kind.
3. **The parser** on every sentence. One written in JavaScript runs on the Node.js that is installed; it has to be downloaded once, which is asked for first.
4. **The gaps sorted**: the corpus lacks it; it belongs here; it is a matter of the target language; the verse itself leaves it open.
5. **A passage not used before**, chosen when the rules are done, to see how many new gaps come up.

It lives in `experiments/lojban/`, and no model is used. It is done when every sentence either parses or has its gaps listed, and every gap is
explained and sorted. What the corpus lacks is then supplied there, if a second language would need it too.

**Gaps to expect**, from looking at the data of these verses:

| Verse | Question | What there is |
|---|---|---|
| 1:2 *mi ritrovai* | found again, or found himself there? | the lexicon has one sense, *to find again, to recover, to retrace* |
| 1:1 *nostra* | everybody, so the listener too | `coref` says `(anyone)`: enough |
| 13:27 *per noi* | with the listener or without, and who is that in a thought? | `coref` says Dante and his company; the rest is not said |
| 13:27 *per noi*, 13:103 *per nostre spoglie* | because of, or for the sake of? | prepositions have no sense |
| 13:33 *'l tronco suo* | the trunk cries, but Pier della Vigna speaks | `coref` gives the figure, `morph` the noun; which one to translate is not said |
| 13:103 *verrem* | *we* is the class of these souls, the speaker among them | the figure and the first person plural have to be combined |

## Open

| Question | When it is taken up |
|---|---|
| Sections of long scenes: 41 scenes of the *Inferno*, 46 of the *Purgatorio* and 44 of the *Paradiso* have 36 verses or more | when a translation needs smaller stretches. Speakers are computed; only turns of topic would take a question or a reader |
| Titles and summaries of scenes | when someone reads them. A model would write them, one question each |
| Contradictions, such as someone who speaks after leaving | not checked yet; to be written as a rule if the trial or a reader finds one |
| Prophecies marked as such | when a translation needs it |
| A scene for *Purg.* 6:76–151, the invective against Italy | noted as a turn, since nothing happens on the journey |

## What belongs to `dante-corpus`

Something moves there if all four hold: it can be checked in the verse or a commentary, readers mostly
agree, it can be written with coordinates or a closed list, and more than one project needs it.

| Item | State |
|---|---|
| Coreference, speakers, addressees, subjects of infinitives, what *qui* and *là* mean, names of groups and places | [there](../dante-corpus/docs/COREFERENCE.md) |
| Events, contexts, graph of figures, presence, and the relation labels of verbs | [there](../dante-corpus/docs/EVENTS.md) |
| Where the travellers are | made here first, since a table is needed. What rules can take from the annotations may follow |
| Entrances and exits, contradictions, scenes, titles, view by scene | here: they take a judgement about the work |

## Order of work

1. ~~Events, contexts, graph and presence, in `dante-corpus`.~~
2. ~~The journey, the scenes and the view of all cantos; removal of v1.~~
3. **Next**: the [translation trial](#translation-trial), once its plan is agreed.
4. What the trial shows to be missing, in the corpus or here.
5. `dante-dravidian`, which read the output of v1, is connected to the view and the corpus.

**Working rules**: model runs are started by the maintainer, who gets the full command. Commits and pushes only when told.
`../dante-la-el` is only read. When the corpus changes, everything is computed anew; `--check` and the tests show exceptions that no longer fit.

## Decisions about formal languages

### Lean is put off

The proposal was to write the facts in a small DSL embedded in Lean, with the rules as Lean functions. The
[trial](experiments/lean/README.md) went well: mistakes in names, roles and contexts did not compile, and a canto took three
seconds. It is put off all the same. Names and roles now come checked out of the corpus, facts are no longer written by hand or
stored, and the rules so far are short and are tested in Python. A second language and toolchain would add cost and no check.

It is taken up again if the rules begin to depend on one another, if contradictions have to be found among many of them, or if
something is to be proved, such as that what is only said never comes out as told. Facts would then be written out as data, never
as axioms, since the poem is full of lies and hearsay.

### Why not AMR, UNL or Lojban

All three are ready-made languages for the meaning of sentences. They are not used to hold the events:

- **They ask for decisions the verse does not make**: AMR a sense for each verb from an English lexicon, UNL concepts and semantic
  roles, Lojban a root with fixed places. Such choices are hard to check in the verse.
- **They would replace what is there.** The corpus gives predicates, arguments, tense, polarity and figures, reviewed.
- **They lose or lack what is needed.** Standard AMR leaves out tense and number, and none has verse coordinates.
- **They describe sentences, not a work**, and do not check content. Lojban can express rules, but no standard tool runs them.

They remain possible as export formats once senses are chosen. Lojban has a use of its own, as a language to translate into.

## Settled by experiment

- **Independent calls** are better than one running conversation, which joined Francesca and Paolo with "the lustful".
- **No prose reading** is needed: with and without it, the same figures were right.
- **Rules made from a few cantos lose on the next one**: 88% on *Inf.* 26 against almost all in the cantos they came from. Every
  measurement needs a canto not used before.
- **Reading events finds mistakes of the corpus** that its own checks do not: seven were corrected on the way, such as *gravi*
  (*Inf.* 13:56), taken for an adjective, and *se* attached to the main clause.
- **Comparing with v1 found more of them.** v1 was more often wrong than the corpus, but where the two differed the corpus was
  corrected in subjects and objects that were exchanged, subjects inherited from the wrong clause, groups and places without
  their name, and four adverbs of place. All 1,222 speakers of the quotes held.

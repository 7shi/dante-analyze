# Re-architecture: who does what, and on whose word, over `dante-corpus`

**Status (2026-12-30)**: v1 is being tidied up. What `dante-corpus` or another output holds has been removed;
[four directories](#what-is-left-of-v1) are left. Events, contexts and presence are read off the corpus by code. Next are the
[graph of figures](#graph-of-figures), the [journey](#journey) and the [scenes](#scenes) made from both. They replace `08-kg`,
`01-scenes` and `14-lock`. The graph is begun. The [translation trial](#translation-trial) is **on hold** until then.

The first redesign (two scene-wide model calls) is closed and removed. Its results are in
[`interpretations/RESULTS.md`](interpretations/RESULTS.md), its code and the long design document in commit `3020d9b`.

## Decided

| Question | Decision | Why |
|---|---|---|
| What comes first? | Tidying up v1, which includes the graph, the journey and the scenes in place of `08-kg`, `01-scenes` and `14-lock`. Then the translation trial | New work is not built beside outputs whose fate is open |
| How does a v1 pass go? | Compared with the corpus first, then removed, one at a time | The comparison finds mistakes of the corpus |
| Is a fact base needed? | As a function, not as files | All 17,643 predicates of the poem are read in about a minute. Stored facts would only be a copy that can go stale |
| Where do events and contexts go? | Here | The knowledge graph is developed here. The module uses the public API of the corpus alone, so a part can still move |
| Are scenes an input? | No, they are [made last](#scenes), from the graph and the journey, on two levels | Then a boundary can say why it is there, and can be moved without a new analysis |
| Is Lean worth its cost? | [Not yet](#lean-is-put-off) | There is no rule so far that Python does not state as well |
| What does a translation need? | Found out by the trial | It is the main purpose, and it shows what is missing |
| Which parts of the journey? | Two: where the travellers are, and who comes and goes | They are what scenes are cut by. The rest waits for a use. Similes no longer need a question |

## Goal

**Translation is the main purpose** of `dante-corpus` and this repository together: whoever translates the poem, by hand, by
rule or with a model, should find settled what the Italian leaves to the reader. The graph of figures comes from the same data.

To that end, say for each predicate *who did what to whom, and on whose word*, for all 100 cantos, and add where it happens and
who is there. *Inf.* 13:104 *ma non però ch'alcuna sen rivesta* reads:

```text
104.7 rivestire (subj: one of «l'anima feroce» (94)) [present subjunctive · negative] said by Pier della Vigna > wish > negated
```

**Events alone are not enough to translate from.** They leave out adjectives, adverbs, the modifiers of nouns and the order of
words. A translation gets the syntax of the corpus and the events together, joined by coordinates. What the corpus has is not
repeated.

## Flow

```text
dante-corpus              sentences, arguments, attributes of clauses, figures, speakers
                          ▼
[1] Events (code)         arguments with their figures, contexts            built
                          ▼
[2] Journey (LLM + hand)  where the travellers are, who comes and goes ◄── stored readings
                          ▼
[3] Rules (code)          presence, graph of figures, contradictions        first two begun
                          ▼
[4] Scenes (code + LLM)   scenes, and sections of the long ones        ◄── titles and turns of topic are stored
                          ▼
[5] Output (code)         a view by scene; what a translation asks for
```

Principles:

1. What the corpus states is never asked of a model. Code does not guess what the corpus leaves open.
2. A model answers one narrow question per call, with a letter and the deciding line.
3. A draft goes in and is corrected. There is one table, not answers and corrections side by side.
4. Everything but the journey and the answers about scenes is rebuilt from the corpus at any time.
5. Every statement leads back to a verse. About 95% right is enough before correction.
6. A mistake of the corpus found on the way is corrected there, not worked around here.

## Events

[`dante_analyze/events.py`](dante_analyze/events.py):

```bash
uv run python -m dante_analyze.events inferno 13 --verses              # verse by verse
uv run python -m dante_analyze.events inferno 5 --figure Francesca     # one figure
uv run python -m dante_analyze.presence inferno 5                      # who is shown, who is only mentioned
```

An event is an individual, and its arguments, attributes and contexts are stated about it (Neo-Davidsonian style).

- **Predicates are verb lemmas**, which can be checked in the verse. Senses are not chosen.
- **Roles are syntactic**, as in `skel`. Agent, theme and the like are not assigned. Only `Event.pairs()` turns a passive around.
- **A figure** has the id of `coref`: its canonical name, or a position in the canto. Pairs and companies are several figures.
- **Things** are arguments like persons. A rule about persons has to ask what a figure is.
- **Tense, mood, modals, voice** are attributes, from `skel.proposition()`.
- **A quote is an act of its own** (`Events.sayings`): who speaks to whom, from the speaker and addressee of the corpus, in the contexts
  of the verb that brings it in. *Non disse Cristo* (*Par.* 29:109) is `negated`. Its pairs have the label `speaks-to`.

### Contexts

An event does not simply hold. It holds *in contexts*, listed from the outermost in. Without any, the poet tells it as having
happened (`told`). With speech alone, a figure says so (`claimed`).

| Kind | Decided by |
|---|---|
| `speech` | the quotes around it, each with its speaker |
| `negated` | *non*, *né*, *nessun*; also *sanza* with an infinitive |
| `condition` | *se* before a clause beside another. *Se* before a clause that is an object is "whether", thus `content` |
| `hypothetical` | conditional mood |
| `command`, `wish` | imperative, and *non* with an infinitive; subjunctive of a main clause |
| `aim` | *per*, *a*, *perché*, *acciò che*, *sì che* where the mood leaves open whether it comes about |
| `content` | a clause that completes a verb, with the verb and **whose** view it is: its subject, or the *mi* of *mi piace*. Not after *fare*, *vedere*, *cominciare* and the like, which say that it is done |
| `compared` | the picture of a simile: *come*, *quale*, *quanto*. Not *come* for "how", "when", "the more", nor *come vedi* |

This replaces the four `frame` labels of v1, which could not say that something is denied inside a speech.

How contexts pass on was the harder part. The first draft (`tmp/coref/probe.py`) let them stop at relative clauses, and pictures
of similes came out as facts:

- A clause that completes a verb or stands under it inherits everything. A coordinate clause inherits what stands over both.
- A relative clause inherits only the simile, unless it is subjunctive: *non vedea persona che 'l facesse* denies the doing too.
- Clauses of time, place and reason in the indicative are taken for granted: *quando li alti versi scrissi* is not part of
  the condition beside it.

**Measured** by reading each event in its verse, without commentary. Both cantos were read before any rule was made from them:

| Canto | Events | Wrong contexts | Right |
|---|---|---|---|
| *Inf.* 26, after rules from *Inf.* 1, 5 and 13 | 177 | 21, of which 14 in two similes | 88% |
| *Purg.* 3, after rules from *Inf.* 26 | 185 | 9 | 95% |

*Purg.* 3 meets the aim, but it is one canto and one reader. *Paradiso*, with its long periods of argument, has not been
measured.

| | Events | Told by the poet | Said, and claimed as true | In other contexts |
|---|---|---|---|---|
| *Inferno* | 6,072 | 2,179 | 1,876 | 2,017 |
| *Purgatorio* | 6,098 | 2,146 | 1,853 | 2,099 |
| *Paradiso* | 5,473 | 1,437 | 2,125 | 1,911 |

A third of all events are neither told nor claimed. In v1 they could pass for facts.

Of the 1,222 quotes, 1,119 are told by the poet, 53 are claimed by a speaker and 50 stand in other contexts, such as *come dicesse*. Read in
their verses, two of the 50 are wrong: at *Par.* 16:33 and 17:34 *non* and *né* deny how it is said, not that it is.

### What it does not cover

- *Sì ... che non* with a subjunctive is marked `aim`, though it can state a result (*Inf.* 1:44).
- The scope of a denial over several clauses, and of *alcuno* and *ciascuno*, is not analysed.
- *Vero è che*, *dico che* stay `content` though the speaker stands behind it.
- A prophecy is a claim in the future tense. Whether it counts as one is left to the reader.
- Relations that v1 had and events lack: who the poet calls upon outside a quote (*O buono Appollo*), who someone is said to be (*tu se' lo mio maestro*), and what a simile likens to what.
- No word senses, no allegory.

## Journey

One table per canto holds the readings that are not properties of a word, by verse range. It is drafted by rules and
questions and then edited by hand. It is made after the graph, and the scenes are
cut by it. Not begun.

| Item | Draft | Question |
|---|---|---|
| Where the travellers are | holds until the next change; what *qui*, *quivi*, *là* mean is in `coref`, all 778 adverbs read beside v1 | where the narration offers a place |
| Entrance and exit of a figure | from `presence.py` | exits, which are often not told; and whether a narrated event is on the stage or a story |

Until then the only list of places is the `location` and `region` of `14-lock`. It is a poor start for this table: 1,494 of
the 1,796 scenes only carry a setting on, and the *Paradiso* has eight regions, one of them called *ella*. Nouns for a named place
(*questa palude*, *Inf.* 9:31, the Stige) mostly have no row in `coref` unless an adverb points to them.

The second question is needed. `presence.py` counts the Harpies of *Inf.* 13:10 as shown, rightly, but also the Trojans whom they
once chased (13:11), who are only part of a story that the narration tells.

**Measured** against `11-presence` of v1 before that was removed (2026-12-30): of 4,284 verdicts on a figure in a scene that
both have, 3,807 agree. Of the others, 60 were drawn that no rule was made from and read in the verse: `presence.py` was right in 28 and v1 in 32, so about 6% and
5% of all are wrong. Of the mistakes of `presence.py`, about half are such stories and comparisons, and half are figures who are there
but are only spoken of (*Tesifón è nel mezzo*, *Inf.* 9:48). Who the figures are, v1 often had wrong where the corpus is right.

**Put off**: the marking of prophecies.
**Dropped**: a question for the extent of similes, since syntax gives it.

## Rules

Functions over events, each result with the verse it rests on.

- **Presence**: begun, see above. With entrances and exits it will give ranges.
- **Relations**: `Event.pairs()`, labelled by verb and role ([`verbs.tsv`](interpretations/tables/verbs.tsv), the 31 labels of
  v1). A verb with several meanings has no label, and the lemma always remains.
- **Contradictions**: someone speaks after leaving; two places at once. They need the journey.

### Graph of figures

[`dante_analyze/graph.py`](dante_analyze/graph.py), to replace `08-kg`. It is computed on each call, for all cantos in about half a
minute, and has no directory. New parts have names without a number: the flow above gives the order.

```bash
uv run python -m dante_analyze.graph inferno 5 --figure Francesca      # one figure in a canto
uv run python -m dante_analyze.graph --figure Ulisse                   # in the whole poem
```

An edge has two figures, verb or noun, role, label if any, contexts, speaker and verse. There are 5,182:

| Edge | Number | From |
|---|---|---|
| Verb with two of its arguments | 2,915, 1,303 of them with a label | `Event.pairs()` |
| Who speaks to whom | 1,243 | `Events.sayings` |
| Whom the poet calls upon | 51 | a vocative outside of any quote: *O muse*, `Events.calls` |
| Who tells whom to do or not to do something | 693 | an imperative, in a quote or of the poet. Order, request or prayer is not told apart |
| What someone is to someone | 280 | a noun with *di* or a possessive: *lo mio maestro*, *figliuol d'Anchise*, *Abèl suo figlio* |

**Measured**: all 34 verb and speech edges of Francesca (*Inf.* 5) and Ulisse (*Inf.* 26) were read in the verse and held but for one label.
So did 40 edges of nouns and 35 of imperatives drawn from the whole poem. Of the 55 edges of `08-kg` for these two figures, 28 were in
the graph before imperatives and nouns were added, 3 have a place or a thing at one end, 8 are part of a saying, and 16 are missing.

Then all 985 edges of Virgilio but the quotes were read in the verse (he has 1,520 now, 489 of them quotes). They showed a clause taken for the
person who stands in it (*disse a me: «Elli stessi s'accusa»*), pictures without a sign of it (*com' om che torna*, now `compares`),
and persons after an adverb of place left out (*Vien dietro a me*, *sovr' a noi*). These are mended, and in `dante-corpus` 60 verbs in
the wrong mood and two quotes between dashes. `08-kg` has 1,325 edges of him. Of these 866 are in the graph with the same two figures
at the same verse; at the verses of 289 more the graph has another edge of him, mostly the same with another name or a quote cut otherwise.
The other 170 name or describe someone (*names*, *relates-to*, *compares*: 49), are part of a saying, or are wrong, or say what the verse
leaves to be understood: who walks ahead (*io dietro mi mossi*), who is met on the way. The order of walking belongs to the
[journey](#journey).

**All cantos against `08-kg`**, with things and places in the graph, names compared loosely and verses one line apart allowed:

| Of 5,756 edges of `08-kg` | Number |
|---|---|
| the same two ends in the same direction | 2,531 |
| the same two ends, reversed | 203 |
| one end the same | 2,554 |
| other edges at the verse | 433 |
| none | 35 |

Read in the verse, *names*, *relates-to* and *compares* left out: the rows "reversed", "other edges" and "none", and of "one end the same" the 576 edges
whose two ends both have a name in the canto. The reversed ones are mostly another view of the same act (*m'apparve*: "Dante sees").
The others give a figure another name, take what is seen or told from the situation, or are wrong. What the graph lacked was one kind: the poet
calling and commanding outside of any quote, now added. The rest of the row "one end the same" was not read.

Whose something is comes from `coref`, which says so for every *suo*, *loro*, *nostro* and *vostro* (1,136), also of things (*sua vista*):
a translation needs it. With *mio* and *tuo* the speaker and the listener decide. Of a city or an order only the one who speaks for it is
an owner in the graph, and mankind (*nostra vita*) has no edge.

Missing are:

- **Whom a verb is aimed at, if it does not say so**: *ei verranno*.
- **What is known but not said**: that the *figlio* of *Inf.* 26:94 is the son of Ulisse.

Where two clauses share a verb (*Beatrice in suso, e io in lei guardava*), the tree gives it two subjects, and every subject is paired
with every object.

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

## Scenes

Scenes serve those who use the results: a stretch of verse to translate, check or cite, with its place, figures and title. No
earlier step works by scene, and graph and journey carry verses only, no scene number. In v1 it was the other way round: a
model cut the scenes first, from the text alone, and every pass inherited the cuts.

They are made on two levels, so that a change of scene is not mixed up with a cut made for length:

| | Scene | Section of a scene |
|---|---|---|
| Cut where | the place changes, or a main figure comes or goes | speaker or addressee changes, narration and speech alternate, the topic turns |
| Applied to | the whole canto | only scenes that are too long |
| Length | plays no part | only picks the scenes to look at again |
| Decided by | code | code; a question to a model only where code finds no sign, as in a long doctrinal speech |

- A boundary falls at the end of a sentence, on both levels, and records its reason. In v1, 66 fell inside a sentence.
- A change of speaker alone does not make a scene, or a dialogue would fall apart every few verses.
- Place and figures are stated once for the scene, and its sections inherit them.
- Nothing is cut by force. A long scene in which the topic does not turn stays whole, and a short one is not joined to the next.
  A canto of the *Paradiso* may well be a single scene; there the sections are what a reader uses.
- Titles are given by a model, one question each.

**Open until seen in results**: who is a main figure, from what length a scene is looked at again, and whether very short scenes
are a nuisance. The length also depends on what suits `dante-dravidian`.

**View by scene**: place, figures present, speakers and addressees, and relations, cut by these ranges from the journey, `presence.py`,
`coref` and the graph. It replaces `14-lock`.

## Translation trial

**On hold until `08-kg`, `01-scenes` and `14-lock` are replaced.** A few verses are to be translated into Lojban **by rule**,
from the corpus and the events, as a model case for other languages. Lojban is not a store of meaning here but a target, and a strict one:

- A parser (`camxes`) decides whether a sentence is well-formed, so nobody has to judge the grammar.
- There is no inflection or agreement, so the trial shows whether the structure gets across and nothing else.
- Speech, denial, clauses of content and pronouns each have a fixed expression, to be compared with the contexts and `coref`.
- *We* with and without the listener are different words, as in Dravidian languages. `coref` has to supply the difference.

**The result is the list of places where the rules could not choose**: what is missing in the corpus or here. The
translation itself matters less, and the whole poem is not the aim. *Inf.* 1:1–3 is one of the passages, since a translation
of it made with a model exists to compare with. The others come from *Inf.* 13, with speech, denial and *we*.

It needs a table from lemmas to Lojban words for these verses. Where a verb has several meanings, the sense has to be chosen,
which is the first real use of word senses. The trial says nothing about agreement, politeness, natural order, style or metre;
those are left to `dante-dravidian`.

## What is left of v1

The v1 pipeline (`01-scenes` to `15-digest`) was completed for all 100 cantos. Removed, each after a comparison with the corpus:

| Pass | Where its content is now |
|---|---|
| `02` to `06`, `12`: who is meant, who speaks to whom | `coref` of `dante-corpus`, reviewed word by word |
| `07-relations`: who does what | all 5,756 edges are in `08-kg` |
| `09-location`, `10-topography`: setting and region | `location` and `region` of `14-lock` |
| `11-presence`: who is there | `presence.py`; the v1 verdicts in the `cast` of `14-lock` |
| `13-cohort`: which souls are there | names in the `cohort` of `14-lock` |

Code and data are in git up to `40ba9e9`, those of `09` and `10` up to `357e935`.

Four are left. Each holds something that nothing else has yet:

| Output | Used by | What it alone has | What would replace it |
|---|---|---|---|
| `01-scenes` | `15-digest`, the commands `scenes` and `digest` | boundaries, titles and summaries of 1,796 scenes. The only pass that can still run | the [scenes](#scenes) |
| `08-kg` | no code here, only the command `kg` | the edges of v1 with their labels | the graph of figures |
| `14-lock` | the check of `15-digest`, the command `digest` | place, region, cast and cohort by scene. Who is meant and who speaks to whom, most of its use, is in `coref` | the view by [scene](#scenes) |
| `15-digest` | the command `digest` | a retelling in English and Japanese, 99.5% within the lock | nothing planned. It is written by the v1 scenes and checked against the lock |

The tidying is complete when `08`, `01` and `14` are replaced, each compared with its successor before it goes. The ranges of
`15-digest` no longer fit once the scenes change and its check reads the lock, so with them it is either removed or made anew.

What `dante-dravidian` reads, and whether these formats suit it, is checked once the new flow is complete.

## What belongs to `dante-corpus`

Something moves there if all four hold: it can be checked in the verse or a commentary, readers mostly
agree, it can be written with coordinates or a closed list, and more than one project needs it.

| Item | State |
|---|---|
| Coreference, speakers, addressees, subjects of infinitives, what *qui* and *là* mean, names of groups and places | [there](../dante-corpus/docs/COREFERENCE.md) |
| *Né* before a subject (*Inf.* 26:94), *non ch'altri*, *non sanza* | proposed for the polarity of `skel.proposition()`; now handled in `events.py` |
| Contexts | could move as a whole once they have proved themselves in the trial: syntax and `coref`, nothing else |
| Journey, presence, relation labels, rules, graph, scenes | here |

## Order of work

1. ~~Events and contexts, measured on an unused canto; sayings; presence.~~ Done.
2. ~~Tidying up v1: compare and remove what is held elsewhere.~~ Done.
3. The [graph](#graph-of-figures) of one figure: ~~Francesca, Ulisse, Virgilio~~, ~~then all cantos, compared with `08-kg`~~. Then the removal of
   `08-kg`. **Next.**
4. The [journey](#journey), compared with the places and the cast of `14-lock`. Measure a canto of *Paradiso* by then.
5. The [scenes](#scenes), compared with `01-scenes`, and the view by scene, compared with `14-lock`. Then both go, and it is
   decided what becomes of `15-digest`. This completes the tidying, and this document is reviewed again.
6. The [translation trial](#translation-trial), and what it shows to be missing.
7. `dante-dravidian`.

**How it is judged**

- **Events and journey**: about 95% right against the verse and the commentaries, on a canto that no rule was made from.
- **Graph**: v1 edges without a counterpart are read in the verse; either they or the rules are wrong. v1 is no key.
- **Scenes**: boundaries that differ from `01-scenes` are read in the verse. The v1 partition is no key.
- **Translation trial**: every place where a rule could not choose is explained, and either supplied or left open on purpose.

**Working rules**: model runs are started by the maintainer, who gets the full command. Commits and pushes only when told.
`../dante-la-el` is only read.

## When the corpus changes

Events and outputs are computed anew. The journey and the stored answers about scenes will keep the words at their coordinates, so that a change of the text is
noticed; rows that no longer fit are listed, not dropped. This settles [`KG-PROBLEM.md`](KG-PROBLEM.md) for the new flow.

## Present code

| Path | State |
|---|---|
| `dante_analyze/events.py`, `tests/test_events.py` | events, contexts and sayings |
| `dante_analyze/graph.py` | graph of figures, begun |
| `dante_analyze/presence.py`, `corpus_adapter.py` | who is shown, and what a speaker points at |
| `dante_analyze/tables.py`, `interpretations/tables/verbs.tsv` | relation labels, a draft |
| `dante_analyze/llm.py` | `call_llm`, for the questions to come. Nothing calls it now |
| `dante_analyze/corpus.py`, `checkpoint.py`, `labels.py`, `cli.py` | loaders and commands for what is left of v1 |
| `experiments/lean/` | trial of the DSL |
| `01-scenes`, `08-kg`, `14-lock`, `15-digest` | [what is left of v1](#what-is-left-of-v1) |

## Settled by experiment

- **Independent calls** are better than one running conversation, which joined Francesca and Paolo with "the lustful".
- **No prose reading** is needed: with and without it, the same figures were right.
- **Rules made from a few cantos lose on the next one**: 88% on *Inf.* 26 against almost all in the cantos they came from. Every
  measurement needs a canto not used before.
- **Reading events finds mistakes of the corpus** that its own checks do not: seven were corrected on the way, such as *gravi*
  (*Inf.* 13:56), taken for an adjective, and *se* attached to the main clause.
- **Comparing with v1 finds more of them.** v1 was more often wrong than the corpus, but where the two differed the corpus was
  corrected in subjects and objects that were exchanged, subjects inherited from the wrong clause, groups and places without
  their name, and four adverbs of place. All 1,222 speakers of the quotes held.

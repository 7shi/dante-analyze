# Re-architecture: who does what, and on whose word, over `dante-corpus`

**Status (2026-12-30)**: v1 is being tidied up. What `dante-corpus` or another output holds has been removed;
[three directories](#what-is-left-of-v1) are left. Events, contexts, presence and the [graph of figures](#events-graph-and-presence),
which has replaced `08-kg`, are read off the annotations by code and are now part of [`dante-corpus`](../dante-corpus/docs/EVENTS.md). Next are the [journey](#journey) and the [scenes](#scenes) made
from both, done for all cantos. They are to replace `01-scenes` and `14-lock`. The [translation trial](#translation-trial) is **on hold** until then.

The first redesign (two scene-wide model calls) is closed and removed. Its results are in
[`interpretations/RESULTS.md`](interpretations/RESULTS.md), its code and the long design document in commit `3020d9b`.

## Decided

| Question | Decision | Why |
|---|---|---|
| What comes first? | Tidying up v1, which includes the graph, the journey and the scenes in place of `08-kg`, `01-scenes` and `14-lock`. Then the translation trial | New work is not built beside outputs whose fate is open |
| How does a v1 pass go? | Compared with the corpus first, then removed, one at a time | The comparison finds mistakes of the corpus |
| Is a fact base needed? | As a function, not as files | All 17,643 predicates of the poem are read in about a minute. Stored facts would only be a copy that can go stale |
| Where do events, graph and presence go? | To `dante-corpus`, moved on 2026-12-30 | Rules take them from the annotations alone, they can be checked in the verse, and reading them finds mistakes of the corpus, which are then corrected and tested in one place |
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
dante-corpus              sentences, arguments, figures, speakers;
                          events with contexts, graph of figures, presence   built
                          ▼
[1] Journey (code)        where the travellers are, who comes and goes ◄── stored exceptions
                          ▼
[2] Rules (code)          ranges of presence, contradictions
                          ▼
[3] Scenes (code + LLM)   scenes, and sections of the long ones        ◄── titles and turns of topic are stored
                          ▼
[4] Output (code)         a view by scene; what a translation asks for
```

Principles:

1. What the corpus states is never asked of a model. Code does not guess what the corpus leaves open.
2. A model answers one narrow question per call, with a letter and the deciding line.
3. A draft goes in and is corrected. There is one table, not answers and corrections side by side.
4. Everything but the exceptions of the journey and the answers about scenes is rebuilt from the corpus at any time.
5. Every statement leads back to a verse. About 95% right is enough before correction.
6. A mistake of the corpus found on the way is corrected there, not worked around here.

## Events, graph and presence

They are views of `dante-corpus`. What they hold, how contexts pass on, what was measured and what the rules miss is in its
descriptions of [events](../dante-corpus/docs/EVENTS.md) and the [graph](../dante-corpus/docs/GRAPH.md).

```bash
uv run dante-corpus text events inferno 13                      # verse by verse
uv run dante-corpus text graph inferno 5 --figure Francesca     # one figure in a canto
uv run dante-corpus graph --figure Ulisse                       # in the whole poem
uv run dante-corpus text presence inferno 5                     # who is shown, who is only mentioned
```

In Python: `canto("inferno", 5).events()`, `.graph()`, `.presence()`.

What matters for the steps to come:

- A third of all events are neither told by the poet nor claimed by a speaker. In v1 they could pass for facts. The contexts replace its
  four `frame` labels, which could not say that something is denied inside a speech.
- The contexts of *Par.* 22 were read: about 95% right, as in *Purg.* 3.
- **The graph and `08-kg`**: of its 5,756 edges, 2,531 have the same two figures in the graph and 203 the same reversed, 2,554 share one end, 433 have only
  other edges at the verse and 35 none. What was read of the differences showed one kind that the graph lacked, the poet calling and commanding
  outside of any quote, which was added. The [full comparison](../dante-corpus/docs/history/events/README.md#the-rules-against-the-first-graph) is in `dante-corpus`.
- The order of walking (*io dietro mi mossi*) is not in the graph. It belongs to the [journey](#journey).

## Journey

Computed by `dante_analyze/journey.py` from the events of the corpus, **by rules with a list of exceptions**. Nothing else is
stored and no model is asked. An exception names a verse or a range, how the verse begins, what holds there and why
([table](interpretations/README.md)). `--check` reports those whose verse reads otherwise and those that change nothing.
If the same exception comes again and again, the rule is mended instead.

| Item | Rule | Exceptions are needed for |
|---|---|---|
| Where the travellers are | they go, are brought or are somewhere, told by the poet or said by one of them about what has happened; it holds until the next change, also into the next canto | places that the verse only describes, or names a few verses later |
| Who comes and goes | on stage from the first verse that shows a figure; it goes where the verse says so | the guide going off alone; dreams. Stazio is with them from *Purg.* 21 to 33 by convention, like the guide |

**All 100 cantos are done (2026-12-31)**, with 62 exceptions in the *Inferno* (at most four in a canto), 90 in the *Purgatorio* (nine, *Purg.* 32) and
48 in the *Paradiso* (six, *Par.* 27). Each canto from *Inf.* 9 on was read after the rules had been run on it, and rules were mended before exceptions were written. The table
sets what the rules alone gave, on cantos not used before, against the boundaries adopted in the end (without the beginning of the canto):

| Cantos | Adopted | Given by the rules | Not given | Given but dropped |
|---|---|---|---|---|
| *Inf.* 9–13 | 16 | 6 | 10 | 3 |
| *Inf.* 14–17 | 15 | 9 | 6 | 3 |
| *Inf.* 18–21 | 18 | 9 | 9 | 3 |
| *Inf.* 22–25 | 16 | 13 | 3 | 9 |
| *Inf.* 26–29 | 12 | 10 | 2 | 2 |
| *Inf.* 30–34 | 24 | 17 | 7 | 2 |
| *Purg.* 1–4 | 19 | 16 | 3 | 2 |
| *Purg.* 5–8 | 11 | 5 | 6 | 6 |
| *Purg.* 10–13 | 11 | 8 | 3 | 8 |
| *Purg.* 14–17 | 13 | 7 | 6 | 5 |
| *Purg.* 18–21 | 10 | 7 | 3 | 4 |
| *Purg.* 22–25 | 11 | 6 | 5 | 7 |
| *Purg.* 26–29 | 13 | 7 | 6 | 7 |
| *Purg.* 30–33 | 14 | 5 | 9 | 6 |
| *Par.* 1–6 | 8 | 5 | 3 | 3 |
| *Par.* 7–12 | 10 | 4 | 6 | 2 |
| *Par.* 13–18 | 10 | 3 | 7 | 2 |
| *Par.* 19–24, without 22 | 6 | 3 | 3 | 3 |
| *Par.* 25–29 | 6 | 2 | 4 | 5 |
| *Par.* 30–33 | 10 | 7 | 3 | 4 |

So the rules leave to a reader, who has to go through every canto, 37 of 101 boundaries in the *Inferno*, 41 of 102 in the *Purgatorio* and 26 of 50 in
the *Paradiso*. In the *Purgatorio* they miss what has no verb of coming to a place: stairs between the terraces, dreams and visions; and they add figures that
are carved, voices that fly past and members of a crowd. In the *Paradiso* Dante does not notice his own rising, so only Mercurio, the Gemelli and the
Empireo are found; the other heavens are exceptions, and so are the souls who come as lights and do not speak. The adopted boundaries are one reading of the verse, not a key:
the table shows how far the rules agree with it, not how good it is, and no commentary was consulted.

The `location` and `region` of `14-lock` were no start for this: 1,494 of
the 1,796 scenes only carry a setting on, and the *Paradiso* has eight regions, one of them called *ella*. Nouns for a named place
(*questa palude*, *Inf.* 9:31, the Stige) mostly have no row in `coref` unless an adverb points to them.

`presence()` counts the Harpies of *Inf.* 13:10 as shown, rightly, but also the Trojans whom they once chased (13:11), who are only
part of a story that the narration tells. Nothing in the grammar tells the two apart. Only main figures cut scenes, though, and such
figures do not speak with the travellers, so they are listed apart and need no exception.

**Put off**: the marking of prophecies.
**Dropped**: a question for the extent of similes, since syntax gives it.

## Rules

Functions over events and journey, each result with the verse it rests on.

- **Ranges of presence**: from `presence()` with entrances and exits.
- **Contradictions**: someone speaks after leaving; two places at once.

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

**The *Inferno* has 172 scenes** against 588 in `01-scenes`, **the *Purgatorio* 140, the *Paradiso* 86**. `01-scenes` is a help for finding what was missed and not a key. A canto may be one scene (*Inf.* 11,
20). Sections of the long ones, titles and turns of topic are still to be made.

Provisional answers, to be settled when more cantos are read:

- **A main figure** is one who speaks with the travellers or does something to them, or who has a name and speaks near them, such as the two souls
  hunted by dogs (*Inf.* 13:115–129). One of a group that is there already does not begin a scene.
- **A long scene** has 36 verses or more. Changes of speaker are then listed as places where it could be divided.
- **Very short scenes** stay as they are: *Inf.* 8:76–78, the moats, and 79–81, the gate. The last verses of a canto are often one,
  since the arrival belongs to the next canto (*Inf.* 4:151, 7:130).

**View by scene**: place, figures present, speakers and addressees, and relations, cut by these ranges from the journey, presence,
`coref` and the events. It is to replace `14-lock`. A first form is `dante_analyze/view.py` (`dante-analyze view`), run on all cantos: code only, nothing stored.
What is said in a quote stands under the quote, as a claim of its speaker.

| In `14-lock` | In the view |
|---|---|
| `lines`, `location`, `cast`, `speech`, `relations`, `simile` | there; events of things without a figure only with `--all` |
| `cast` of dreams, visions and carvings | apart from those on stage, as `aside` |
| `refer` | not shown apart: every name is already the one that `coref` gives |
| `region`, `cohort` | from a small table by hand, `interpretations/regions/`: from which verse on, and the verses it rests on; the *Inferno* has 38 rows, the *Purgatorio* 24, the *Paradiso* 12 |
| `title` | missing |

Of 1,168 entries of `cast` in the *Inferno* that are present and begin with a capital letter, 75 are not on stage in the view (names compared by their
first letters). 26 of them are there as mentioned, mostly rightly (Bonifacio VIII), and the other 49 are mostly other spellings (*Nimrod*, Nembrot) or
slips of `14-lock` (*Caronte* in *Inf.* 9). In the *Paradiso* it is 73 of 746, 34 of them mentioned; most of the rest are slips of
`14-lock`, such as *Sibilla Cumana* for Carlo Martello in *Par.* 8 and *San Francesco* for San Pietro in *Par.* 24.

Of the 172 scenes of the *Inferno*, 41 have 36 verses or more; the longest views have about 100 rows, the median 14.

## Translation trial

**On hold until `01-scenes` and `14-lock` are replaced.** A few verses are to be translated into Lojban **by rule**,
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
| `07-relations`, `08-kg`: who does what | the [graph of figures](#events-graph-and-presence) of `dante-corpus`, compared with all 5,756 edges |
| `09-location`, `10-topography`: setting and region | `location` and `region` of `14-lock` |
| `11-presence`: who is there | `presence()` of `dante-corpus`; the v1 verdicts in the `cast` of `14-lock` |
| `13-cohort`: which souls are there | names in the `cohort` of `14-lock` |

Code and data are in git up to `40ba9e9`, those of `09` and `10` up to `357e935`, those of `08` up to `51467aa`.

Three are left. Each holds something that nothing else has yet:

| Output | Used by | What it alone has | What would replace it |
|---|---|---|---|
| `01-scenes` | `15-digest`, the commands `scenes` and `digest` | boundaries, titles and summaries of 1,796 scenes. The only pass that can still run | the [scenes](#scenes) |
| `14-lock` | the check of `15-digest`, the command `digest` | place, region, cast and cohort by scene. Who is meant and who speaks to whom, most of its use, is in `coref` | the view by [scene](#scenes) |
| `15-digest` | the command `digest` | a retelling in English and Japanese, 99.5% within the lock | nothing planned. It is written by the v1 scenes and checked against the lock |

The tidying is complete when `01` and `14` are replaced, each compared with its successor before it goes. The ranges of
`15-digest` no longer fit once the scenes change and its check reads the lock, so with them it is either removed or made anew.

What `dante-dravidian` reads, and whether these formats suit it, is checked once the new flow is complete.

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

1. ~~Events and contexts, measured on an unused canto; sayings; presence.~~ Done.
2. ~~Tidying up v1: compare and remove what is held elsewhere.~~ Done.
3. The [graph](#events-graph-and-presence) of one figure: ~~Francesca, Ulisse, Virgilio~~, ~~then all cantos, compared with `08-kg`, and its removal; events, graph and presence moved to `dante-corpus`~~. Done.
4. ~~The [journey](#journey) of all cantos, with the regions.~~ Done.
5. **Next.** The [scenes](#scenes), compared with `01-scenes`, and the view by scene, compared with `14-lock`. Then both go, and it is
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

Events and outputs are computed anew. The exceptions of the journey keep, and the stored answers about scenes will keep, the words at their coordinates, so that a change of the text is
noticed; rows that no longer fit are listed, not dropped. In v1 stored answers went stale without a sign
([history](../dante-corpus/docs/history/events/README.md#lessons)).

## Present code

| Path | State |
|---|---|
| `dante_analyze/journey.py`, `interpretations/journey/` | the [journey](#journey) and scenes of level one; tested in `tests/test_journey.py` |
| `dante_analyze/llm.py` | `call_llm`, for the questions to come. Nothing calls it now |
| `dante_analyze/corpus.py`, `checkpoint.py`, `labels.py`, `cli.py` | loaders and commands for what is left of v1 |
| `experiments/lean/` | trial of the DSL |
| `01-scenes`, `14-lock`, `15-digest` | [what is left of v1](#what-is-left-of-v1) |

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

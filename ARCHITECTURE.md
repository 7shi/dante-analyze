# Architecture

## Purpose

Translation is the main purpose of `dante-corpus` and this repository together. Whoever translates the poem, by hand, by rule or with a model, should
find settled what the Italian leaves to the reader. The [events](../dante-corpus/docs/EVENTS.md) of the corpus settle much of it.
*Inf.* 13:104 *ma non però ch'alcuna sen rivesta* reads:

```text
104.7 rivestire (subj: one of «l'anima feroce» (94)) [present subjunctive · negative] said by Pier della Vigna > wish > negated
```

What is still missing shows only when the verse has to be said in another language. This repository tries that on a few verses. **The result is the
list of places where the information was not enough**. The translations themselves matter less, and the whole poem is not the aim.

## Three languages

They are chosen because each forces decisions that the others leave open.

| Language | Forces to say | Shows what is missing in |
|---|---|---|
| Lojban | the place of every argument, the scope of a denial, *we* with or without the listener | structure and the senses of words |
| Lean | what kind of statement something is: told, claimed, wished, denied | events and their contexts, and contradictions among them |
| Toki Pona | the core of a sentence, with little more than 120 words; whether a name is of a person or a place | paraphrase: what may be dropped and what may not |

- **Lojban** has a grammar that a parser can check, so nobody has to judge it, and no inflection or agreement. It is a target here, not a store of
  meaning.
- **Lean** checks types. A misspelt name or a context put together wrongly does not compile, and something can be proved, such as
  that what is only said never comes out as told. Facts are data, never axioms, since the poem is full of lies and hearsay.
- **Toki Pona** has no tense, number or clauses within clauses. A verse has to be interpreted before it can be said.

None of them shows anything about agreement, politeness, natural order, style or metre.

They do not replace the annotations. Neither would AMR or UNL, which were considered: they ask for a sense of every verb from an English lexicon or for
semantic roles, which are hard to check in the verse, and they have no verse coordinates.

## Passages

The same 18 verses for all three, so that the gaps can be compared:

| Verses | What they try |
|---|---|
| *Inf.* 1:1–3 | the narration, *nostra vita* of everybody, a passive, modifiers of nouns |
| *Inf.* 13:25–33 | three clauses of content in one another (*Cred' ïo ch'ei credette ch'io credesse*), a condition, two speeches, a tree that is somebody |
| *Inf.* 13:103–108 | *we* without the listener, denial and wish, *one of* a group, future, *qui* |

After them, each language gets a passage not used before, to see how many new gaps come up.

## Method

- **By rule where possible.** Lojban and the facts in Lean are generated in Python from the syntax, the events and the figures of the corpus, joined by
  coordinates. Events alone leave out adjectives, adverbs, the modifiers of nouns and the order of words.
- **By hand where a reader is needed.** Words are chosen in a table from lemma and sense. Toki Pona is written by hand, noting for each sentence what
  had to be known.
- **A rule that cannot choose does not guess.** It writes a gap with its coordinate and kind.
- **Every gap is sorted**: the corpus lacks it; it is a matter of the target language; or the verse itself leaves it open.

| Verse | Question | What there is |
|---|---|---|
| 1:2 *mi ritrovai* | found again, or found himself there? | the lexicon has one sense, *to find again, to recover, to retrace* |
| 1:1 *nostra* | everybody, so the listener too | the corpus says `(anyone)`: enough |
| 13:27 *per noi* | with the listener or without, and who is that in a thought? | the corpus says Dante and his company; the rest is not said |
| 13:27 *per noi*, 13:103 *per nostre spoglie* | because of, or for the sake of? | prepositions have no sense |
| 13:33 *'l tronco suo* | the trunk cries, but Pier della Vigna speaks | the figure and the noun are both there; which one to translate is not said |
| 13:103 *verrem* | *we* is the class of these souls, the speaker among them | the figure and the first person plural have to be combined |

These are expected from looking at the data. Work on the first language will correct and extend the list.

## Order of work

One language at a time, each on a branch of its own that ends with a pull request.

1. **Lojban**. It needs the most decisions, so it should bring up most of the gaps. A sentence is done when it parses or its gaps are listed.
2. **Lean**. The [first trial](lean/README.md) was written by hand. Next the facts are generated, and contradictions are looked for.
3. **Toki Pona**, when the list of gaps is settled enough to compare with.
4. **The lists together.** What more than one language misses, can be checked in the verse and is agreed on by most readers is proposed for the corpus.

`dante-dravidian`, which read files that are no longer here, is connected to the corpus later.

## Conventions

- Each language has a directory with its rules, tables, results and a README. What two of them need moves to `dante_analyze/`, with tests.
- What the corpus states is not derived again. A mistake found there is corrected there, not worked around here.
- Every statement leads back to a verse. Names keep their Italian spelling where the language allows it.
- No model is used so far. If one is needed, it gets one narrow question per call, through the [harness](../dante-corpus/docs/HARNESS.md) of the
  corpus, and the maintainer starts the run.

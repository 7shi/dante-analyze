# Re-architecture: coordinate-anchored interpretation over `dante-corpus`

## Cold-start checklist (read this first in a fresh session)

This branch (`rearchitecture`) holds the design, and a **first implementation of Stage A that is closed**
(measured in [`interpretations/RESULTS.md`](interpretations/RESULTS.md)). Step 2 of the
[migration plan](#staged-migration--verification-plan) is on hold: coreference
[moves to `dante-corpus`](#decided-on-2026-12-25-coreference-moves-to-dante-corpus) first. The working tree still contains the completed v1 15-pass pipeline (`01-scenes` through `15-digest`) on all 100 cantos so
new outputs can be diffed against v1 before cutover.

### Cross-repository roadmap (no circular dependencies)

The three sibling repositories form a strict DAG rooted at `dante-corpus`:

```text
Phase 1: ../dante-corpus [DONE]
  ├── Serve-time syntactic helpers (unit_ranges, scoped bracketed, quote_frame, case_slots, skel implicit_subject_kind)
  └── Glossary/lexicon schema, validator, c.tokens(), dc.Glossary, and per-canto "glossary" hash
        │
        ├──► Phase 2: ../dante-la-el (glossary/) [DONE]
        │      └── Offline CC0 extraction of entities.tsv (1,257), lexicon.tsv (5,995 lemmas / 6,688 senses),
        │            and foreign.tsv (69 spans) from open-model drafts verified against printed editions & Serravalle
        │
        ▼
Phase 3: ../dante-corpus (resources/glossary/) [DONE]
  └── Static resources/glossary/{entities,lexicon,foreign}.tsv installed & verified (0 runtime dep on dante-la-el)
        │
        ▼
Phase 4: dante-analyze (this document)
  └── Coordinate-anchored interpretations/<canticle>/NN.jsonl → 08-kg, 10-topography, 14-lock, 15-digest
```

> **Upstream status**: Phases 1–3 are **complete on `../dante-corpus` `main`** (`dante-corpus check`
> passes 100/100 cantos with 0 glossary errors, and all 9 hashes—including `"glossary"`—are live).

1. **Workspace & upstream verification**:
   - Companion repository `../dante-corpus` (editable dependency in [`pyproject.toml`](pyproject.toml))
     is **complete across all 100 cantos** (`annotations/<canticle>/NN.jsonl`, schema `token-v1`).
   - Before writing code, verify the sibling checkout and refresh this repo's environment:
     ```bash
     make -C ../dante-corpus check
     uv sync
     ```
2. **Essential documents to read before coding**:
   - This file (`REARCHITECTURE.md`) — target architecture, record contracts, and migration order.
   - [`ARCHITECTURE.md`](ARCHITECTURE.md) — LLM call gateway (`dante_analyze.llm.call_llm`),
     split deliberation/output turns, residual-only model calls, and partial-accept retries.
   - [`14-lock/README.md`](14-lock/README.md), [`08-kg/README.md`](08-kg/README.md), and
     [`15-digest/README.md`](15-digest/README.md) — the **external output contracts** that the new
     pipeline must continue to emit and verify against [`ref/inferno-01.toml`](ref/inferno-01.toml).
   - In `../dante-corpus`: `ARCHITECTURE.md`, `dante_corpus/README.md` (API reference),
     `docs/HARNESS.md` (**mandatory batch LLM execution harness**: `CorpusRunner`, `LayerAdapter`,
     `PROMPT.md`, `JsonlLog`, `HarnessStatusLine`, `StubGenerate`), `docs/EDITING.md`
     (transactional sparse-patch pattern), and `docs/PHRASE_BRACKETING.md`.
3. **First implementation step**: Start at **Step 0 & Step 1** under
   [Staged migration & verification plan](#staged-migration--verification-plan) below. Do **not**
   delete `02-markup`..`13-cohort` until the new `interpretations/` store reproduces or beats v1 on
   `08-kg`, `14-lock`, and `15-digest` conformance (99.5%).

---

## Decided on 2026-12-25: coreference moves to `dante-corpus`

This section wins over the rest of the document where they differ. The rest describes the code as it is, and is
rewritten once the new layer exists.

Who a pronoun, an unexpressed subject or *'l maestro* stands for, and who speaks to whom, becomes a layer of
`dante-corpus`: drafted by the rules and questions written here, then corrected, like the grammar. The design is
in [`../dante-corpus/coref/README.md`](../dante-corpus/coref/README.md). Until that layer is generated and checked for all 100
cantos, nothing is built here on top of the present answers.

### What is left here

The design below was made to fill the gaps of the **binding table**. When the corpus has no such gaps, stages [1]
and [2] go, and with them the answers and corrections of coreference. This repository starts from two finished
tables, the sentence graph and the bindings:

```text
dante-corpus              sentence graph, bindings, speakers, names
                          ▼
[1] Assembly (code)       events between figures, presence by verse range
                          ▼
[2] Questions (LLM)       only what is not coreference: where the travellers are, similes and prophecies,
                          presence the rule cannot decide
                          ▼
[3] Graph                 10-topography, 08-kg ◄── verb table
                          ▼
[4] Scenes and lock       boundaries and titles, 14-lock
                          ▼
[5] Verification          15-digest
```

To be worked out again: the names of figures without a canonical (*un suicida fiorentino*), which the graph and
the lock need and the corpus does not give; what is stored in `interpretations/`; which stale answers a corpus change
causes. X1–X3 are settled and go with the questions. X4–X6 remain.

### What else might move

Something belongs in `dante-corpus` if all four hold: it can be checked in the verse or a commentary, readers would
mostly agree, it can be written with coordinates or a closed list, and more than one project needs it. It stays here
if it depends on what the graph or the lock is for.

| Item | Proposal | Reason |
|---|---|---|
| Rules and questions of coreference, answer key, noun table | **moves now** | part of the layer |
| Quote parties, impersonal verbs, calls, similes that syntax marks | **moves now** | grammar and form |
| Who guides Dante, by canto (`guide()`) | **moves now** | *the travellers* needs it, though it is a convention of the work |
| `skel` arguments with their figures filled in | likely moves | a join of two layers of the corpus; useful to any reader |
| Other helpers of `corpus_adapter.py` | likely moves, or is dropped | most serve the first design |
| Where the travellers are, by verse range | open | commentaries agree, translation needs it; but it is narrative, not a property of words |
| Which stretch is a simile, a prophecy, a report | open | markers are syntax; the extent and prophecy are readings |
| Presence by verse range | stays, to be reviewed | the rule for leaving the stage is an assumption |
| Relation labels of verbs | stays | the 31 labels were made for the graph |
| Topography, graph, scenes, lock, digest | stays | products of this repository |

The open items are decided after the coreference layer is done, with its data at hand.

### Order

1. `dante-corpus`: move the generator, generate and check the layer (steps 1–5 there).
2. Both: how the layers fit together (step 6 there), and the items above that are likely or open.
3. Here: rewrite this document on that basis, then the assembly, X4, and the builders.

---

## Context

The v1 15-pass pipeline ([`OVERVIEW.md`](OVERVIEW.md)) works end-to-end across all 100 cantos:
source text → inline markup → prose reading → numbered tags → registry → speech & relation edges →
knowledge graph (`08-kg`) → context lock (`14-lock`) → bilingual digest (`15-digest`). However, it
was built when `dante-corpus` served only normalized verse text and `QuoteSpan` trees, forcing
`dante-analyze` to recover pronouns, pro-drop subjects, noun-phrase spans, entity boundaries, and
who-did-what syntax through redundant LLM text passes ("屋上屋を重ねた").

Since then, **`dante-corpus` has been completed across all 100 cantos** with reviewed six-layer
annotations, derived views, transactional editing, and planned serve-time syntactic helpers plus a
static lexical/entity glossary (`../dante-corpus/PLAN.md`).

### Upstream `dante_corpus` API quick reference

All reads come from `import dante_corpus as dc` (`c = dc.canto(canticle, number)`), plus
`dante_corpus.quotes` and `dante_corpus.skel` helpers. Every grammatical coordinate is **1-based
`(line, token)`** over alphabetic tokens:

| `dante_corpus` call | Returned types & key fields | Old `dante-analyze` work it replaces |
|---|---|---|
| `c.lines()`, `Line.token_spans` | `tuple[Line, ...]` (`no`, `text`, `tokens`, 0-based `(tok, start_col, end_col)`) | Raw text loading and ad-hoc token offset scanning |
| `c.unit_ranges()`, `c.enclosing_unit_range(s, e)` | Parse-unit `(u_start, u_end)` boundaries directly off the open `Canto` snapshot (Phase 1A) | Re-reading JSONL via `analysis.load()` or guessing sentence ends |
| `c.morph()` | `dict[int, tuple[MorphRow, ...]]` (`word`, `lemma`, `pos`, `gender`, `number`, `person`, `tense`, `mood`, `note`; fused POS joined by `+`, e.g. `verb+pronoun`) | Ad-hoc capitalization / morphology heuristics in `labels.py` |
| `c.case()`, `c.case_slots()` | `CaseSlot` (`line`, `token`, `slot_idx`, `word`, `lemma`, `pos`, `case`, `person`, `number`, `gender`, `is_relative`, `antecedent`, `is_pleonastic`, `is_adverbial`; Phase 1A) | `02-markup` `[..]` pronoun spotting, fused-clitic unpacking, `fix_elision` |
| `c.dep()`, `c.bracketed(s, e)`, `c.phrases(s, e)` | `DepRow`; unit-scoped constituent brackets with `{0}`-reset discontinuity labels (Phase 1A) | Re-reading raw verse text to guess clause boundaries, vocatives, and hyperbaton |
| `c.np()`, `c.np_rows()` | `NPSpan` (`line`, `start`, `end`, `head`, `text`, `np_id`, nested `children`; clitic mentions `+mi`, `+si`, `+ne`) | Inline `{..}` / `[..]` string markup and `number_scene` `[1]..[k]` tag numbering |
| `c.skel()` + `dante_corpus.skel` | `SkelTuple` (`line`, `token`, `word`, `skel_id`, `args` of `SkelArg(role, line, token)` including `obl:come`/`obl:quale` similes); `implicit_subject_kind`, `conj`-aware `pro_drop_features`, `antecedent`, `arg_conjuncts`, `arg_np`, `arg_entity`, `proposition` (Phase 1A) | `02-markup` `[+pronoun]` pro-drop insertion and raw syntactic tuple recovery in `07-relations` |
| `c.entities()`, `c.proper_nouns()` | `EntityMention` (`start_line`, `start_token`, `end_line`, `end_token`, `text`, `mention_type` ∈ `{proper, periphrasis, demonym}`, `category` ∈ `{PERSON, DEITY, CREATURE, PLACE, GROUP, ASTRONOMY, WORK, OTHER}`, `canonical`, `entity_id`) | `02-markup` `{..}` name spotting, `04-tags` surface drift, homonym collisions, and `05-registry` `aliases.txt` |
| `c.quotes()` + `dante_corpus.quotes` | `walk_quotes`, `quote_tokens(c, span, own=True)`, `enclosing_quote(c, pos)`, `quote_frame(c, span)` (verbal inquits + elliptical `E io a lui:` speaker heads, vocatives, 1p/2p cues; Phase 1A) | Character-column `dante_analyze/quotespans.py` and line-coarse quote containment |
| `c.glossary()`, `c.tokens(s, e)`, `dc.entity_glossary()`, `dc.lexicon()`, `dc.Glossary` | Static CC0 English glossary (`entities.tsv` 1,257 entries with `en`/`gloss`; `lexicon.tsv` 5,995 content lemmas / 6,688 senses with `false_friend` (546), `archaic` (755), `realm_term` (15), and 19 `verb:*` classes; `foreign.tsv` 69 spans; `Token` joining `morph` + `senses` + `names` + `foreign`) | Ad-hoc LLM place glossing in `09-location`, modern-Italian false-friend misreadings, and liturgical-Latin gaps in `15-digest` |
| `c.hashes()` | `dict[str, str]` SHA-256 per logical view (`text`, `morph`, `np`, `dep`, `skel`, `case`, `entity`, `quotes`, `glossary`) | Manual cache clearing and full-canticle invalidation ([`KG-PROBLEM.md`](KG-PROBLEM.md)) |
| `dante_corpus.harness` | `CorpusRunner`, `LayerAdapter`, `UnitSpec`, `CantoContext`, `RunConfig`, `load_prompts` (`PROMPT.md` + SHA-256 `prompt_digest`), `HarnessStatusLine`, `JsonlLog`, `StubGenerate`, `add_harness_args` | Per-script request loops (`dante_analyze/llm.py`), custom progress bars, unlogged retries, and untestable LLM drivers |

### Mainline vs. blind transfer experiments

Separating formal grammar and lexical glossary into `dante-corpus` cleanly separates the two goals
previously entangled in [`README.md`](README.md) ("Premise"):

1. **Mainline production store (`interpretations/` → `08-kg`, `14-lock`, `15-digest`)**: Consumes
   the **entire** reviewed `dante-corpus` snapshot—including `Canto.entities()` canonical names and
   categories, plus `Canto.glossary()` lexical/entity entries—as fixed upstream anchors. Because
   one-shot LLM generation never passes without contextual residuals, the mainline follows the
   `dante-corpus` pattern: **LLM drafts + deterministic validation + reviewable sparse coordinate
   patches** (`InterpretationSession`), producing a maintainable single source of truth per canto
   for downstream consumers (`dante-dravidian`).
2. **Blind / obscured-canon experiments (`experiments/`)**: Withholds `Canto.entities()` canonical
   identities and `entity_glossary()` (or selected grammatical views) on held-out cantos to measure
   local-LLM referent resolution for obscure works with no external apparatus, scored offline against
   the reviewed mainline and `dante-corpus`. Keeping transfer benchmarks in `experiments/` preserves
   the methodology experiment without forcing the production pipeline to discard reviewed entity data
   or forbid post-draft corrections.

---

## Goal, materials, and the logic / interpretation split

**Goal**: settle *who, to whom, where* for every part of the verse, and hand it over in a form that
translation and graph queries can use.

| Output | Role |
|---|---|
| `14-lock/<canticle>/NN.toml` | Main product: identity-and-setting record per [derived scene](#5-scenes) for `dante-dravidian`. Identity only, never meaning or paraphrase ([`ref/PLAN.md`](ref/PLAN.md)) |
| `08-kg/<canticle>/{nodes,edges,speech_edges}.jsonl` | Main product: the same facts as a graph over all cantos, plus where the travellers are and who is present, by verse range |
| Scenes | Derived from the graph for those who use the results: verse range, title, and what changes at the boundary |
| `15-digest/` | Verification: can a scene be retold correctly from the lock? |

The graph is the join of two things:

- the **sentence graph** (which word is the subject or object of which predicate), already in
  `dante-corpus` UD, `skel`, `case`, and `quotes`;
- the **binding table** (which word stands for which figure or place), whose gaps are the
  interpretation this repository adds.

| Needed | Logic (from the corpus) | Interpretation (LLM) |
|---|---|---|
| Who did what | predicate, arguments, negation, voice, coordination, relative clauses | none |
| Whom a word refers to | entities, narrator *io*, apposition, predicate nominals, antecedents, inherited subjects | distant pronouns, epithets, known or new figure |
| Speaker / addressee | quote span, inquit verb and its arguments, resumed quotes | quotes without an inquit |
| *I* / *you* in a quote | follows speaker / addressee | a call to someone else in mid-speech |
| Present or mentioned | narrated, or only inside a quote | figures the narration only alludes to |
| Setting | place entities and place words, holds until the next change | where the travellers are, as opposed to a place spoken of |
| Fact, report, simile, prophecy | inside or outside a quote, *come* / *quale* markers, tense | whether a marked passage is a simile and what it compares; whether it is a prophecy |
| Scene boundaries | sentence ends, and what changes there in the graph | changes of topic the graph does not show; titles |
| Output formats | all | none |

Rules for the boundary:

1. Never ask the model for what the corpus already states. Showing it as evidence is fine.
2. An answer fills a gap; it never changes the sentence structure. When the two disagree, find out
   whether the answer or the corpus annotation is wrong.
3. Derive everything that follows from one answer in code (one speaker settles every *I* of the quote).
4. What logic cannot decide goes to the model. Code does not guess.
5. Store the model's answers only. Everything derived is rebuilt from them and the corpus.
6. Grammar and form belong to `dante-corpus`, and so does coreference
   ([decided later](#decided-on-2026-12-25-coreference-moves-to-dante-corpus)); interpretation to this repository. That the narrator's *io*
   is Dante is a convention of the work, not grammar, so it stays here.

## Target architecture

The fifteen v1 passes become six stages. **Of these, only the questions of stage 2, the region
boundaries of stage 4, the one-off verb table, the open boundaries and titles of stage 5, and the digest call
a model.** Scenes are an output: no stage before [5] reads them.

```text
dante-corpus
                          ▼
[1] Frame (code)          links and candidate phrases from dante-corpus, groups, list of open questions
                          ▼
[2] Questions (LLM)       one judgement per call ──► interpretations/<canticle>/NN.jsonl (answers only)
                          ▼          ▲
                          └── each answer is propagated by [1] before the next question is built
[3] Assembly (code)       bindings, speech, places and presence by verse range, events between
                          figures, frame
                          ▼
[4] Graph                 10-topography (code + same/new boundary question)
                          08-kg (code) ◄── verb table (optional labels)
                          ▼
[5] Scenes and lock       scene boundaries from the graph (code + single questions), titles
                          14-lock (code): the graph cut by scene, with cast and cohort
                          ▼
[6] Verification          15-digest and its conformance check; comparison with ref/ and v1
```

### Where each v1 pass goes

| v1 pass | New home | Model calls |
|---|---|---|
| `01-scenes` | [5]: derived from the graph; the v1 partition stays as a baseline to compare with | boundaries the graph leaves open, titles |
| `02-markup` | [1]: slots and noun phrases by corpus coordinate | none |
| `03-reading` | dropped from the main flow; X1 found no gain in correct answers | none |
| `04-tags` | [1] for bindings syntax fixes, [2] for the rest | yes |
| `05-registry` | [3]: corpus canonicals, plus IDs code builds from the verse for new figures | `kind` and standard name of a new figure |
| `06-speech`, `12-addressee` | [1] from the inquit; [2] for quotes without one | few |
| `07-relations` | [3]: events read off `skel`; [2] only for similes and prophecies | few |
| `08-kg` | [4], new builder | none |
| `09-location` | [2], only where the verse offers a place candidate; the answer holds until the next change | some |
| `10-topography` | [4], adapted | boundary questions, as in v1 |
| `11-presence` | [3] by rule; [2] for figures the rule cannot place | few |
| `13-cohort` | [5], from the figures present in the scene; a question when two or more classes are | few |
| `14-lock` | [5], new builder | none |
| `15-digest` | [6], from the lock and the verse with its bindings instead of `03-reading` | yes |

Replaying `03-reading` into the digest weakened the proof, because the reading supplied identities of
its own. Without it the digest tests what the lock and graph really carry.

### [1] Frame

Built on every run and never stored. The grammatical part comes from `dante-corpus`, which is to serve
two new views (design: `../dante-corpus/docs/NOMINALS.md`):

- **Links** between positions that syntax makes co-refer, each with the name of its rule and whether it
  is fixed or a default.
- **Candidate phrases** for a position: the noun phrases and pronouns of the same sentence and the nine
  lines before it, with distance, grammatical role, and whether gender, number, and person agree. The
  corpus does not judge whether a phrase is a person.

| Link rule | Status |
|---|---|
| a pronoun and the noun phrase it heads (*color che son contenti*) | fixed |
| apposition, and a relative pronoun and its antecedent (*ch'... ciascun* → *spiriti*) | fixed |
| subject and predicate nominal of an affirmative *essere* (*io sarò tua guida*); noun heads only, no simile | fixed |
| reflexive *si* / *sé* and the subject of its verb | fixed, once every case has been checked |
| implicit subject of a `conj` or `advcl` clause that agrees with its governor's subject in person and number | default; an answer may override it |

In run 5 the last rule matches 11 of 12 model answers in cantos 1 and 5. The twelfth is the model's own
inconsistency: *Lupa* for *ha* (1:99) but `(non-person)` for *empie* (1:98), which shares its subject.
Clauses of other types (`ccomp`, `xcomp`), and clauses that do not agree, do not inherit.

This repository adds the narrator, the parties of settled quotes, and the answers given so far, and joins
linked positions into **groups**, the unit that gets an identity.

Of the 137 pronoun and implicit-subject slots of *Inferno* 1, the code of the first design settles 85 (48
of them through the speech parties), the link rules about 8 more, and about 44 remain. Over the 100 cantos
6,306 slots are open before the link rules, which reach at most 826 of them. 1,746 of the open slots (28%)
are plural; in *Inferno* 5 it is 37 of 77.

### [2] Questions

One call asks for one judgement and offers a list of answers, always including "the answer is not in this list". Calls are
**independent**: no conversation is carried over, and what earlier answers settled is written into the
prompt. History is kept only to correct a malformed answer.

The model **chooses words of the verse, not names**. Code joins the choices into groups, and the identity of
a group is asked once, at the end. Work starts with these three questions:

| Question | Unit | Options |
|---|---|---|
| **Reference**: which of these phrases does this pronoun or implicit subject refer to? | open group of links | candidate phrases, one per group |
| **Speech**: who utters this quote? To whom? (two questions) | quote whose inquit does not settle it | groups on stage or called upon; all members, or one of them |
| **Identity**: who is this group of phrases? | group | none; one or more names, or "unknown" |

**Options**

- They stand in verse order, so that the right answer has no fixed place.
- A group appears once, by a noun phrase and its line, even when only a pronoun of it is near.
- Abstract nouns stay in the list: choosing *la paura* replaces a separate answer "not a person".
- Agreement is shown, never used to drop an option: *costoro* may take up *quell'anime*.
- "The answer is not in this list" puts the question off. Until then the position counts as a figure of its
  own, which later questions can choose. Once the range is read, it is asked about again with the whole quote
  (or 18 lines of narration), the figures of the canto, and those that later verses brought in. The options
  turned down before are offered again among the new ones, since a refusal can be a mistake (*noi*, 5:106);
  with nothing new, the question is not repeated. If that fails too, it stays a figure of its own.
- "Anyone: no one in particular" stands for a generic pronoun (*altrui*, 1:95), which needs no identity.
  Nor does someone a figure is compared with (*come colui che piange e dice*, 5:126), which syntax shows.
- Names that differ only in order or length (*Paolo e Francesca*, *Francesca da Rimini e Paolo Malatesta*)
  are one group. A single name is matched this way only with a person the corpus names in the canto.
  A description never makes two groups one: *i peccatori carnali* may be all of them or one flock.
- A quote with a singular *io* has one speaker, so only "one of" a group is offered. That speaker is shown
  as "the speaker of lines 88–107, one of ...", and the group itself is always an option for *we*, also in
  later quotes, whose speaker may not be known yet to be the same (*noi*, 5:127).
- A pronoun with its own relative clause (*color che...*, *chi...*) may introduce a figure, so it opens a
  group of its own; the identity question can still equate it with a known figure.
- A singular *quello*, *questo*, *alcuno*, *uno* or *altro* is offered "one of" a group and not the group
  (*Quel dinanzi* of the two, 13:118).

In run 5, 94 of the 111 slots of cantos 1 and 5 that the model gave a referent have an earlier mention of
it within nine lines, counting pronouns; noun phrases alone reach 66. Nine lines hold 13 noun phrases on
average and 20 at most.

**More than one person**

- A pair or crowd is a group like any other, and may speak, be addressed, and be offered as an option.
  The first design dropped sets in all three places and gave one couple three IDs (*quei due*, *anime
  affannate*, *Francesca e Paolo*).
- The members are asked once, by the identity question, and hold for every phrase of the group.
- *We* means the speaker and someone else, so it is a question of its own. In the narration Dante and
  Virgilio are offered as a candidate, not assumed. So they are inside every quote, for *we* and *you*: the
  guide says *dirne* to a spirit (13:88) before his name is known to be Virgilio's.
- *Chi fosti* and the call that opens a quote (*O anime che giunte*) are the one spoken to. Code joins them
  after the questions, since joined earlier they would answer for a party who is still to be found.
- A definite person or *quel che* that no pronoun takes up (*al mio segnor*, 13:75; *quel che s'appiattò*,
  13:127) gets the identity question too, about seven to ten more in a canto.
- Foreign words that `foreign.tsv` marks `own` are read like Italian, and the question gives their English
  gloss (Arnaut, *Purg.* 26:140). The *I* of a quotation is not linked to a figure.
- The one who utters a quote is kept apart from those spoken for: in *Inferno* 5:88–107 Francesca speaks,
  and *noi* is Francesca and Paolo.

**Prompt and answer**

- The prompt holds the verse, the syntax of the position, and the options, without examples or advice that
  hint at an answer. A quote is shown **whole**, with three lines before and after:
  the feminine *nata fui* (5:97) lies one v1 scene after the start of its quote. In run 5 the speaker of that
  quote stayed `(unattributed)`, either for that reason or because code discarded an answer naming the couple.
- The answer is one letter and the number of the deciding line. No JSON.
- Names absent from the verse are allowed only in the identity question (*Paolo* never occurs in canto 5).
- The raw reply is logged.

Questions run in verse order, except that the subject of an inquit comes before the quote it introduces.
`interpretations/<canticle>/NN.jsonl` holds one record per question (question ID, coordinates, options,
answer, deciding line, prompt digest). A run resumes at the first unanswered question, and a corpus change
makes stale only the questions whose coordinates or options changed.

**Later questions**, added once the first three work: the travellers' setting (verses with a place
candidate), similes and prophecies (predicates with a marker or a future tense), and presence where the
rule of [3] cannot decide. Which noun phrases are figures no longer needs a question of its own: it follows
from the groups and their identities, except for figures that no pronoun takes up, which is still open.

### [3] Assembly

- **Corrections**: the answers need to be about 95% right, since they are checked afterwards against the
  commentaries in `../dante-la-el/texts/`. What the check changes is kept in
  `interpretations/corrections/<canticle>/NN.tsv` with its source, apart from the answers. It wins over them
  and outlives a rerun. Answers that show a sign of trouble are listed first; a sample of the others is read
  too.
- **Companies**: the travellers, a speaker with the one spoken to, and a pair named as such are figures that
  hold others. Descriptions such as *i peccatori carnali* stay separate groups until a check joins them.
- **Events**: every `skel` predicate with two or more bound figures among its arguments (relatives
  through their antecedent, coordinations member by member) yields the pairs `(verb, role, figure)`.
  Negation is kept as a flag rather than by dropping the event.
- **Frame**: `reported` inside a quote, else `literal`; a later question turns single predicates into `simile` or
  `prophecy`.
- **Places**: the setting is a list of changes, each with the verse where it begins (*from 1:13, at the foot
  of the hill*), not a value per scene.
- **Presence**: a figure is present where it is narrated, pointed at, or speaking or being addressed, and
  mentioned where only a quote refers to it. Both are kept by verse. A figure enters at the first such
  verse; where it leaves is often not said, so the end of its range is marked as stated or assumed. The
  `cast` of a scene is read off these ranges in [5]. By v1 scene, the rule agrees with 63 of 68 `cast`
  entries of run 4 on *Inferno* 1.

### [4] Graph edges carry the verb

The verb lemma and its syntactic role are the edge; one of the 31 v1 labels is an **optional
annotation**. Labels come from a table `verb lemma (+ role pattern) → label`, drafted once for all
100 cantos (1,313 lemmas have two or more candidate arguments) and reused by code. A verb the table
marks as ambiguous stays unlabelled. The corpus `verb:*` classes are too coarse to serve as the table
(*motion* covers `chases`, `guides`, and `meets`).

For *Inferno* 1, 36 of the 43 relations the model found in run 4 have both parties among the
arguments of their predicate. The other seven (such as *altrui* standing for Dante) show what an
argument-only graph would lose, to be judged in X4.

### [5] Scenes

Scenes serve those who use the results: a stretch of verse small enough to translate, check, or cite, with
its place, figures, and title. They are not the unit in which this repository works. Questions run over the
canto, resume one by one, and can be limited to any range of verses.

In v1 the dependency ran the other way. The scenes were cut first, by a model that had only the text, and
every pass inherited the cuts. Deriving them last has three advantages: each boundary can say why it is
there, none falls inside a sentence, and the partition can be redone, or made coarser or finer, without
asking any earlier question again.

1. **Candidates (code)**: the ends of parse units. The end of a quote is preferred, but a boundary may fall
   inside a long quote: some cantos of *Paradiso* are one speech.
2. **Evidence (code)**: what changes there in the graph: the place, the figures present, the speaker or
   addressee, narration against speech, the figures and places spoken of.
3. **Choice (code)**: the strongest candidates that keep the length within bounds. The bounds are a parameter;
   v1 scenes have a median of 6 lines and at most 24.
4. **Questions (LLM)**: where a stretch stays too long and the graph shows no change, as in a doctrinal speech
   that moves to its next point, one call offers the candidate lines and asks where the topic turns. Another
   asks for the title of a finished scene.

Each scene records its verses, title, and the evidence for its boundary. Answers are stored like those of
[2]. The lock is then the graph cut by these ranges: setting, `cast`, `cohort`, speech, `refer`, and relations.

The graph itself carries no scene number, only verses, so nothing depends on the partition except the lock
and the digest.

### Undecided until measured

| # | Experiment | Compared | Measure |
|---|---|---|---|
| X1 | Reading as context for the questions | none / v1 reading / v1 reading reviewed against verse and links | correct answers |
| X2 | Conversation | independent calls / one session | correct answers, thought tokens, time |
| X3 | Link rules | rule / answer key | wrong links per rule |
| X4 | Verb edges | verb edges with label table / 31 labels chosen per scene | edges lost or wrong against key and v1 |
| X5 | Whole flow | new flow / first Stage A design ([`RESULTS.md`](interpretations/RESULTS.md): run 5; relations from run 4) | correct answers, tokens, time, digest conformance |
| X6 | Derived scenes | boundaries from the graph / v1 `01-scenes` | share of boundaries in common; those that differ read in the verse |

X1 and X2 vary one thing at a time from the base case (independent calls, no reading). They run three times
per condition on *Inferno* 1:82–99, 1:121–135, and 5:88–114, where the first design failed most. The best
condition is then confirmed on the whole of cantos 1 and 5.

X5 uses the v1 partition for both sides, so that it measures the answers and not the cuts. The v1 partition is
no key for X6, only something to read against.

**Answer key**: all 274 slots of *Inferno* 1 and 5 and the speaker and addressee of every quote, in
[`ref/answers/`](ref/answers/README.md), for scoring only and never read by a run. Each entry has the coordinate, the word, the right
referent, other acceptable answers, the reason, and a confidence. Passages that commentators dispute, such
as *'l tuo dottore* (5:123), accept more than one answer. The draft is written from the verse; the
maintainer confirms doubtful and disputed entries and a random sample of those that agree with run 5, since
its answers were known when the draft was made. v1 cannot serve as the key, since it holds errors of its own.

Two scores are kept: each link by itself, and the figure reached after joining. A high first score with a
low second one means that errors spread along the chains.

---

## The v1 scene partition

`01-scenes` defines **1,796 scenes** over the 100 cantos, 11 to 36 per canto, while `dante-corpus` groups
the verses into **3,477 dependency parse units** (`c.unit_ranges()`):

- **0 entity mentions** cross a scene boundary.
- **66 boundaries** fall inside a parse unit (typically at a semicolon, e.g. *Inferno* 1 scene `37–43`
  inside parse unit `37–45`, or *Inferno* 2 scene `52–57` overlapping unit `55–66`). Derived scenes have none.
- **411 boundaries** fall inside a quote. Derived scenes have them only where the speech itself turns.

It is no longer an input. It stays in the tree, unchanged, for three uses until cutover: comparison with
v1 (X5) and with the derived scenes (X6), the first Stage A design, whose code reads it, and the v1 reading
of X1, which is written per scene. [`ref/inferno-01.toml`](ref/inferno-01.toml) has the same ranges, so
a lock cut by derived scenes is compared with it by verse.

---

## Stage A — first design (implemented; baseline for X5)

> This section describes the code now in `dante_analyze/stage_a.py`: two scene-wide passes that ask for
> all facets at once. The questions of [2] replace its passes, and [3] derives `cast`, `relations`, and
> `frame`. Its canonical naming, `category` × `kind` table, slot classes, and quote handling stay valid.
> Where it differs from [Target architecture](#target-architecture), the latter wins. It works scene by scene over
> `01-scenes`, which the target no longer does.

### JSONL file structure

One JSONL file per canto (`interpretations/<canticle>/NN.jsonl`), readable and diffable in Git:

1. **Line 1 — canto header record**:
   ```json
   {"schema":"interpretation-v1","canticle":"inferno","canto":1,"corpus_hashes":{"text":"...","morph":"...","case":"...","np":"...","dep":"...","skel":"...","entity":"...","quotes":"...","glossary":"..."},"scenes_hash":"..."}
   ```
2. **Subsequent lines — one record per `01-scenes` scene `[s, e]`** in verse order:
   - `scene`: `[s, e]`, `title`: scene title from `01-scenes`
   - `reading`: clean free-prose deliberation text (seeded during migration from `03-reading` with
     trailing `**Tag Resolutions:**` bullets stripped, or freshly generated without `[1]..[k]` tag
     numbers)
   - `referents`: scene referent table mapping canonical referent IDs to
     `{canonical, category, kind, members, source}` where `category` comes from `dante-corpus` (or
     `null` for non-entity referents) and `kind` classifies narrative role (`individual`, `class`,
     `generic`, `hypothetical-simile`, `set`, `place`, `non-person`)
   - `coref`: resolutions for the scene's reference slots:
     - `{"slot_type": "case", "coord": [line, token, slot_idx], "ref": ...}`
     - `{"slot_type": "pro_drop", "coord": [line, token], "ref": ...}`
     - `{"slot_type": "role_np", "coord": [line, start, end, head], "surface": ..., "ref": ...}`
     - each with `source`: `"code"`, `"llm"`, `"speech"` (follows the enclosing quote's `speech`
       parties, and moves with them when they are patched) or `"patch"`
   - `setting`: `[{"mode": "explicit" | "carry", "ref": ..., "surface": ..., "en": ..., "basis": [a, b]}]`
     (list of ≥1 entries: index `0` is the scene's primary current setting; additional entries
     record in-scene movement so `10-topography` preserves its primary/final carry semantics)
   - `cast`: `[{"ref": ..., "status": "present" | "mentioned", "source": "code" | "llm" | "patch", "basis": [a, b]}]`
   - `speech`: `[{"quote_id": "1:65", "speaker": ..., "speaker_source": "code" | "llm" | "patch", "addressee": ..., "addressee_source": "code" | "llm" | "none" | "patch", "basis": [a, b]}]`
   - `relations`: `[{"skel": [line, token], "predicate": ..., "frame": "literal" | "simile" | "prophecy" | "reported", "subj": ..., "subj_surface": ..., "obj": ..., "obj_surface": ...}]`

### Canonical naming & category-to-node mapping

#### 1. Italian canonical IDs (`dante-corpus` canonicals + verse non-entity labels)

Empirically, **596 of 1,249 (47.7%)** distinct `EntityMention.canonical` strings in `dante-corpus`
(across 1,257 `(canonical, category)` pairs) normalize archaic spellings, disambiguate homonyms, or
name periphrasis-only referents in standard *Enciclopedia Dantesca* Italian (`Iulio` →
`Giulio Cesare`, `Cammilla` → `Camilla`, `Minòs` → `Minosse`, `Alberto` → `Alberto Magno` /
`Alberto I d'Asburgo`, `selva selvaggia...` → `Selva oscura`, `pianeta...` → `Sole`,
`l'amor divino` → `Dio`).

- **Rule**: Adopt `EntityMention.canonical` verbatim as the authoritative referent/node ID for all
  entities in `dante-corpus` (updating v1's "source spelling" convention to: **`dante-corpus`
  Italian canonical for entities; verse-spelled Italian for non-entity collectives, simile vehicles,
  and unnamed settings**—never English).
- **Bridging bare common-noun introductions**: `dante-corpus` deliberately omits bare species/common
  nouns on first introduction (*Inf.* 1:2 `una selva oscura`, 1:32 `una lonza`, 1:45 `un leone`,
  1:49 `una lupa`) while annotating definite periphrases later in the canto (`5.1` → `Selva oscura`,
  `42.1` → `Lonza`, `58.1` → `Lupa`). Pass the **canto-wide `c.entities()` canonical list** (with
  categories and `c.glossary()` glosses) as known candidate referents in Turn 2a so `role_np` binds
  `una lonza` (line 32) directly to `Lonza` and `una selva oscura` (line 2) to `Selva oscura`.
  Referents that earlier scenes declared are candidates too, marked `introduced at line N`, so a
  later scene can choose an unnamed group (`spiriti dolenti`) instead of the nearest named one.

#### 2. `EntityMention.category` × `kind` → downstream eligibility

| Upstream `category` | Allowed `kind` in `referents` | In `08-kg/nodes.jsonl`? | Eligible for `14-lock` `cast`? | Eligible for `14-lock` `cohort`? | Notes |
|---|---|---|---|---|---|
| `PERSON` | `individual` (default), `hypothetical-simile` | Yes | Yes (`individual` only) | No | Named historical, mythological, or biblical persons |
| `DEITY` | `individual` (default), `class` (e.g. `Dèi pagani`, `Muse`) | Yes | Yes | No | `Dio`, `Cristo`, pagan deities, `Fortuna` when acting/mentioned |
| `CREATURE` | `individual` (e.g. `Lonza`, `Lupa`, `Caronte`, `Alichino`), `class` | Yes | **Yes** | No (wardens/beasts excluded from resident soul cohort) | Fixes v1 omission of the three beasts / monsters from `cast` |
| `GROUP` | `class` (default), `generic` | Yes | Yes | Yes (when `present` resident souls; LLM excludes factions/demonyms merely mentioned) | `Beati`, `Angeli neutrali`, demonymic groups |
| `PLACE` | `place` | Only in a scene that calls upon it (vocative, or a verbless "Ahi serva Italia"); then a `non-person` node | No | No | Feeds `setting`, `10-topography`, and `14-lock` `refer` |
| `ASTRONOMY` | `non-person` (default), `individual` (when personified/agentive) | Only if referenced in `relations` | No | No | Always emits `14-lock` `refer` when `text != canonical` (`pianeta...` → `Sole`) |
| `WORK`, `OTHER` | `non-person` | Only if referenced in `relations` | No | No | Emits `14-lock` `refer` when `text != canonical`; `WORK` incipits license liturgical titles in `15-digest` |
| *(non-entity)* | `individual`, `class`, `generic`, `hypothetical-simile`, `set`, `place`, `non-person` | Yes (except `place`, `deictic`) | `individual`, `class`, `generic` (`set` expands to members) | `class`, `generic` (minus reader apostrophes `lettor`/`lettore`) | Covers unnamed souls (`color che son contenti nel foco`), `un leone` → `Leone`, simile vehicles (`quei che con lena affannata...`), and `1pl` sets (`["Dante", "Virgilio"]`) |

### Five facet rules in Stage A

1. **Fixed entity anchors & lexical hints (code pre-fill, no LLM)**
   - Every mention in `c.entities()` whose `start_line` lies in `[s, e]` enters the scene's
     referent table automatically with its upstream `canonical` and `category`.
   - Inject `c.glossary()` false-friend / archaic notes for lemmas occurring in `[s, e]` (e.g.
     *piaggia* = "deserted slope, not beach", *parenti* = "parents, not relatives", *noia* =
     "anguish, not boredom") as compact lexical notes in the scene prompt.

2. **Coreference over three bounded slot classes**
   - **Pronoun & clitic slots (`case`, total coverage check)**: iterate `c.case_slots()` in `[s, e]`.
     Deterministically **skip** slots where `is_relative` (2,984 of 13,725 corpus-wide; antecedent
     is already in `dep`), `is_pleonastic` (passive/impersonal `si` and non-argument reflexives,
     including fused `verb+pronoun` reflexives), `is_adverbial` (locative/ablative/genitive
     `ci`/`vi`/`ne`), or propositional/negative neuter lemmas (`ciò`, `nulla`, `niente`). Every
     remaining referential slot **must** resolve to a referent ID (or set referent
     `["Dante", "Virgilio"]` for 1pl, or `(unknown)`), checked against self-echo (`io` may never
     resolve to `"io"`).
   - **Implicit finite subjects (`pro_drop`, total coverage check)**: iterate `c.skel()` tuples in
     `[s, e]` where `skel.implicit_subject_kind(...) == "finite_pro_drop"`. This deterministically
     excludes `"impersonal"` zero-subject verbs (*Inf.* 3:1 `Per me si va`), `"nonfinite"` clauses,
     and `"verbless_head"` elliptical speaker roots (*Inf.* 1:130 `130.2 io` in `E io a lui:`, which
     is already covered by its nominative `case` slot). Supply `conj`-aware `pro_drop_features` and
     any relative `antecedent` as prompt hints.
   - **Role / deictic / bare-species NPs (`role_np`, closed-coordinate selective check)**: present
     non-entity `c.np()` spans in `[s, e]` by coordinate `[line, start, end, head]`. Rather than
     forcing resolutions on abstract nouns (`la paura`, `il sonno`), the model selectively emits
     `role_np` bindings for animate/person/creature/place NPs (`'l mio maestro` → `Virgilio`,
     `una lonza` → `Lonza`, `chi per lungo silenzio parea fioco` → `Virgilio`, `questo loco` →
     current place), with **mandatory** coverage enforced on `vocative` NPs and unresolved human/
     animate subjects/addressees of speech predicates. Validator checks exact coordinate existence in
     `c.np_rows()`.

3. **Speech speaker & addressee (`c.quotes()` + `quotes.quote_frame`)**
   - Key each `QuoteSpan` to the scene containing `span.start_line` (all 1,222 spans accounted for).
   - Before any LLM call, run `qf = quotes.quote_frame(c, span)` (after `coref` slots are resolved):
     - *Speaker*: resolved referent of any elliptical speaker head (`E io a lui:` → `130.2 io`),
       resolved `subj` of a governing/parataxis verbal inquit (`gridai`, `Rispuosemi`), or unique
       resolved 1sg referent inside `qf.first_person` (`own` region).
     - *Addressee*: resolved `iobj` / `obl:a` of the verbal/elliptical inquit, resolved `vocative`
       inside `own` region, or unique remaining `present` cast member (`present` minus `speaker`).
       The last two yield to an addressee the model names.
   - First and second person singular slots inside the quote then take these two referents
     (`coref` `source: "speech"`; 3,428 of the 9,808 slots code does not fix beforehand). The
     model lists such a slot only when it refers to someone else.
   - Record `speaker_source` (`code` | `llm` | `patch`) and `addressee_source` (`code` | `llm` |
     `none` | `patch`) independently so deterministic vs. residual decisions remain measurable on
     both ends.

4. **Setting, presence continuity across multi-scene quotes, and cohort**
   - **Setting**: chosen from `PLACE` entities and locative NPs in `[s, e]` (or `mode: "carry"`,
     `surface: "-"` inheriting the prior scene's final setting). Populate `en` deterministically
     from `c.glossary()` when the setting binds to a `PLACE` entity or `realm_term` lemma, else via
     a short English gloss in Turn 2a.
   - **Presence (`cast`) & cross-scene continuity**:
     - Seed `present` automatically from: (a) `literal`-frame participants in `[s, e]`, and
       (b) the resolved `speaker` and `addressee` of **any active `QuoteSpan` overlapping `[s, e]`**
       (even when `span.start_line < s`, fixing the 411 mid-quote scene splits such as *Inf.*
       1:67–75 and 1:76–78 where either Dante or Virgilio lacks an in-scene pronoun).
     - When `setting[0].mode == "carry"` (or same location), pass the previous scene's `present`
       figures (notably pilgrim `Dante` and current guide) in the closed candidate roster so silent
       on-stage listeners remain `present` unless they depart; `reported`/`prophecy`/`simile`-only
       referents and `hypothetical-simile` figures stay `mentioned` (or excluded for simile
       vehicles). Every `cast` entry cites an in-scene `[a, b]` `basis` (defaulting `[s, e]` for
       carried/enclosing-quote figures).
   - **Cohort**: derived in code by filtering `present` cast to `class`/`generic` soul-classes
     (excluding `CREATURE` wardens and `lettor`/`lettore`); calls a closed-list LLM pick only when
     ≥2 candidate classes co-occur in the same scene (matching `13-cohort`).

5. **Skeleton-anchored frames, relations, and similes**
   - Every relation record cites an owning `c.skel()` predicate coordinate `[line, token]` with
     `line ∈ [s, e]`, assigns `frame ∈ {literal, simile, prophecy, reported}`, maps diegetic binary
     relations onto `CLOSED_VOCAB ∪ {relates-to}` ([`07-relations/measure.py`](07-relations/measure.py),
     cross-checked against `c.skel()` verb lemmas and `lexicon.tsv` `verb:*` classes), and resolves
     both participants (`subj`, `obj`) to scene referent IDs (preserving `subj_surface` /
     `obj_surface` when distinct from canonical).
   - Participants may lift syntactic `obj`, `iobj`, `obl:*`, `attr`, and coordinated members
     (`skel.arg_conjuncts`), so one `skel` coordinate may emit **0, 1, or multiple** binary edges,
     uniquely keyed by `(skel, predicate, subj, obj)`. Non-reflexive `subj == obj` collisions (such
     as v1's *mi ritrovai* → `Dante meets Dante`) are rejected at validation time.
   - **Similes (`frame: "simile"`)**: `dante-corpus` `skel()` already attaches 169 nominal/pronoun
     comparisons via `role="obl:come"` / `"obl:quale"` (e.g. *Inf.* 1:26 `volse` →
     `obl:come` at `22.3 quei`) and clausal comparisons via `advcl` with `come`/`quale` markers
     (*Inf.* 1:58 `fece`). Anchor `frame: "simile"` (`predicate: "compares"`) on that matrix `skel`
     predicate `[line, token]`, with `subj` = tenor referent and `obj` = vehicle referent.

### Harness-backed execution (`dante_corpus.harness`), bounded retries, and sparse patches

All model-calling passes in `dante-analyze` run through `dante_corpus.harness.CorpusRunner`
(`../dante-corpus/docs/HARNESS.md`), keeping prompts in `interpretations/PROMPT.md` (`load_prompts`
SHA-256 `prompt_digest`), persisting each settled scene immediately via `LayerAdapter.save_unit()`,
resuming strictly from `interpretations/<canticle>/NN.jsonl`, and testing deterministically offline
with `StubGenerate`:

- **Pass 0 (`ReadingAdapter`, `interpret_reading`)**: optional cold-start pass (`--fresh-reading`)
  generating clean coordinate-aware deliberation prose over `bracketed(u_start, u_end)` +
  `c.glossary()` hints; skipped by default when seeding tag-stripped prose from `03-reading`.
- **Pass 1 (`CorefAdapter`, `interpret_coref`)**: scene-scoped `UnitSpec(canticle, canto, s, e)`
  over fixed-context `run_unit_loop`; validates total coverage on residual `case_slots` and
  `finite_pro_drop`, coordinate validity on `role_np`, `QuoteFrame`-first `speech`, `setting`, and
  `cast` via line-grounded `Violation`s (`<verdict>` self-correction); writes `relations: null` to
  mark `coref` settled while `relations` remains pending.
- **Pass 2 (`RelationsAdapter`, `interpret_relations`)**: passes the settled closed referent table +
  referent-annotated `skel()` tuples; deterministically settles `<2`-referent / `0`-`skel` scenes
  to `relations: []` with zero model calls; validates `skel` coordinates, `CLOSED_VOCAB`, `frame`,
  referent IDs, and `subj != obj`.
- **Post-draft sparse patches (`InterpretationSession`)**: allow targeted coordinate-level fixes
  (human review or guided LLM review) with full canto re-validation and atomic write, mirroring
  `dante_corpus.editing.EditSession` instead of regenerating whole cantos.

---

## Stage B & Stage C — deterministic KG, topography, and context lock

1. **`08-kg` export (pure code)**:
   - `nodes.jsonl`: fold eligible referents globally across all three canticles (`{id, type, members}`).
     Reconcile any cross-canto `kind` disagreement on non-entity `fold_key`s deterministically
     (majority vote with tie-break + stderr audit warning).
   - `edges.jsonl`: emit from the assembled events: `verb`, role, and negation, with `predicate`
     holding the label from the verb table when there is one, else `null`
     (provisional until Step 4). Recover `asserter` for
     `reported`/`prophecy`/`simile` edges via token-accurate `quotes.enclosing_quote(c, tuple(skel))`
     (fixing single-line quote/narration ambiguity). In `subj`/`obj` `{tag, name, node}`, `name`
     carries `subj_surface` (or canonical), `node` carries the resolved node ID, and `tag` carries
     the formatted coordinate string `"line.token"` (provisional until Step 4).
   - `speech_edges.jsonl`: emit one record per `c.quotes()` span in depth-first `walk_quotes` order,
     deriving `signal` (`"strong"` / `"weak"` / `"inquit"` / `"llm"` / `"none"`) and `flags`
     (v1's `["cross-scene"]` depends on the partition and moves to the lock) from `quote_frame` and
     `speaker_source`.
2. **Topography (`10-topography` adapted)**:
   - Read the changes of `setting` (`surface`, `en`, first verse) from `interpretations/` instead of the
     per-scene `09-location`, and switch canto enumeration from `MARKUP_DIR` to `dc.cantos(canticle)`.
   - Keep positional region-walk & `<canticle>.clusters.txt` boundary cache (CoT-off same/new check).
3. **Scenes**: see [[5] Scenes](#5-scenes). Boundary and title questions are its only model calls.
4. **`14-lock` export (pure code)**, one `[[scene]]` per derived scene:
   - Emit `14-lock/<canticle>/NN.toml` with the exact `[[scene]]` schema documented in
     [`14-lock/README.md`](14-lock/README.md) (`lines`, `title`, `location`, `region`, `cohort`,
     `cast`, `speech`, `refer`, `relations`, `simile`, `basis`).
   - **Upgraded `refer` derivation**: emit `{ phrase = surface, line = start_line, resolves = canonical }`
     (deduped, in verse order) for **every** scene `c.entities()` mention and resolved `role_np`
     where `surface != canonical`—covering both periphrases (`pianeta...` → `Sole`,
     `quel giusto figliuol d'Anchise` → `Enea`, `'l mio maestro` → `Virgilio`) and archaic-to-canonical
     orthography shifts (`Iulio` → `Giulio Cesare`, `Cammilla` → `Camilla`, `Minòs` → `Minosse`).
     Because [`15-digest/conformance.py`](15-digest/conformance.py) already licenses **both
     `phrase` and `resolves`**, this enriches `14-lock` toward [`ref/inferno-01.toml`](ref/inferno-01.toml)
     while maintaining 100% backward conformance with existing committed `15-digest` prose.

---

## Granular invalidation via `dante-corpus` view hashes (resolving `KG-PROBLEM.md`)

Comparing `corpus_hashes` in `interpretations/<canticle>/NN.jsonl` against
`dc.canto(canticle, canto).hashes()` (the first design also compares `scenes_hash`):

- A `dante-corpus` change confined to `dep` that leaves `skel`, `entity`, `case`, and `quotes`
  hashes unchanged triggers **zero** LLM invalidation.
- A change to `glossary` updates prompt hints / deterministic `en` place glosses without invalidating
  coordinate validity; re-exporting `14-lock` is pure code.
- A change to the scene partition reaches only the titles, `14-lock`, and `15-digest`. A change to an answer
  can move a boundary, so scenes are derived again after every change of the graph.
- A change to `skel`, `entity`, `case`, or `quotes` diffs only the affected
  coordinates and marks those items stale for targeted rerun or `InterpretationSession` patch
  review.
- **Sequential topography invalidation**: because `10-topography` carries `walk.current` from Canto
  $k$ into Canto $k+1$, changing a `setting` inside Canto $k$ invalidates `<canticle>.clusters.txt`
  entries for Canto $k$, and cascades to Canto $k+1..N$ **only if** Canto $k$'s final named region
  changed.
- `08-kg` and `14-lock` regenerate deterministically in seconds; `15-digest` regenerates only scenes
  whose rendered `14-lock` `[[scene]]` table hash changed.

---

## Existing codebase map: keep, adapt, or retire

| Current path | Fate in re-architecture | Notes for implementer |
|---|---|---|
| `01-scenes/` | **Baseline until cutover, then retire** | v1 partition, compared with the derived scenes (X6); still read by the first design and by X1 |
| `03-reading/` | **Retire at cutover** | Not part of the main flow; was the input of experiment X1 |
| `02-markup/` | **Retire at cutover** | Completely replaced by `dante_corpus` `case_slots`, `np`, `skel`, `entities` |
| `04-tags/`, `05-registry/`, `06-speech/`, `07-relations/` | **Retire at cutover** | Replaced by `interpretations/` + deterministic `08-kg` exporter (promote `07-relations/measure.py` `CLOSED_VOCAB` into `dante_analyze/`) |
| `09-location/`, `11-presence/`, `12-addressee/`, `13-cohort/` | **Retire at cutover** | Replaced by `interpretations/` facets + code derivations |
| `10-topography/` | **Adapt** | Read `setting` from `interpretations/` and canto list from `dante_corpus`; keep positional walk & `.clusters.txt` cache |
| `08-kg/`, `14-lock/` | **Keep output schema & checks; rewrite builders** | Pure-code exporters reading `interpretations/` + topography + `dante_corpus` |
| `15-digest/` | **Adapt** | Remove `read_markup` / `number_scene` from `digest.py` (build the prompt from the lock and the verse with its bindings, without a reading); optionally license `WORK` / `foreign.tsv` Latin incipits in `conformance.py`; keep 99.5% conformance gate |
| `ref/` | **Keep** | `ref/inferno-01.toml` evaluation and structural comparison anchor |
| `dante_analyze/cli.py` | **Redesign freely (no CLI back-compat needed)** | No external CLI consumers exist; drop retired v1 subcommands (`reading`, `tags`, `registry`, `speech`, `relations`, `cohort`) and expose clean subcommands over the new architecture (`scenes`, `interpret`, `topography`, `kg`, `lock`, `digest`, `check`) |
| `dante_analyze/corpus.py`, `checkpoint.py`, `prompts.py` | **Adapt / slim down** | Switch `available_cantos` off `MARKUP_DIR` to `dc.cantos`; replace retired `## Scene` text-pass loaders with `load_interpretations` |
| `dante_analyze/llm.py`, `_paths.py` | **Keep** | Shared `llm7shi.Client` gateway and path constants (add `INTERPRETATIONS_DIR`) |
| `dante_analyze/marks.py`, `quotespans.py`, surface heuristics in `labels.py` | **Retire at cutover** | Replaced by `dante_corpus.quotes`, `corpus_adapter.py`, and `interpretation.py` |
| `experiments/` (new) | **Add after mainline cutover** | Houses blind / withheld-`entities()` & withheld-`glossary()` obscure-work transfer benchmarks |

---

## Staged migration & verification plan

1. **Step 0 — Upstream readiness & vocabulary check**
   - Confirm `../dante-corpus` Phase 1A helpers (and Phase 3 `resources/glossary/` when landed) pass
     `make -C ../dante-corpus check && uv sync`.
   - Cross-check `CLOSED_VOCAB` (`07-relations/measure.py`) against `c.skel()` Italian verb lemmas
     (and `lexicon.tsv` `verb:*` classes) and codify the deterministic `category × kind` mapping
     table in `dante_analyze/`.
2. **Step 1 — Core modules & *Inferno* 1 spike**
   - Implement `dante_analyze/corpus_adapter.py` (scene ↔ `enclosing_unit_range` & scoped
     `bracketed`, canto-wide + in-scene `entities()` & `glossary()` pre-fill, `case_slots` /
     `finite_pro_drop` / `role_np` extraction, `quote_frame` speaker/addressee narrowing, active
     `QuoteSpan` + carried-setting `cast` seeding).
   - Implement `dante_analyze/interpretation.py` (`interpretation-v1` JSONL I/O, `03-reading`
     tag-stripped prose importer, coordinate validators, `InterpretationSession` sparse patching,
     hash-based staleness check).
   - Run Stage A on *Inferno* 1, export staging `08-kg` and `14-lock`, and verify against v1 outputs
     and [`ref/inferno-01.toml`](ref/inferno-01.toml) (specifically verifying the mid-unit split at
     lines `37–43`, the three beasts in `cast`, cross-scene speech continuity at `67–75` / `76–78`,
     and expanded `refer` entries).
   - **Done** with the first Stage A design; runs 1–5 are its record and the baseline for X5.
3. **Step 2 — Rebuild as frame, questions, and assembly**
   - a. In `dante-corpus`: inflection of nominals and its checks, correction of the annotations it finds
     wrong, then the link and candidate views. Candidates rely on gender and number, so this comes first.
     **Done**: `Canto.links()` and `Canto.candidates()`.
   - b. Answer key for *Inferno* 1 and 5; score X3 with it. **Drafted** in [`ref/answers/`](ref/answers/README.md),
     to be confirmed by the maintainer. X3: 38 links right, none wrong.
   - c. The reference, speech, and identity questions, with switches for the reading and the session; X1, X2.
     **Implemented**; first run on 2026-12-25 with `google:gemma-4-31b-it`. X2: independent calls, since the
     session called the couple of *Inferno* 5 "the lustful" in all three runs and its input grew to 18,000
     tokens within 27 verses. X1: no reading. Many options were missing or ambiguous, so they were corrected
     and both conditions run again: of 282 figures over three runs, each had 279 right and the same 3 wrong
     (*colui*, 1:129). `base` found Paolo, Francesca, and Gianciotto without being told; the reading made
     the run a fifth shorter (78 against 95 minutes) but has to be written and reviewed first. The options were
     corrected on these same verses, so the whole of cantos 1 and 5 was then asked once: 301 of 318 figures
     right. Nine of the 17 wrong came from joining groups by a shared description, and four from naming the
     *colui che* of a simile; both are now left to code. The same answers then give 316, two of them because
     the key was too narrow (1:18, 5:139).
     Code: `dante_analyze/frame.py`, `questions.py`, `scoring.py`, and
     [`interpretations/ask.py`](interpretations/README.md#questions-step-2c). With the answers of the key, cantos 1
     and 5 take about 55 and 95 questions. Until the first design is retired, answers go to a folder of their own.
   - d. Try one canto not seen so far (*Inferno* 13) and check it against the commentaries, without a key.
     **Done** on 2026-12-25: 108 answers, about 40 of 205 positions wrong (80% right; 88% up to line 108, 63%
     after it), so the 95% of cantos 1 and 5 does not carry over. *L'altro* (13:119) was left unknown and
     twelve positions of Iacopo da Santo Andrea went to Lano or stayed unnamed; the *nere cagne* were named
     Arpie. Missing options, missing questions and wrong annotations were part of it and have been corrected.
     To be measured on another unseen canto. Corrections: `interpretations/corrections/inferno/13.tsv`.
     Assembly: **implemented** in `dante_analyze/assembly.py`
     ([`interpretations/assemble.py`](interpretations/README.md#assembly-and-corrections)). The noun table,
     which tells persons and creatures from things, and the verb table are **drafted** in `interpretations/tables/`.
     Still to do: X4, the later questions, the `08-kg` / `14-lock` builders, X5.
   - e. Scenes derived from the graph, and the lock cut by them; X6.
   - f. Scale to all 100 cantos once X5 is at least as good as the baseline.
4. **Step 3 — Full topography, KG, lock, and digest gate**
   - Adapt `10-topography` and `15-digest` off `02-markup` / `03-reading`, export `08-kg` and
     `14-lock` across all 100 cantos, and run `make -C 15-digest check` (must hold or beat 99.5%
     lock conformance).
5. **Step 4 — Cutover & `experiments/` suite**
   - Remove retired `01–07`, `09`, `11–13` directories, `marks.py`, and `quotespans.py` (preserved in
     Git history), update `Makefile`, `README.md`, `OVERVIEW.md`, `ARCHITECTURE.md`, `PLAN.md`, and
     `KG-PROBLEM.md`, and extract blind transfer evaluation into `experiments/`.
   - Once the rebuild is complete, check the connection to `dante-dravidian`: whether it reads `14-lock` only or
     also `08-kg/edges.jsonl`, whether `null` in `predicate` and the coordinate in `tag` suit it, and whether
     anything there is keyed to the v1 scene ranges. Until then it does not constrain the formats.

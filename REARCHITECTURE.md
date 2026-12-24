# Re-architecture: coordinate-anchored interpretation over `dante-corpus`

## Cold-start checklist (read this first in a fresh session)

This branch (`rearchitecture`) holds the **design specification only**; the working tree still
contains the completed v1 15-pass pipeline (`01-scenes` through `15-digest`) on all 100 cantos so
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

## Target architecture

External downstream contracts—the assembled knowledge graph
(`08-kg/<canticle>/{nodes,edges,speech_edges}.jsonl`), the per-scene translation context lock
(`14-lock/<canticle>/NN.toml`), and the conformance-checked digest (`15-digest/`)—stay intact.
Internally, intermediate passes `02` through `13` (including `03-reading/`, whose clean narrative
prose moves into `interpretations/`) collapse into **one coordinate-anchored interpretation file per
canto** (`interpretations/<canticle>/NN.jsonl`) plus deterministic code views:

```text
dante-corpus (6 reviewed views + quotes + glossary + hashes) ──┐
                                                               ▼
01-scenes (1,796 scene ranges) ──> [A] Canto interpretation store (interpretations/<canticle>/NN.jsonl)
                                         │  1. Code pre-fill from entities / case_slots / skel / quote_frame / glossary
                                         │  2. Scene-scoped LLM draft (Turn 1 reading → Turn 2a/2b JSON)
                                         │  3. Validation, partial-accept retry & sparse review patches
                                         ▼
                                   [B] Consolidation & KG views (code-first)
                                         ├── global node table + topography regions (10-topography adapted)
                                         └── 08-kg/<canticle>/{nodes,edges,speech_edges}.jsonl
                                         ▼
                                   [C] Translation context lock (pure code)
                                         └── 14-lock/<canticle>/NN.toml
                                         ▼
                                   [D] Consumers & experiments
                                         ├── 15-digest/ (adapted off 02-markup; 99.5% lock-conformance gate)
                                         └── experiments/ (blind / withheld-entity transfer benchmarks)
```

---

## Scene partition vs. syntactic parse units

Across all 100 cantos, `01-scenes` defines **1,796 scenes**, while `dante-corpus` groups verses into
**3,477 dependency parse units** (`c.unit_ranges()`):

- **0 entity mentions** cross an `01-scenes` boundary.
- **66 scene boundaries** fall inside a multi-clause parse unit (typically at a semicolon, e.g.
  *Inferno* 1 scene `37–43` inside parse unit `37–45`, or *Inferno* 2 scene `52–57` overlapping unit
  `55–66`).
- **411 scene boundaries** fall inside a multi-scene `QuoteSpan`.

**Rule**: Keep the existing `01-scenes` line ranges unchanged so `14-lock`, `15-digest`, and
[`ref/inferno-01.toml`](ref/inferno-01.toml) remain directly comparable. Bridge the 66 mid-unit
splits and 411 mid-quote splits in `dante_analyze/corpus_adapter.py`:

- For scene `[s, e]`, compute `(u_start, u_end) = c.enclosing_unit_range(s, e)` along with
  `c.bracketed(u_start, u_end)` and all overlapping `QuoteSpan`s.
- Render `[u_start, u_end]` as **read-only syntactic context** so cross-line governors, subjects,
  and inquit verbs are never cut off, while **storing and validating scene `[s, e]` decisions
  strictly on coordinates whose owning line (`line`, `start_line`, or `QuoteSpan.start_line`) lies
  in `[s, e]`**.

---

## Stage A — coordinate-anchored interpretation (`interpretations/<canticle>/NN.jsonl`)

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
   - `edges.jsonl`: emit directly from `interpretations/` `relations`. Recover `asserter` for
     `reported`/`prophecy`/`simile` edges via token-accurate `quotes.enclosing_quote(c, tuple(skel))`
     (fixing single-line quote/narration ambiguity). In `subj`/`obj` `{tag, name, node}`, `name`
     carries `subj_surface` (or canonical), `node` carries the resolved node ID, and `tag` carries
     the formatted coordinate string `"line.token"` (or `null` if consumers ignore `tag`; verify
     against `dante-dravidian` at Step 1).
   - `speech_edges.jsonl`: emit one record per `c.quotes()` span in depth-first `walk_quotes` order,
     deriving `signal` (`"strong"` / `"weak"` / `"inquit"` / `"llm"` / `"none"`) and `flags`
     (`["cross-scene"]`) from `quote_frame` and `speaker_source`.
2. **Topography (`10-topography` adapted)**:
   - Read per-scene `setting` (`surface`, `en`) from `interpretations/` instead of `09-location`,
     and switch canto enumeration from `MARKUP_DIR` to `SCENE_DIR` / `dc.cantos(canticle)`.
   - Keep positional region-walk & `<canticle>.clusters.txt` boundary cache (CoT-off same/new check).
3. **`14-lock` export (pure code)**:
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

Comparing `corpus_hashes` and `scenes_hash` in `interpretations/<canticle>/NN.jsonl` against
`dc.canto(canticle, canto).hashes()` and `01-scenes/<canticle>/NN.json`:

- A `dante-corpus` change confined to `dep` that leaves `skel`, `entity`, `case`, and `quotes`
  hashes unchanged triggers **zero** LLM invalidation.
- A change to `glossary` updates prompt hints / deterministic `en` place glosses without invalidating
  coordinate validity; re-exporting `14-lock` is pure code.
- A change to `skel`, `entity`, `case`, `quotes`, or `01-scenes` diffs only the affected
  coordinates/scenes and marks those items stale for targeted rerun or `InterpretationSession` patch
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
| `01-scenes/` | **Keep as-is** | Authoritative 1,796-scene segmentation (`load_scenes`) |
| `03-reading/` | **Migrate into `interpretations/` & retire at cutover** | Strip `**Tag Resolutions:**` bullets when seeding `reading` in `NN.jsonl` |
| `02-markup/` | **Retire at cutover** | Completely replaced by `dante_corpus` `case_slots`, `np`, `skel`, `entities` |
| `04-tags/`, `05-registry/`, `06-speech/`, `07-relations/` | **Retire at cutover** | Replaced by `interpretations/` + deterministic `08-kg` exporter (promote `07-relations/measure.py` `CLOSED_VOCAB` into `dante_analyze/`) |
| `09-location/`, `11-presence/`, `12-addressee/`, `13-cohort/` | **Retire at cutover** | Replaced by `interpretations/` facets + code derivations |
| `10-topography/` | **Adapt** | Read `setting` from `interpretations/` and canto list from `01-scenes` / `dante_corpus`; keep positional walk & `.clusters.txt` cache |
| `08-kg/`, `14-lock/` | **Keep output schema & checks; rewrite builders** | Pure-code exporters reading `interpretations/` + topography + `dante_corpus` |
| `15-digest/` | **Adapt** | Remove `read_markup` / `number_scene` from `digest.py` (build Turn 1 from `dante_corpus` lines + `interpretations/` `reading`); optionally license `WORK` / `foreign.tsv` Latin incipits in `conformance.py`; keep 99.5% conformance gate |
| `ref/` | **Keep** | `ref/inferno-01.toml` evaluation and structural comparison anchor |
| `dante_analyze/cli.py` | **Redesign freely (no CLI back-compat needed)** | No external CLI consumers exist; drop retired v1 subcommands (`reading`, `tags`, `registry`, `speech`, `relations`, `cohort`) and expose clean subcommands over the new architecture (`scenes`, `interpret`, `topography`, `kg`, `lock`, `digest`, `check`) |
| `dante_analyze/corpus.py`, `checkpoint.py`, `prompts.py` | **Adapt / slim down** | Switch `available_cantos` off `MARKUP_DIR` to `SCENE_DIR` / `dc.cantos`; replace retired `## Scene` text-pass loaders with `load_interpretations` |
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
   - Confirm whether `dante-dravidian` reads `14-lock` only or also `08-kg/edges.jsonl` `subj.tag`.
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
3. **Step 2 — Scale Stage A to all 100 cantos**
   - Generate `interpretations/<canticle>/NN.jsonl` across all three canticles with Turn 2a/2b
     partial-accept retry, then resolve flagged residuals with `InterpretationSession` sparse patches.
4. **Step 3 — Full topography, KG, lock, and digest gate**
   - Adapt `10-topography` and `15-digest` off `02-markup` / `03-reading`, export `08-kg` and
     `14-lock` across all 100 cantos, and run `make -C 15-digest check` (must hold or beat 99.5%
     lock conformance).
5. **Step 4 — Cutover & `experiments/` suite**
   - Remove retired `02–07`, `09`, `11–13` directories, `marks.py`, and `quotespans.py` (preserved in
     Git history), update `Makefile`, `README.md`, `OVERVIEW.md`, `ARCHITECTURE.md`, `PLAN.md`, and
     `KG-PROBLEM.md`, and extract blind transfer evaluation into `experiments/`.

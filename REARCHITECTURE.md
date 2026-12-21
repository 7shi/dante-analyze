# Re-architecture: coordinate-anchored interpretation over `dante-corpus`

## Cold-start checklist (read this first in a fresh session)

This branch (`rearchitecture`) holds the **design specification only**; the working tree still
contains the completed v1 15-pass pipeline (`01-scenes` through `15-digest`) on all 100 cantos so
new outputs can be diffed against v1 before cutover.

1. **Workspace & upstream dependency**:
   - Companion repository `../dante-corpus` (editable dependency in [`pyproject.toml`](pyproject.toml))
     is **complete across all 100 cantos** (`annotations/<canticle>/NN.jsonl`, schema `token-v1`).
   - Before writing code, verify the sibling checkout and refresh this repo's lock/environment:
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
     `docs/EDITING.md` (transactional sparse-patch pattern), and `docs/PHRASE_BRACKETING.md`.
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

An earlier July 2026 draft of this document anticipated moving morphosyntax upstream while assuming
`dante-analyze` would still discover entities from an unreviewed NP list and treat raw one-shot LLM
outputs as uneditable experimental data. Since then, **`dante-corpus` has been completed across all
100 cantos** with reviewed six-layer annotations, derived views, and transactional editing.

### Upstream `dante_corpus` API quick reference

All reads come from `import dante_corpus as dc` (`c = dc.canto(canticle, number)`), plus
`dante_corpus.analysis.load(canticle, number)` for dependency parse units and `dante_corpus.skel`
helpers. Every coordinate is **1-based `(line, token)`** over alphabetic tokens:

| `dante_corpus` call | Returned types & key fields | Old `dante-analyze` work it replaces |
|---|---|---|
| `c.lines()` | `tuple[Line, ...]` (`no`, `text`, `tokens`) | Raw text loading |
| `c.morph()` | `dict[int, tuple[MorphRow, ...]]` (`word`, `lemma`, `pos`, `gender`, `number`, `person`, `tense`, `mood`, `note`; fused POS joined by `+`, e.g. `verb+pronoun`) | Ad-hoc capitalization / morphology heuristics in `labels.py` |
| `c.case()` | `dict[int, tuple[CaseRow, ...]]` (`line`, `token`, `word`, `case` from `nominative`, `accusative`, `dative`, `genitive`, `ablative`, `locative`, `vocative`, `reflexive`; fused clitic slots joined by `+`, e.g. `dative+accusative`) | `02-markup` `[..]` pronoun spotting, parked pronoun lexicon checks, `fix_elision` |
| `c.dep()`, `c.bracketed()`, `c.phrases()` | `DepRow` (`line`, `token`, `word`, `deprel`, `head_line`, `head_token`); query-time constituent brackets with `{n}` discontinuity labels | Re-reading raw verse text to guess clause boundaries, vocatives, and hyperbaton |
| `c.np()` | `tuple[NPSpan, ...]` (`line`, `start`, `end`, `head`, `text`, `np_id`, nested `children`; clitic mentions start with `+`, e.g. `+mi`, `+si`, `+ne`, with `start == end == head`) | Inline `{..}` / `[..]` string markup and `number_scene` `[1]..[k]` tag numbering |
| `c.skel()` + `dante_corpus.skel` | `tuple[SkelTuple, ...]` (`line`, `token`, `word`, `skel_id`, `args` of `SkelArg(role, arg_line, arg_token)`); implicit subjects carry `role="subj"` and `(0, 0)`. Helpers: `pro_drop_features`, `antecedent`, `arg_conjuncts`, `arg_np`, `arg_entity`, and `skel.props.proposition` (voice/passive/impersonal `si`, clause links) | `02-markup` `[+pronoun]` pro-drop insertion and raw syntactic tuple recovery in `07-relations` |
| `c.entities()`, `c.proper_nouns()` | `tuple[EntityMention, ...]` (`start_line`, `start_token`, `end_line`, `end_token`, `text`, `mention_type` ∈ `{proper, periphrasis, demonym}`, `category` ∈ `{PERSON, DEITY, CREATURE, PLACE, GROUP, ASTRONOMY, WORK, OTHER}`, `canonical`); corpus index at `../dante-corpus/resources/entity/index.tsv` | `02-markup` `{..}` name spotting, `04-tags` surface drift, most of `05-registry` `fold_key`/`aliases.txt`, and NP-census entity discovery |
| `c.quotes()` | `tuple[QuoteSpan, ...]` (`quote_id`, `start_line`, `end_line`, `start_col`, `end_col`, `marker`, `head`, `children`) | Unchanged input to `dante_analyze/quotespans.py` |
| `c.hashes()` | `dict[str, str]` SHA-256 per logical view (`text`, `morph`, `np`, `dep`, `skel`, `case`, `entity`, `quotes`) | Manual cache clearing and full-canticle invalidation ([`KG-PROBLEM.md`](KG-PROBLEM.md)) |

### Mainline vs. blind transfer experiments

Separating formal grammar into `dante-corpus` also separates the two goals previously entangled in
[`README.md`](README.md) ("Premise"):

1. **Mainline production store (`interpretations/` → `08-kg`, `14-lock`, `15-digest`)**: Consumes
   the **entire** reviewed `dante-corpus` snapshot—including `Canto.entities()` canonical names and
   categories—as fixed upstream anchors. Because one-shot LLM generation never passes without
   contextual residuals, the mainline follows the `dante-corpus` pattern: **LLM drafts + deterministic
   validation + reviewable sparse coordinate patches** (`InterpretationSession`), producing a
   maintainable single source of truth per canto for downstream consumers (`dante-dravidian`).
2. **Blind / obscured-canon experiments (`experiments/`)**: Withholds `Canto.entities()` canonical
   identities (or selected grammatical views) on held-out cantos to measure local-LLM referent
   resolution for obscure works with no external apparatus, scored offline against the reviewed
   mainline and `dante-corpus`. Keeping transfer benchmarks in `experiments/` preserves the
   methodology experiment without forcing the production pipeline to discard reviewed entity data or
   forbid post-draft corrections.

---

## Target architecture

External downstream contracts—the assembled knowledge graph (`08-kg/<canticle>/{nodes,edges,speech_edges}.jsonl`),
the per-scene translation context lock (`14-lock/<canticle>/NN.toml`), and the conformance-checked
digest (`15-digest/`)—stay intact. Internally, intermediate passes `02` through `13` collapse into
**one coordinate-anchored interpretation file per canto** (`interpretations/<canticle>/NN.jsonl`)
plus deterministic code views:

```text
dante-corpus (6 reviewed views + quotes + hashes) ──┐
                                                    ▼
01-scenes (1,796 scene ranges) ──> [A] Canto interpretation store (interpretations/<canticle>/NN.jsonl)
                                         │  1. Code pre-fill from entities / case / skel / quotes
                                         │  2. Scene-scoped LLM draft (Turn 1 reading → Turn 2a/2b JSON)
                                         │  3. Validation, partial-accept retry & sparse review patches
                                         ▼
                                   [B] Consolidation & KG views (code-first)
                                         ├── global node table + topography regions
                                         └── 08-kg/<canticle>/{nodes,edges,speech_edges}.jsonl
                                         ▼
                                   [C] Translation context lock (pure code)
                                         └── 14-lock/<canticle>/NN.toml
                                         ▼
                                   [D] Consumers & experiments
                                         ├── 15-digest/ (lock-conformance proof)
                                         └── experiments/ (blind / withheld-entity transfer benchmarks)
```

---

## Scene partition vs. syntactic parse units

Across all 100 cantos, `01-scenes` defines **1,796 scenes**, while `dante-corpus` groups verses into
**3,477 dependency parse units** (`analysis.load(canticle, canto).units`):

- **0 entity mentions** cross an `01-scenes` boundary.
- **66 scene boundaries** fall inside a multi-clause parse unit (typically at a semicolon, e.g.
  *Inferno* 1 scene `37–43` inside parse unit `37–45`, or *Inferno* 2 scene `52–57` overlapping unit
  `55–66`).
- **411 scene boundaries** fall inside a multi-scene `QuoteSpan`.

**Rule**: Keep the existing `01-scenes` line ranges unchanged so `14-lock`, `15-digest`, and
[`ref/inferno-01.toml`](ref/inferno-01.toml) remain directly comparable. Bridge the 66 mid-unit
splits in `dante_analyze/corpus_adapter.py`:

- For scene `[s, e]`, collect every `AnalysisUnit` overlapping `[s, e]` (covering `[u_start, u_end]`),
  along with `canto.bracketed()` and overlapping `QuoteSpan`s.
- Render `[u_start, u_end]` as **read-only syntactic context** so cross-line governors, subjects, and
  inquit verbs are never cut off, while **storing and validating scene `[s, e]` decisions strictly on
  coordinates whose owning line (`line`, `start_line`, or `QuoteSpan.start_line`) lies in `[s, e]`**.

---

## Stage A — coordinate-anchored interpretation (`interpretations/<canticle>/NN.jsonl`)

### Proposed JSONL file structure

One JSONL file per canto (`interpretations/<canticle>/NN.jsonl`), readable and diffable in Git:

1. **Line 1 — canto header record**:
   ```json
   {"schema":"interpretation-v1","canticle":"inferno","canto":1,"corpus_hashes":{"text":"...","morph":"...","case":"...","np":"...","dep":"...","skel":"...","entity":"...","quotes":"..."},"scenes_hash":"..."}
   ```
2. **Subsequent lines — one record per `01-scenes` scene `[s, e]`** in verse order:
   - `scene`: `[s, e]`, `title`: scene title from `01-scenes`
   - `reading`: free prose deliberation text (reused from `03-reading` or freshly generated)
   - `referents`: scene referent table mapping local referent IDs (or canonical names directly) to
     `{canonical, kind, members, source}` where `kind` reconciles `dante-corpus` categories with
     lock/cohort node types (`individual`, `generic`, `class`, `hypothetical-simile`, `place`, `set`,
     etc.; cf. `TYPES` in [`dante_analyze/nodes.py`](dante_analyze/nodes.py))
   - `coref`: resolutions for the scene's bounded reference slots:
     - `{"slot_type": "case", "coord": [line, token, slot_idx], "ref": ...}`
     - `{"slot_type": "pro_drop", "coord": [line, token], "ref": ...}` (for `skel` `subj == [0, 0]`)
     - `{"slot_type": "role_np", "coord": [line, start, end, head], "ref": ...}` (non-entity agent/place NPs)
   - `setting`: `{"mode": "explicit" | "carry", "ref": ..., "surface": ..., "basis": [a, b]}`
   - `cast`: `[{"ref": ..., "status": "present" | "mentioned", "source": "frame" | "llm" | "patch", "basis": [a, b]}]`
   - `speech`: `[{"quote_id": "1:65", "speaker": ..., "addressee": ..., "source": "code" | "llm" | "patch", "basis": [a, b]}]`
   - `relations`: `[{"skel": [line, token], "predicate": ..., "frame": "literal" | "simile" | "prophecy" | "reported", "subj": ..., "obj": ...}]`

### Five facet rules in Stage A

1. **Fixed entity anchors (code pre-fill, no LLM)**
   - Every mention in `canto.entities()` enters the scene's referent table automatically with its
     upstream `canonical` spelling and `category`.
   - Note that `dante-corpus` deliberately **excludes** bare pronouns and context-dependent role
     nouns (`'l duca`, `la donna`, `'l maestro`) from `canto.entities()`. Those stay in `coref`
     (`role_np`), which is where `dante-analyze` resolves `'l duca` → `Virgilio`.
   - Model input is needed on `entities()` only to sub-classify `PERSON`/`GROUP`/`CREATURE` into
     `individual` vs. `class` / `generic` vs. `hypothetical-simile` (required downstream by
     `11-presence` and `13-cohort`) or to disambiguate rare homonyms.

2. **Coreference over three bounded slot classes**
   - **Pronoun & clitic slots (`case`)**: iterate `canto.case()` rows in `[s, e]`, splitting
     `row.case.split("+")`. Skip non-referential pleonastic/passive/impersonal `si` slots (`dep`
     `deprel in ("expl:pass", "expl:impers")`, or impersonal `expl` per `skel.props`). Every
     remaining person/place slot resolves to a referent ID (or set referent `["Dante", "Virgilio"]`
     for 1pl `noi`, or `(unknown)`), checked against self-echo (`io` may never resolve to `"io"`).
   - **Implicit subjects (`pro_drop`)**: iterate `canto.skel()` tuples in `[s, e]` with a `subj`
     argument at `(0, 0)` (excluding impersonal zero-subject verbs). Supply `pro_drop_features` and
     any syntactic `antecedent` as hints in the prompt.
   - **Role / deictic NPs (`role_np`)**: `canto.np()` spans not already covered by `canto.entities()`
     that fill animate/locative roles or vocatives (`'l mio maestro`, `quel savio gentil`,
     `questo loco`).

3. **Speech speaker & addressee (`canto.quotes()`)**
   - Code narrows candidates per `QuoteSpan` before any LLM call:
     - *Speaker*: unique resolved 1sg referent (`case` pronoun or 1sg `pro_drop` predicate) inside
       `quotespans.own_region`, plus the resolved `subj` of any governing/adjacent inquit predicate
       (`disse`, `rispuose`, `cominciò`, `gridò`, …) in `dep`/`skel`.
     - *Addressee*: resolved `iobj` / `obl:a` of the governing inquit predicate, any `vocative`
       dependent inside `own_region`, else `present` cast minus `speaker`.
   - 0 or 1 candidate resolves in `code`; ≥2 (or 0 inside a quote with no 1st-person or inquit cue)
     goes to the LLM as a closed-roster pick, recording `source`.

4. **Setting, presence, and cohort**
   - **Setting**: chosen from `PLACE` entities and locative NPs in `[s, e]` (or `carry` `-` from the
     prior scene), feeding `14-lock` `location` and `10-topography`.
   - **Presence**: seeded by frame participation (`literal`-frame participants and literal
     speakers/addressees → `present`; `reported`/`prophecy`/`simile`-only and `hypothetical-simile`
     → `mentioned`), with explicit LLM/patch overrides for silent on-stage figures.
   - **Cohort**: derived by filtering the scene's `present` cast to `class`/`generic` soul-classes
     (calling a closed-list residual pick only when ≥2 classes co-occur, matching `13-cohort`).

5. **Skeleton-anchored frames & relations**
   - Every relation record cites a `canto.skel()` predicate coordinate `[line, token]`, assigns
     `frame ∈ {literal, simile, prophecy, reported}`, maps diegetic binary relations onto
     `CLOSED_VOCAB ∪ {relates-to}` ([`07-relations/measure.py`](07-relations/measure.py), re-checked
     against `canto.skel()` Italian predicate lemmas), and lifts syntactic argument coordinates to
     resolved referent IDs. Non-reflexive `subj == obj` collisions are flagged at validation time.

### Conversational split, partial retry, and sparse patches

- **Turn 1 — Reading (deliberation)**: replay committed [`03-reading`](03-reading/README.md) prose
  (or generate fresh prose in cold-start experiments).
- **Turn 2a — Referents, coref, speech residuals, setting & presence**: validate coverage and closed
  sets by coordinate; re-ask **only failed coordinates** in-conversation.
- **Turn 2b — Skeleton-anchored frames & relations**: pass the validated 2a referent table + scene
  `skel()` tuples; validate coordinates, `CLOSED_VOCAB`, `frame`, and referent IDs; re-ask only
  failed tuples.
- **Post-draft sparse patches (`InterpretationSession`)**: allow targeted coordinate-level fixes
  (human review or guided LLM review) with full canto re-validation and atomic write, mirroring
  `dante_corpus.editing.EditSession` instead of regenerating whole cantos.

---

## Stage B & Stage C — deterministic KG, topography, and context lock

1. **`08-kg` export (pure code)**:
   - `nodes.jsonl`: fold `Canto.entities()` canonicals, resolved non-entity epithets/classes, and
     `set` referents globally across all three canticles.
   - `edges.jsonl` & `speech_edges.jsonl`: emit directly from `interpretations/`, recovering
     `asserter` for `reported`/`prophecy`/`simile` edges from the innermost enclosing `QuoteSpan`.
2. **Topography (`10-topography` logic)**:
   - Fold per-scene `setting` surfaces into piecewise-constant canonical `region` runs per canticle
     (keeping the narrow CoT-off same/new boundary check for wording shifts).
3. **`14-lock` export (pure code)**:
   - Emit `14-lock/<canticle>/NN.toml` with the exact `[[scene]]` schema documented in
     [`14-lock/README.md`](14-lock/README.md) (`lines`, `title`, `location`, `region`, `cohort`,
     `cast`, `speech`, `refer`, `relations`, `simile`, `basis`).

---

## Granular invalidation via `dante-corpus` view hashes (resolving `KG-PROBLEM.md`)

Comparing `corpus_hashes` and `scenes_hash` in `interpretations/<canticle>/NN.jsonl` against
`dc.canto(canticle, canto).hashes()` and `01-scenes/<canticle>/NN.json`:

- A `dante-corpus` change confined to `dep` that leaves `skel`, `entity`, `case`, and `quotes`
  hashes unchanged triggers **zero** LLM invalidation.
- A change to `skel`, `entity`, `case`, or `01-scenes` diffs only the affected coordinates/scenes
  and marks those items stale for targeted rerun or patch review.
- `08-kg` and `14-lock` regenerate deterministically in seconds; `15-digest` regenerates only scenes
  whose rendered `14-lock` `[[scene]]` table hash changed.

---

## Existing codebase map: keep, adapt, or retire

| Current path | Fate in re-architecture | Notes for implementer |
|---|---|---|
| `01-scenes/` | **Keep as-is** | Authoritative 1,796-scene segmentation (`load_scenes`) |
| `03-reading/` | **Keep / reuse as Turn-1 seed** | Committed prose readings can seed Turn 1 in mainline migration |
| `02-markup/` | **Retire at cutover** | Completely replaced by `dante_corpus` `case`, `np`, `skel`, `entities` |
| `04-tags/`, `05-registry/`, `06-speech/`, `07-relations/` | **Retire at cutover** | Replaced by `interpretations/` + deterministic `08-kg` exporter (keep `07-relations/measure.py` `CLOSED_VOCAB` promoted into `dante_analyze/`) |
| `09-location/`, `11-presence/`, `12-addressee/`, `13-cohort/` | **Retire at cutover** | Replaced by `interpretations/` facets + code derivations |
| `10-topography/` | **Adapt** | Keep positional region-walk & `.clusters.txt` boundary cache, reading `setting` from `interpretations/` |
| `08-kg/`, `14-lock/` | **Keep output schema & checks; rewrite builders** | Pure-code exporters reading `interpretations/` + topography |
| `15-digest/`, `ref/` | **Keep** | End-to-end lock consumer (`conformance.py` 99.5% gate) and `ref/inferno-01.toml` structural anchor |
| `dante_analyze/llm.py`, `quotespans.py`, `_paths.py` | **Keep** | Shared `llm7shi.Client` gateway and column-aware quote containment |
| `dante_analyze/marks.py`, surface heuristics in `labels.py` | **Retire at cutover** | Replaced by `corpus_adapter.py` and `interpretation.py` |
| `experiments/` (new) | **Add after mainline cutover** | Houses blind / withheld-`entities()` obscure-work transfer benchmarks |

---

## Staged migration & verification plan

1. **Step 0 — Environment & vocabulary check**
   - Run `make -C ../dante-corpus check && uv sync`.
   - Cross-check `CLOSED_VOCAB` (`07-relations/measure.py`) against `canto.skel()` Italian predicate
     lemmas and write the deterministic mapping from `Canto.entities()` categories (`PERSON`, `DEITY`,
     `CREATURE`, `PLACE`, `GROUP`, `ASTRONOMY`, `WORK`, `OTHER`) to KG/cohort types.
2. **Step 1 — Core modules & *Inferno* 1 spike**
   - Implement `dante_analyze/corpus_adapter.py` (scene ↔ enclosing `AnalysisUnit` context,
     `entities()` pre-fill, `case`/`pro_drop`/`role_np` slot extraction, speech candidate narrowing).
   - Implement `dante_analyze/interpretation.py` (`interpretation-v1` JSONL I/O, coordinate
     validators, `InterpretationSession` sparse patching, hash-based staleness check).
   - Run Stage A on *Inferno* 1, export staging `08-kg` and `14-lock`, and verify against v1 outputs
     and [`ref/inferno-01.toml`](ref/inferno-01.toml) (including the mid-unit split at lines `37–43`
     and speech attribution coverage).
3. **Step 2 — Scale Stage A to all 100 cantos**
   - Generate `interpretations/<canticle>/NN.jsonl` across all three canticles with Turn 2a/2b
     partial-accept retry, then resolve flagged residuals with sparse patches.
4. **Step 3 — Full KG, lock, and digest gate**
   - Export `08-kg` and `14-lock` across all 100 cantos and run `make -C 15-digest check` (must hold
     or beat 99.5% lock conformance).
5. **Step 4 — Cutover & `experiments/` suite**
   - Remove retired `02–07`, `09`, `11–13` directories and `marks.py` (preserved in Git history),
     update `Makefile`, `README.md`, `OVERVIEW.md`, `ARCHITECTURE.md`, and `KG-PROBLEM.md`, and
     extract blind transfer evaluation into `experiments/`.

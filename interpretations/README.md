# interpretations — coordinate-anchored canto interpretation store (Stage A)

Stage A of [`REARCHITECTURE.md`](../REARCHITECTURE.md). Replaces intermediate v1 text passes
`02-markup`..`07-relations`, `09-location`, and `11-presence`..`13-cohort` with a single
coordinate-anchored JSONL store per canto (`interpretations/<canticle>/NN.jsonl`), executed through
`dante_corpus.harness.CorpusRunner` (`../dante-corpus/docs/HARNESS.md`).

**Status**: this first design is closed after its fifth run and no output is adopted; see
[`RESULTS.md`](RESULTS.md) for the measurements and known defects.

## Inputs & Outputs

- **Inputs**:
  - `dante-corpus` accepted annotations, quote spans, and CC0 English glossary (`c.lines()`,
    `c.enclosing_unit_range()`, `c.bracketed()`, `c.entities()`, `c.case_slots()`, `c.skel()`,
    `c.quotes()`, `c.quote_frame()`, `c.glossary()`, `c.hashes()`).
  - `01-scenes/<canticle>/NN.json` (1,796 scene ranges).
  - `03-reading/<canticle>/NN.txt` (seeded with trailing `**Tag Resolutions:**` bullets stripped,
    unless `--fresh-reading` is passed).
- **Output**:
  - `interpretations/<canticle>/NN.jsonl` — Line 1 header (`schema: "interpretation-v1"`,
    `corpus_hashes`, `scenes_hash`), followed by one JSON record per scene `[s, e]` (`reading`,
    `referents`, `coref`, `setting`, `cast`, `speech`, `cohort`, `relations`).
- **Prompts**: [`PROMPT.md`](PROMPT.md) (`load_prompts` SHA-256 `prompt_digest` recorded in JSONL run logs).

## Harness Passes

1. **`interpret_reading` (`ReadingAdapter`)** — runs only with `--fresh-reading` (or `--stage reading`)
   to draft fresh coordinate-aware deliberation prose.
2. **`interpret_coref` (`CorefAdapter`)** — resolves residual `case` and `finite_pro_drop` slots
   (narrator 1sg outside quotes, entity-headed pronouns, and impersonal verbs are pre-resolved by code), selective
   `role_np` bindings (mandatory on non-entity vocatives), `setting` (with deterministic glossary
   `en` glosses where attested), `QuoteFrame`-first `speech`, and `cast` (seeding active enclosing
   multi-scene `QuoteSpan` parties). Each residual slot carries a `syntax:` line with its predicate's
   arguments and governing clause, and what a relative clause says of a pronoun (*color cui tu fai cotanto
   mesti*). First and second person singular slots inside a quote are not
   asked: they follow its `speech` parties (`source: "speech"`) unless the model names someone else.
   Figures left out of `cast` are entered as `mentioned`. Persists each scene immediately with
   `relations: null`.
3. **`interpret_relations` (`RelationsAdapter`)** — extracts `CLOSED_VOCAB ∪ {relates-to}` binary
   relations anchored on `c.skel()` coordinates `[line, token]` over the closed scene referent list,
   places excluded unless the scene calls upon them, as in "Godi, Fiorenza" (deterministically settling `<2`-figure or `0`-`skel` scenes to `[]` with zero
   model calls). Arguments show their widest NP, coordinated members, and relative antecedents.

## Commands

```bash
# Dry-run plan (offline, no model call)
uv run python interpretations/interpret.py inferno -c 1 --dry-run
make -C interpretations plan CANTICLE=inferno CANTO=1

# Live Stage A execution (specify model via -m or MODEL=...)
uv run python interpretations/interpret.py inferno -c 1 -m ollama:gemma4:31b-it-qat --log tmp/interpretations/inferno.log
make -C interpretations run CANTICLE=inferno CANTO=1 MODEL=ollama:gemma4:31b-it-qat

# Offline validation + staging 08-kg & 14-lock export (no model call)
uv run python interpretations/interpret.py inferno -c 1 --check --export-staging tmp/spike-inf01
make -C interpretations export-staging CANTICLE=inferno CANTO=1 STAGING=tmp/spike-inf01
```

## Structural Checks & Parallel Safety

- **Checks**: total coverage on referential `case_slots` and `finite_pro_drop`, pronoun self-echo
  rejection, closed `np_rows` coordinates on `role_np`, mandatory vocative coverage, `category × kind`
  eligibility, total `cast` coverage of active scene figures, `skel` coordinate existence,
  `CLOSED_VOCAB` / `FRAMES` membership, no place as a relation party unless the scene calls upon it, and `subj != obj` self-edge
  rejection.
- **Candidates carried through the canto**: the coref prompt lists the canto's named entities plus every
  figure, group, and place that an earlier scene declared, with the line that introduced it. Simile
  vehicles, deictic labels (`quella valle`), and sets are left out.
- **Beasts off stage**: a `CREATURE` that was `present` in an earlier scene and is now only spoken of becomes
  `mentioned` in code, or leaves `cast` when nothing refers to it. It stays when the speech points at it
  (*vedi la bestia*, *questa bestia*, *ecco*, a call by name) or when it speaks or is spoken to.
- **Soft warnings** (fed back once per scene for one more look, never blocking; an answer that stands by its
  reading is accepted): `cast_presence` for a `present`
  figure that has never spoken and that no narration in the scene refers to, `cast_filled` for a narrated figure
  the model left out of `cast`, `negated` for an
  affirmative relation anchored on a negated predicate, and `unknown_party` for a relation that names a figure
  where the predicate's own argument was read as `(unknown)` (*non lascia altrui passar*).
- **Parallel-safe across cantos**: each canto writes only `interpretations/<canticle>/NN.jsonl` over
  read-only `dante-corpus` and `01-scenes` inputs (pass a distinct `--log` per worker if fanning out).

## Questions (step 2c)

The design that replaces the passes above: code joins the mentions that syntax settles
([`frame.py`](../dante_analyze/frame.py)), and the model answers one question per call about the rest
([`questions.py`](../dante_analyze/questions.py), prompts in [`QUESTIONS.md`](QUESTIONS.md)). It chooses words of the
verse by letter; only the last kind of question, who a group is, asks for a name.

```bash
uv run python interpretations/ask.py inferno -c 1 --lines 82-99 --show 3        # look at prompts, no model
uv run python interpretations/ask.py inferno -c 1 --lines 82-99 --out tmp/try -m MODEL
make -C interpretations x1x2 CANTO=1 MODEL=...   # 3 runs each: base, --reading v1
make -C interpretations x1x2 CANTO=5 MODEL=...   # can run beside the other canto
make -C interpretations x1x2 CANTO=5 CONDS=session RUNS=1 MODEL=...
make -C interpretations x1x2-score               # no model
```

- `OUT/runN/<canticle>/NN.jsonl` holds one record per question (options, answer, deciding line, digest of the
  prompt). A rerun asks only what is missing or whose prompt changed. `run.jsonl` and `requests.jsonl` are logs.
- `--lines` limits the questions to those verses, plus the parties of the quotes that overlap them.
- `--reading` shows the prose reading of the scene. `--session` keeps one conversation per canto.
- `--score` compares with [`ref/answers/`](../ref/answers/README.md): each answer by itself, and the figure
  each position has after joining. *Open* means that no name or key phrase tells which figure it is.

## Assembly and corrections

```bash
uv run python interpretations/assemble.py inferno -c 5 --answers tmp/try            # figures, speech, events, presence
uv run python interpretations/assemble.py inferno -c 5 --answers tmp/try --doubts   # what to check first
```

[`assembly.py`](../dante_analyze/assembly.py) reads figures, events, speech and presence off the corpus and the
stored answers. No model is called, and nothing it makes is a source.

Two tables, drafted once for all 100 cantos and edited by hand, serve the assembly:

- `tables/nouns.tsv`: nouns for a `person` or a `creature`, and those for `either` a figure or a thing (*anima*,
  *luce*, *fiamma*). A noun that is not listed is a thing, and takes no part in events or presence.
- `tables/verbs.tsv`: the relation label of a verb for its object (`obj`), indirect object (`to`), or companion
  (`con`). A verb that has more than one meaning (*prendere*, *fare*) is not listed, and its relation has no label.

The answers need to be about 95% right, not perfect: they are checked against the commentaries in
`../dante-la-el/texts/` and corrected in `corrections/<canticle>/NN.tsv`, which wins over the answers and outlives
a rerun. Answers themselves are never edited.

| Column | Content |
|---|---|
| `kind` | `position` (this place alone) or `figure` (everything joined with it) |
| `coord` | a mention (`13.7`, `7.2:subj`, `59.2:0`) or a party of a quote (`speaker:5:88`) |
| `word` | the word there, so that a change of the corpus is noticed; empty for a party |
| `answer` | a name, `=74.4` (the figure of that position), `(anyone)`, or `(clause)` |
| `source` | what it rests on, such as `Serravalle 13:58` |
| `note` | optional |

`--doubts` lists answers with a sign that something is off: no option fitted, the choice differs in number or
gender, nobody known, or one description for several groups, which may or may not be the same people. A
confident mistake shows no such sign, so a sample of the other positions has to be read too.

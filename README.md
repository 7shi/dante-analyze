# dante-analyze

The formalization / knowledge-graph layer for Dante's *Divine Comedy*. It consumes the
shared corpus from `dante-corpus`, owns the scene segmentation, and keeps the output of the LLM
analysis passes (v1) while a redesign over the corpus replaces them one by one.

## Premise

Alongside analysing the *Divine Comedy* in its own right, this repository is a methodology
experiment: building know-how for **local-LLM referent resolution that transfers to obscure works**
— texts with no Wikipedia, no annotated edition, no external apparatus to lean on.

Dante is a good proving ground for that method precisely because it is a major work whose every
detail is easy to verify. But that canonical knowledge is used **only for evaluation, never as
input**: no external ground truth (known geography, identities, glossed periphrases) is fed into the
passes. Everything the pipeline asserts
is derived from the source text itself, so the same method can run on a work where no answer key
exists. What is externally known about the poem is an evaluation set the text-derived output is
measured against — not a shortcut poured in.

## Layout

- `dante_analyze/` — shared library (LLM gateway, prompt builders, checkpoint I/O, CLI)
- `01-scenes/` — scene segmentation JSON (committed)
- `07-relations/` — event edges per scene (output only)
- `08-kg/` — the assembled per-canticle graph as JSONL (output only)
- `09-location/` — per-scene current setting (committed)
- `10-topography/` — canonical regions per canticle (committed)
- `13-cohort/` — which class of souls dwells in each scene, with a per-region rollup (output, and the rollup)
- `14-lock/` — the per-scene translation context lock: a pure-code join of all layers plus the KG (output only)
- `15-digest/` — the digest edition: a bilingual per-scene retelling constrained to the lock, and its conformance proof (output, and the proof)
- `interpretations/` — hand-edited tables of the redesign
- `ref/` — hand-written reference material, kept as an evaluation anchor (per "Premise": a reference
  is for evaluation, never an input): `inferno-01.toml`, a full hand-built Inferno 1 lock the
  generated `14-lock` is compared against structurally, and `PLAN.md`, the parked design sketch the
  built lock refines

"Output only" means that the pass can no longer be run. `02-markup` to `06-speech` and `12-addressee` worked out who is meant and
who speaks to whom; `dante-corpus` now has this reviewed, word by word, so they are removed, and with them the scripts that read
them. `11-presence`, who is there and who is only mentioned, is replaced by `dante_analyze/presence.py`; its verdicts are still in
the `cast` of `14-lock`. Code and data are in git up to commit `40ba9e9`.

## Usage

### Dependency Projects

This project depends on the following companion repository:

- [dante-corpus](https://github.com/7shi/dante-corpus) - The shared corpus library and CLI. Serves the normalized Italian source text, nested quote-span trees, and reviewed six-layer annotations (`morph`, `case`, `dep`, `np`, `skel`, `entities`, plus derived `proper_nouns`, `bracketed` phrases, and per-view `hashes`) through its `dante_corpus` API. **Required** — this project consumes it via an editable path dependency.

### Preparation

Because `dante-analyze` consumes `dante-corpus` via an editable path dependency (`../dante-corpus`), both repositories must share one parent directory. Ensure you have `uv` installed, then clone both into the same directory:

```bash
git clone https://github.com/7shi/dante-analyze.git
git clone https://github.com/7shi/dante-corpus.git
cd dante-analyze
make -C ../dante-corpus
uv sync
```

The resulting layout:

```
your-workspace/
├── dante-corpus/      # source text, tokens (read via the dante_corpus API)
└── dante-analyze/     # this repo (analysis layer)
```

## Query

See [`dante_analyze/README.md`](dante_analyze/README.md) for the full CLI and API reference.

```bash
uv run dante-analyze scenes  show inferno 1
uv run dante-analyze lock    show inferno 1
uv run dante-analyze digest  show inferno 1
```

## Knowledge graph

`08-kg/` holds a graph of the poem for all 100 cantos (entities, who does what, on whose word) as per-canticle JSONL
(`{nodes,edges,speech_edges}.jsonl`), joined from the event edges of `07-relations/` over a closed 31-predicate vocabulary.
See [KG-en.md](KG-en.md) / [KG-ja.md](KG-ja.md) for how it was made.

```bash
uv run dante-analyze relations show inferno 1
uv run dante-analyze kg        show inferno edges   # part: nodes | edges | speech_edges
```

The redesign over `dante-corpus`, under way in [REARCHITECTURE.md](REARCHITECTURE.md), reads who does what, and on whose word,
off the corpus without a model: `uv run python -m dante_analyze.events inferno 13 --verses`.

## Context lock

The context lock is a per-scene **identity-and-setting record** that fixes what a translation or
digest must not get wrong — where the scene is set, which class of souls dwells there, who is
present versus merely mentioned, who speaks and is addressed, and who/what each referring expression
resolves to. Identity and setting **only**: never the source's meaning or a paraphrase. Each scene
carries its line range as a verifiable `basis` anchor. It was built from the text (no external geography
or canon), one judgment per pass; design and measured results are in each subdir's `README.md`:

1. **Location** (`09-location/`, LLM) — each scene's current physical setting in the source's own place-words.
2. **Topography** (`10-topography/`, LLM + code) — folds those into canonical **regions**, one per scene.
3. **Presence** (`11-presence`, removed) — each figure **present** (bodily on stage) or **mentioned** (named but absent).
4. **Cohort** (`13-cohort/`) — which class of souls dwells in each scene; `rollup.py` folds this onto the regions.
5. **Lock** (`14-lock/`) — the join: per-canto TOML, one `[[scene]]` table per scene, with these layers, speaker and addressee of
   each speech, and the KG's resolved `refer`/`relations`/`simile`.

## Digest edition

The context lock's first **consumer**, and its proof (`15-digest/`). A 1–2 sentence bilingual
(English + Japanese) retelling per scene at story-reading density — more than a plot summary, lighter
than a line-by-line translation — built with the scene's `14-lock` entry as the **closed *who/where*
vocabulary**. The digest may not introduce a name, place, or
soul-class the lock does not list for the scene, so a pure-code conformance check measures whether the
lock kept the retelling from drifting. Generated for all three canticles (100 cantos); LLM prose plus
a code-only proof. → `15-digest/README.md`

```bash
make -C 15-digest check                    # measure 14-lock conformance (no LLM)
uv run dante-analyze digest show inferno 1 # render as paragraphed bilingual prose
```

Across all 100 cantos the digest stays within the lock vocabulary **99.5%** of the time (15757/15838
asserted names and settings), and every residual is non-name material the lock does not vocabularize
(liturgical Latin quotations, capitalized theological abstractions, reverent pronouns) — never a
wrong figure or place. The lock prevents the identity-and-setting drift it is built to prevent. See
`PLAN.md` for the remaining deferred quality work.

## Downstream Projects

- [dante-dravidian](https://github.com/7shi/dante-dravidian) - A translation of Dante's Divine Comedy into Dravidian languages (Telugu, Tamil, Kannada, and Malayalam) using a structured 4-stage translation process powered by Large Language Models (LLMs).

## Related Previous Projects

- [dante-llm](https://github.com/7shi/dante-llm) - A comparative study of Divine Comedy translation using multiple LLMs (Gemini 1.0 Pro, Gemma 3 27B, GPT-OSS 120B), verifying that locally-runnable models can match Gemini 1.0 Pro quality, with side-by-side comparisons of translations, word tables, and etymology analysis.
- [dante-gemini-25](https://github.com/7shi/dante-gemini-25) - A complete translation of Dante's Divine Comedy using Gemini 2.5 Pro, focusing specifically on English and Japanese translations across the three canticles. This project also includes illustrations generated using Nano Banana (Gemini 2.5 Flash Image Preview) in a classical Renaissance art style inspired by Gustave Doré.
- [dante-gemini](https://github.com/7shi/dante-gemini) - A multilingual exploration of Dante's Divine Comedy using Gemini 1.0 Pro, featuring detailed linguistic analysis of the opening lines in Italian, English, Hindi, Chinese, Ancient Greek, Arabic, Bengali and other languages with word-by-word breakdowns, grammatical details, and etymologies. 
- [dante-la-el](https://github.com/7shi/dante-la-el) - Originally started as a project to transcribe historical Latin and Ancient Greek translations of Dante's Divine Comedy, but evolved into an early LLM experimentation project when AI became the primary focus, exploring computational linguistic analysis methods.

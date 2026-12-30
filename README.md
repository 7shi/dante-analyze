# dante-analyze

The formalization / knowledge-graph layer for Dante's *Divine Comedy*. It consumes the
shared corpus from `dante-corpus` and adds what takes a judgement about the work: where the travellers are, who comes
and goes, and the scenes cut by them. The purpose is translation; the design is in [`REARCHITECTURE.md`](REARCHITECTURE.md).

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

- `dante_analyze/` — the journey, the scenes, the view by scene, the gateway for calls to a model, and the command
- `interpretations/` — what is written by hand: exceptions to the rules of the journey, and the regions of the other world
- `tests/` — the scenes of all 100 cantos, and the rules
- `experiments/` — a trial of a formal language in Lean

The fifteen passes of v1, made with a local model, are removed; each was compared with what replaces it. How they were made is told in
[`OVERVIEW.md`](OVERVIEW.md), and [`REARCHITECTURE.md`](REARCHITECTURE.md#what-became-of-v1) says where their content is now and up to which
commit they are in git.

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
uv run dante-analyze view inferno 8               # each scene: where, who, and who does what
uv run dante-analyze view inferno 8 --line 41     # the scene of a verse
uv run dante-analyze journey inferno 8            # places, who comes and goes, and why a scene begins
```

Nothing is stored, and no model is asked: both are computed from the annotations of `dante-corpus` and the exceptions in `interpretations/`.

## Knowledge graph

Who does what to whom, and on whose word, is a view of `dante-corpus`, made without a model, for one figure, a canto or the whole poem
([description](../dante-corpus/docs/GRAPH.md)):

```bash
uv run dante-corpus text graph inferno 5 --figure Francesca
uv run dante-corpus text events inferno 13                      # the events it rests on
```

It replaces the graph of v1, `08-kg`; its [history](../dante-corpus/docs/history/events/README.md) tells how that was made and how the two compare.

## Downstream Projects

- [dante-dravidian](https://github.com/7shi/dante-dravidian) - A translation of Dante's Divine Comedy into Dravidian languages (Telugu, Tamil, Kannada, and Malayalam) using a structured 4-stage translation process powered by Large Language Models (LLMs).

## Related Previous Projects

- [dante-llm](https://github.com/7shi/dante-llm) - A comparative study of Divine Comedy translation using multiple LLMs (Gemini 1.0 Pro, Gemma 3 27B, GPT-OSS 120B), verifying that locally-runnable models can match Gemini 1.0 Pro quality, with side-by-side comparisons of translations, word tables, and etymology analysis.
- [dante-gemini-25](https://github.com/7shi/dante-gemini-25) - A complete translation of Dante's Divine Comedy using Gemini 2.5 Pro, focusing specifically on English and Japanese translations across the three canticles. This project also includes illustrations generated using Nano Banana (Gemini 2.5 Flash Image Preview) in a classical Renaissance art style inspired by Gustave Doré.
- [dante-gemini](https://github.com/7shi/dante-gemini) - A multilingual exploration of Dante's Divine Comedy using Gemini 1.0 Pro, featuring detailed linguistic analysis of the opening lines in Italian, English, Hindi, Chinese, Ancient Greek, Arabic, Bengali and other languages with word-by-word breakdowns, grammatical details, and etymologies. 
- [dante-la-el](https://github.com/7shi/dante-la-el) - Originally started as a project to transcribe historical Latin and Ancient Greek translations of Dante's Divine Comedy, but evolved into an early LLM experimentation project when AI became the primary focus, exploring computational linguistic analysis methods.

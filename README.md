# dante-analyze

Experiments to find out what a translation or an interpretation of Dante's *Divine Comedy* needs to know beyond the Italian text.

[dante-corpus](https://github.com/7shi/dante-corpus) has the text with reviewed annotations, and says who does what to whom, on whose word, where and in
which scene. Here the same verses are expressed in three languages that each force other decisions: Lojban, Lean and Toki Pona. Where the corpus cannot
decide, something is missing, and what more than one language misses is a candidate for the corpus.

The plan is in [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Layout

| Path | Holds |
|---|---|
| [`lean/`](lean/README.md) | a first trial, written by hand |
| `lojban/`, `toki-pona/` | not begun |
| `dante_analyze/` | code that more than one experiment needs; empty so far |
| `tests/` | tests of that code |

## Preparation

`dante-corpus` is used through an editable path dependency, so both repositories have to be in the same directory. With
[uv](https://docs.astral.sh/uv/), Make and wget installed:

```bash
git clone https://github.com/7shi/dante-analyze.git
git clone https://github.com/7shi/dante-corpus.git
make -C dante-corpus
cd dante-analyze
uv sync
uv run --with pytest pytest -q
```

## Related projects

- [dante-dravidian](https://github.com/7shi/dante-dravidian) - A translation into Telugu, Tamil, Kannada and Malayalam with large language models.
- [dante-llm](https://github.com/7shi/dante-llm) - A comparative study of Divine Comedy translation using multiple LLMs (Gemini 1.0 Pro, Gemma 3 27B, GPT-OSS 120B), verifying that locally-runnable models can match Gemini 1.0 Pro quality, with side-by-side comparisons of translations, word tables, and etymology analysis.
- [dante-gemini-25](https://github.com/7shi/dante-gemini-25) - A complete translation of Dante's Divine Comedy using Gemini 2.5 Pro, focusing specifically on English and Japanese translations across the three canticles. This project also includes illustrations generated using Nano Banana (Gemini 2.5 Flash Image Preview) in a classical Renaissance art style inspired by Gustave Doré.
- [dante-gemini](https://github.com/7shi/dante-gemini) - A multilingual exploration of Dante's Divine Comedy using Gemini 1.0 Pro, featuring detailed linguistic analysis of the opening lines in Italian, English, Hindi, Chinese, Ancient Greek, Arabic, Bengali and other languages with word-by-word breakdowns, grammatical details, and etymologies. 
- [dante-la-el](https://github.com/7shi/dante-la-el) - Originally started as a project to transcribe historical Latin and Ancient Greek translations of Dante's Divine Comedy, but evolved into an early LLM experimentation project when AI became the primary focus, exploring computational linguistic analysis methods.

# dante_analyze

Internal shared library: the project-root path anchors, the `call_llm` LLM gateway, label utilities and the
loaders of the committed outputs. Events, the graph of figures and presence are views of `dante-corpus`
([description](../../dante-corpus/docs/EVENTS.md)); see also [`REARCHITECTURE.md`](../REARCHITECTURE.md). Per-pass
design lives in each numbered subdirectory's `README.md`; the conventions every pass shares are in `ARCHITECTURE.md`.

Functionality intended for use **from outside the project** is published in two parallel forms over
the same committed outputs: the read-only **CLI** (`show`) and the **Public API** (the `load_*`
loaders + path constants). The rest of the package — the `call_llm` gateway, the
label utilities, the `## Scene` block reader — is internal and is **not** part of the public surface (see the subdir `README.md`s and
`ARCHITECTURE.md`).

## CLI

```
dante-analyze view <canticle> <canto> [--line N] [--all] [--format json]
dante-analyze journey <canticle> <canto> [--raw]
```

Computed each time from `dante-corpus` and the exceptions in `interpretations/`: what each scene holds, and the places, figures and
scenes. From Python: `dante_analyze.view.views(canticle, canto)` and `dante_analyze.journey.Journey(canticle, canto)`. What follows is v1.

```
dante-analyze <layer> show <canticle> <canto>
```

Prints the committed output for the unit to stdout, exiting 1 with a message to stderr if it is
absent. `scenes` is rendered to a readable digest (canto title + per-scene headings/summaries); the
rest print the committed file verbatim.

| `<layer>`   | arguments            | prints |
|-------------|----------------------|--------|
| `scenes`    | `<canticle> <canto>` | rendered scene digest for the canto (from `01-scenes/<canticle>/NN.json`) |
| `lock`      | `<canticle> <canto>` | context lock (`14-lock/<canticle>/NN.toml`) |
| `digest`    | `<canticle> <canto>` | bilingual digest as prose, `--lang en\|ja\|both` (`15-digest/<canticle>/NN.txt`) |

`<canticle>` is `inferno` / `purgatorio` / `paradiso`; `<canto>` is an integer.

**Examples**

```bash
dante-analyze scenes    show inferno 1
dante-analyze lock      show paradiso 33
```

## Public API

The same committed outputs, as structured data. All names below are importable from the top-level
package (`from dante_analyze import load_lock, LOCK_DIR`). Each `load_*` exits the process
with a message to stderr if its file is absent.

### Output loaders

```python
load_scenes(canticle, canto)    -> (canto_title: str, [(start, end, scene_name), …])
load_lock(canticle, canto)      -> {canticle, canto, scenes: […]}
load_digest(canticle, canto)    -> {(start, end): {en, ja}}
```

`canticle` is `inferno` / `purgatorio` / `paradiso`; `canto` is an integer.

### Inputs

```python
read_lines(canticle, canto)     -> [verse, …]       # from dante-corpus
available_cantos(canticle)      -> [canto, …]       # those with scenes
```

### Path constants

```python
SCENE_DIR  LOCK_DIR  DIGEST_DIR
```

Project-root directories, for locating the committed files directly.

# dante_analyze

Internal shared library: the project-root path anchors, the `call_llm` LLM gateway, label utilities, the
`## Scene` checkpoint I/O, the loaders of the committed outputs, and the redesign over `dante-corpus`
(`events`, `presence`, `tables`, `corpus_adapter`; see [`REARCHITECTURE.md`](../REARCHITECTURE.md)). Per-pass
design lives in each numbered subdirectory's `README.md`; the conventions every pass shares are in `ARCHITECTURE.md`.

Functionality intended for use **from outside the project** is published in two parallel forms over
the same committed outputs: the read-only **CLI** (`show`) and the **Public API** (the `load_*`
loaders + path constants). The rest of the package — the `call_llm` gateway, the
label utilities, the checkpoint *writers* — is internal pipeline plumbing
the passes use and is **not** part of the public surface (see the subdir `README.md`s and
`ARCHITECTURE.md`).

## CLI

```
dante-analyze <layer> show <canticle> [<canto> | <part>]
```

Prints the committed output for the unit to stdout, exiting 1 with a message to stderr if it is
absent. `scenes` is rendered to a readable digest (canto title + per-scene headings/summaries); the
rest print the committed file verbatim.

| `<layer>`   | arguments            | prints |
|-------------|----------------------|--------|
| `scenes`    | `<canticle> <canto>` | rendered scene digest for the canto (from `01-scenes/<canticle>/NN.json`) |
| `relations` | `<canticle> <canto>` | subject–predicate–object edges (`07-relations/<canticle>/NN.txt`) |
| `kg`        | `<canticle> [<part>]`| graph JSONL; `<part>` = `nodes` / `edges` / `speech_edges` (default `edges`) (`08-kg/<canticle>/<part>.jsonl`) |
| `topography`| `<canticle>`         | canonical regions (`10-topography/<canticle>.txt`) |
| `cohort`    | `<canticle>`         | soul-classes per region (`13-cohort/<canticle>.txt`) |
| `lock`      | `<canticle> <canto>` | context lock (`14-lock/<canticle>/NN.toml`) |
| `digest`    | `<canticle> <canto>` | bilingual digest as prose, `--lang en\|ja\|both` (`15-digest/<canticle>/NN.txt`) |

`<canticle>` is `inferno` / `purgatorio` / `paradiso`; `<canto>` is an integer. `kg`, `topography` and `cohort`
cover a canticle, so they take no canto.

**Examples**

```bash
dante-analyze scenes    show inferno 1
dante-analyze lock      show paradiso 33
dante-analyze relations show inferno 1
dante-analyze kg        show inferno edges
```

## Public API

The same committed outputs, as structured data. All names below are importable from the top-level
package (`from dante_analyze import load_relations, RELATIONS_DIR`). Each `load_*` exits the process
with a message to stderr if its file is absent.

### Output loaders

```python
load_scenes(canticle, canto)    -> (canto_title: str, [(start, end, scene_name), …])
load_relations(canticle, canto) -> [{subj, predicate, obj, frame, start, end}, …]        # file order
load_kg(canticle)               -> {nodes: […], edges: […], speech_edges: […]}            # 08-kg graph
load_locations(canticle, canto) -> {(start, end): [{it, en, basis_start, basis_end}, …]}
load_topography(canticle)       -> {region: {en, surfaces, runs}}
load_presence(canticle, canto)  -> {(start, end): [{who, status, basis_start, basis_end}, …]}
load_cohort(canticle, canto)    -> {(start, end): [{cohort, source, basis_start, basis_end}, …]}
load_lock(canticle, canto)      -> {canticle, canto, scenes: […]}
load_digest(canticle, canto)    -> {(start, end): {en, ja}}
```

`canticle` is `inferno` / `purgatorio` / `paradiso`; `canto` is an integer. The `subj`/`obj` of a `load_relations` edge are
numbers of person references in the removed `02-markup`; their names are in the edges of `load_kg`:

- `nodes`:  `{id, type, members}` (members `None` unless a set node).
- `edges`:  `{canto, scene, subj, predicate, obj, frame, lines, asserter}`; `subj`/`obj` are
  `{tag, name, node}` (`node` `None` if the label didn't resolve).
- `speech_edges`: `{canto, quote_id, lines, speaker, signal, flags}` — the speaker of each quote.

### Inputs

```python
read_lines(canticle, canto)     -> [verse, …]       # from dante-corpus
available_cantos(canticle)      -> [canto, …]       # those with scenes
```

### Path constants

```python
SCENE_DIR  RELATIONS_DIR  KG_DIR  LOCATION_DIR  TOPOGRAPHY_DIR  PRESENCE_DIR  COHORT_DIR  LOCK_DIR  DIGEST_DIR
INTERPRETATIONS_DIR
```

Project-root directories, for locating the committed files directly.

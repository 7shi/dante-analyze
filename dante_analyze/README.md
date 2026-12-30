# dante_analyze

The library and the command of this repository. Who is meant, events, the graph of figures and presence are in `dante-corpus`
([events](../../dante-corpus/docs/EVENTS.md)); the design is in [`REARCHITECTURE.md`](../REARCHITECTURE.md).

| Module | Holds |
|---|---|
| `journey.py` | places, who comes and goes, and the scenes, by rules with the exceptions of [`interpretations/journey/`](../interpretations/README.md) |
| `view.py` | what each scene holds, with the regions of `interpretations/regions/` |
| `llm.py` | `call_llm`, which guards a local model that runs away. Nothing calls it now |

## Commands

```
dante-analyze view <canticle> <canto> [--line N] [--all] [--format json]
dante-analyze journey <canticle> <canto> [--raw]
dante-analyze journey --check
```

`<canticle>` is `inferno`, `purgatorio` or `paradiso`. Nothing is stored: each is computed from `dante-corpus` and the exceptions
when it is asked for. `--check` lists exceptions whose verse reads otherwise and those that change nothing.

## From Python

```python
from dante_analyze import Journey, views

Journey("inferno", 8).scenes            # Scene(first, last, place, cast, others, reasons, turns)
views("inferno", 8)                     # one dict for each scene, as `--format json` prints it
```

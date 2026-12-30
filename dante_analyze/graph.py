"""The graph of figures: who does something that concerns whom, with the verb, its contexts and the verse.

Read off the events on each call. No model is asked and nothing is stored. An edge is a pair of `Event.pairs()` or
`Saying.pairs()` whose two ends are somebody; `--things` adds places and things. It keeps the verb, and has a label only
where the verb table has one.

  uv run python -m dante_analyze.graph inferno 5                        # the edges of a canto
  uv run python -m dante_analyze.graph inferno 5 --figure Francesca     # those of one figure
  uv run python -m dante_analyze.graph --figure Ulisse                  # over the whole poem

A figure with a name is one node in the whole poem. One without is a node of its canto. The travellers together are the
nodes of both.
"""
from __future__ import annotations

import argparse
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import dante_corpus as dc
from dante_corpus.coref.tables import guide

from .corpus_adapter import CantoAdapter
from .events import SPEECH, Context, Event, Events

TRAVELLERS = "travellers"


@dataclass(frozen=True)
class Node:
    key: str                                    # the name, or canticle, canto and position
    label: str


@dataclass(frozen=True)
class Edge:
    canticle: str
    canto: int
    at: tuple[int, int]                         # the predicate, or where the quote starts
    doer: Node
    verb: str                                   # lemma; empty for a quote
    role: str
    label: str | None
    other: Node
    contexts: tuple[Context, ...]

    @property
    def speaker(self) -> dc.Referent | None:
        """On whose word: the speaker of the innermost quote it stands in, None for the poet."""
        return next((c.who for c in reversed(self.contexts) if c.kind == SPEECH), None)

    def __str__(self) -> str:
        return _line([self])


def graph(events: Events, things: bool = False) -> list[Edge]:
    """The edges of one canto, in reading order."""
    canto = events.canto
    index = CantoAdapter(canto.canticle, canto.number)
    company = guide(canto.canticle, canto.number)

    def nodes(f: dc.Figure) -> list[Node]:
        if f.id == TRAVELLERS:
            return [Node(name, name) for name in ("Dante", company) if name]
        return [Node(f.name, f.name) if f.name else Node(f"{canto.canticle} {canto.number}:{f.id}", f.label)]

    out: dict[Edge, None] = {}
    for e in sorted((*events.sayings, *events), key=lambda e: e.at):
        for p in e.pairs():
            if not things and not (index.acts(p.doer) and index.acts(p.other)):
                continue
            verb = e.lemma.split("+")[0] if isinstance(e, Event) else ""
            for a in nodes(p.doer):
                for b in nodes(p.other):
                    if a != b:
                        out[Edge(canto.canticle, canto.number, e.at, a, verb, p.role, p.label, b, e.contexts)] = None
    return list(out)


def _of(job: tuple[str, int, bool]) -> list[Edge]:
    return graph(Events(dc.canto(*job[:2])), job[2])


def poem(things: bool = False, workers: int = 4) -> list[Edge]:
    """The edges of all cantos."""
    jobs = [(c, n, things) for c in dc.canticles() for n in range(1, 35 if c == "inferno" else 34)]
    with ProcessPoolExecutor(workers) as pool:
        return [e for part in pool.map(_of, jobs) for e in part]


def _line(edges: list[Edge]) -> str:
    """Edges of one predicate and role in one line."""
    e = edges[0]
    doers, others = (" + ".join(dict.fromkeys(n.label for n in ns)) for ns in
                     ([x.doer for x in edges], [x.other for x in edges]))
    role = "" if e.role in ("obj", "addressee") else f" ({re.sub('^obl:', '', e.role)})"
    where = " > ".join(map(str, e.contexts)) or "told"
    return f"{e.at[0]}.{e.at[1]} {doers} — {e.verb or '«»'}{role}{f' [{e.label}]' if e.label else ''} → {others} | {where}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("canticle", nargs="?", choices=dc.canticles())
    ap.add_argument("canto", nargs="?", type=int)
    ap.add_argument("--figure", help="only edges of a figure whose name holds this")
    ap.add_argument("--things", action="store_true", help="also edges with places and things")
    args = ap.parse_args()
    if args.canticle and args.canto is None:
        ap.error("a canticle needs a canto")
    edges = _of((args.canticle, args.canto, args.things)) if args.canticle else poem(args.things)
    lines: dict[tuple, list[Edge]] = defaultdict(list)
    for e in edges:
        if not args.figure or args.figure in e.doer.label or args.figure in e.other.label:
            lines[e.canticle, e.canto, e.at, e.role].append(e)
    for (canticle, canto, _, _), group in lines.items():
        print(("" if args.canticle else f"{canticle} {canto}:") + _line(group))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Who is on stage, by verse, as far as grammar tells. No model is asked and nothing is stored.

A figure is **shown** where the narration has it outside a simile, where it speaks or is spoken to, and where a speaker
points at it (*Vedi Parìs*). It is only **mentioned** where a quote refers to it otherwise; the parties of a quote
within a quote are told of, too. Where a figure leaves is seldom said, so only the verses that show it are given.

What this cannot tell is a story in the narration: *le brutte Arpie* that chased the Trojans (*Inf.* 13:10) count as shown.

  uv run python -m dante_analyze.presence inferno 5
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass

import dante_corpus as dc
from dante_corpus.coref.tables import guide, noun_kinds

from .corpus_adapter import CantoAdapter
from .events import Events

NARRATOR, TRAVELLERS = "narrator", "travellers"
_GOD = "Dio"                                        # narration that names God does not show God
_ACTING = frozenset({"PERSON", "DEITY", "GROUP", "CREATURE"})


@dataclass(frozen=True)
class Presence:
    figure: dc.Figure
    shown: tuple[int, ...]
    mentioned: tuple[int, ...]


def presence(events: Events) -> list[Presence]:
    canto = events.canto
    index = CantoAdapter(canto.canticle, canto.number)
    category = {m.canonical: m.category for m in index.entities}
    figures = {f.id: f for f in canto.figures()}
    depth: dict[str, int] = {}

    def walk(spans, d: int) -> None:
        for s in spans:
            depth[s.quote_id] = d
            walk(s.children, d + 1)

    walk(canto.quotes(), 0)

    def acts(f: dc.Figure) -> bool:
        if f.id in (NARRATOR, TRAVELLERS) or f.speaks or f.addressed:
            return True
        if f.name:
            return category.get(f.name, "PERSON") in _ACTING
        return any(noun_kinds().get(index.morph_idx[m.pos].lemma.split("+")[0]) in ("person", "creature")
                   for m in f.mentions)

    shown: dict[str, set[int]] = defaultdict(set)
    told: dict[str, set[int]] = defaultdict(set)
    for f in figures.values():
        if not acts(f):
            continue
        for m in f.mentions:
            if events.in_simile(m.pos):
                continue
            here = canto.enclosing_quote(m.pos) is None and f.name != _GOD or index.is_pointed_at(m.pos)
            (shown if here else told)[f.id].add(m.line)
        for q in (*f.speaks, *f.addressed):
            s = events.quote(q)
            (told if depth[q] else shown)[f.id].update(range(s.start_line, s.end_line + 1))
    company = next((f.id for f in figures.values() if f.name == guide(canto.canticle, canto.number)), None)
    for place in (shown, told):                     # both of them are there where the travellers are
        for one in (NARRATOR, company):
            if one in figures:
                place[one] |= place.get(TRAVELLERS, set())
    return [Presence(f, tuple(sorted(shown[i])), tuple(sorted(told[i] - shown[i])))
            for i, f in figures.items() if shown.get(i) or told.get(i)]


def spans(lines: tuple[int, ...]) -> str:
    out: list[list[int]] = []
    for n in lines:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return " ".join(f"{a}-{b}" if a != b else str(a) for a, b in out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("canticle", choices=dc.canticles())
    ap.add_argument("canto", type=int)
    args = ap.parse_args()
    for p in presence(Events(dc.canto(args.canticle, args.canto))):
        print(f"{p.figure.label}\tshown {spans(p.shown) or '-'}\tmentioned {spans(p.mentioned) or '-'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

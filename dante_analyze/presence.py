"""Who is on stage, by verse, as far as grammar tells. No model is asked and nothing is stored.

A figure is **shown** where the narration has it outside a simile, where it speaks or is spoken to, and where a speaker
points at it: *Vedi Parìs*, *quell' altro ... è Opizzo da Esti*, *Rabano è qui*. What a speaker says of someone who is
there shows that figure too: the travellers at any time, others close to a verse that shows them otherwise. A figure is only
**mentioned** where a quote refers to it otherwise; the parties of a quote within a quote are told of, too, and calling upon
someone who is not there (*O Padre nostro*) does not bring them. Where a figure leaves is seldom said, so only the verses
that show it are given.

What this cannot tell is a story in the narration: the Trojans whom the Harpies once chased (*Inf.* 13:11) count as shown.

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
_NEAR = 6                                           # verses, two tercets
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

    company = next((f.id for f in figures.values() if f.name == guide(canto.canticle, canto.number)), None)
    in_view = index.in_view
    shown: dict[str, set[int]] = defaultdict(set)
    told: dict[str, set[int]] = defaultdict(set)
    for f in figures.values():
        if not acts(f):
            continue
        # The poet calls upon the reader, the Muses, a city: *O Muse*, *Aguzza qui, lettor*.
        called = not f.speaks and any(index.dep_idx[m.pos].deprel.startswith("vocative")
                                      for m in f.mentions if canto.enclosing_quote(m.pos) is None)
        for m in f.mentions:
            if events.in_simile(m.pos):
                continue
            if canto.enclosing_quote(m.pos) is None:
                here = not called
            else:
                here = m.pos in in_view or index.is_pointed_at(m.pos)
            (shown if here and f.name != _GOD else told)[f.id].add(m.line)
        # Someone who is nowhere else in the canto may be absent: *O buon Fabrizio*. Devils are ordered about.
        there = bool(f.speaks or shown.get(f.id)) or f.id in (NARRATOR, TRAVELLERS) or category.get(f.name) == "CREATURE"
        for q in (*f.speaks, *f.addressed):
            s = events.quote(q)
            here = not depth[q] and (q in f.speaks or there and f.name != _GOD)
            (shown if here else told)[f.id].update(range(s.start_line, s.end_line + 1))
    for place in (shown, told):                     # both of them are there where the travellers are
        for one in (NARRATOR, company):
            if one in figures:
                place[one] |= place.get(TRAVELLERS, set())
    for i, lines in shown.items():                  # what is said of someone who is there
        if not lines:
            continue
        if i == NARRATOR:
            lines |= told[i]
        elif i in (TRAVELLERS, company):
            lines |= {n for n in told[i] if min(lines) <= n <= max(lines)}
        else:
            lines |= {n for n in told[i] if any(abs(n - k) <= _NEAR for k in lines)}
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

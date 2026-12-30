"""What each scene holds: where, who, and in the order of the verse who does what and who speaks to whom.

Joined by code from the journey and `dante-corpus` each time it is asked for. No model, nothing stored.

  uv run python -m dante_analyze.view inferno 8               # all scenes of a canto
  uv run python -m dante_analyze.view inferno 8 --line 40     # the scene of a verse
  uv run python -m dante_analyze.view inferno 8 --all         # also events without a figure, such as the scenery
  uv run python -m dante_analyze.view inferno 8 --format json
"""
from __future__ import annotations

import argparse
import csv
import json
from functools import cache

import dante_corpus as dc
from dante_corpus.events import Event

from ._paths import ROOT_DIR
from .journey import Journey, Scene

REGIONS = ROOT_DIR / "interpretations" / "regions"


@cache
def regions(canticle: str) -> tuple[tuple[tuple[int, int], str, str], ...]:
    """From which verse on the travellers are in a circle or the like, and which souls are punished there."""
    path = REGIONS / f"{canticle}.tsv"
    if not path.exists():
        return ()
    with open(path, encoding="utf-8", newline="") as f:
        return tuple(((int(r["canto"]), int(r["line"])), r["region"], r["cohort"]) for r in csv.DictReader(f, delimiter="\t"))


def region_at(canticle: str, canto: int, line: int) -> tuple[str, str]:
    """The region and its souls, both empty where the table does not say."""
    return next(((r, c) for at, r, c in reversed(regions(canticle)) if at <= (canto, line)), ("", ""))


def _name(who: dc.Referent | None) -> str:
    return str(who) if who and who.figures else "-"


def _is_figure(f: dc.Figure, journey: Journey) -> bool:
    """Somebody, not a thing: one of the company, one with a name, or one who acts on stage."""
    return f.id in journey.company or journey.events.stage.acts(f)


def _event(e: Event, journey: Journey) -> dict[str, object]:
    """Within a quote the contexts leave out that its speaker says it."""
    args = [{"role": a.role, "who": _name(a.who)} for a in e.args if a.who and a.who.figures]
    args += [{"role": role, "who": journey.canto.line(line).tokens[token - 1]} for role, (line, token) in journey.arguments_at(e)
             if role in ("attr", "xcomp") and not any(a.role == role and a.who and a.who.figures for a in e.args)]   # *Dante: essere carco*
    row = {"line": e.at[0], "kind": "event", "verb": e.lemma, "form": e.form.summary(), "args": args}
    contexts = e.contexts[1:] if e.contexts and e.contexts[0].kind == "speech" else e.contexts
    if contexts:
        row["contexts"] = [str(c) for c in contexts]
    return row


def _spans(lines: set[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for n in sorted(lines):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def scene_view(journey: Journey, scene: Scene, everything: bool = False) -> dict[str, object]:
    """`happens`: what the poet tells, in the order of the verse, with every quote as an act of speech. What is said in a
    quote about figures stands under it, as claims of the speaker. `aside`: who is seen in a dream, a vision or a carving, or only in what
    the poet says to the reader."""
    canto, inside = journey.canto, range(scene.first, scene.last + 1)
    happens, similes = [], set()
    claims: dict[str, list[dict[str, object]]] = {}
    bringing_in = {s.verb for s in journey.events.sayings if s.verb}        # *disse*: the quote has its own row
    for e in journey.events:
        if e.at[0] not in inside:
            continue
        kinds = [c.kind for c in e.contexts]
        if "compared" in kinds and "speech" not in kinds:
            similes.add(e.at[0])
            continue
        if not everything and not any(_is_figure(f, journey) for f in e.figures):
            continue
        if e.at in bringing_in:
            continue
        quote = canto.enclosing_quote(e.at)
        if quote is None:
            happens.append((e.at, _event(e, journey)))
        elif everything or e.pairs():
            claims.setdefault(quote.quote_id, []).append(_event(e, journey))
    for s in journey.events.sayings:
        if s.at[0] in inside:
            q = next(q for q in _quotes(canto.quotes()) if q.quote_id == s.quote_id)
            row = {"line": s.at[0], "kind": "speech", "last": q.end_line, "quote": s.quote_id, "speaker": _name(s.speaker),
                   "addressee": _name(s.addressee)}
            if s.contexts:
                row["contexts"] = [str(c) for c in s.contexts]
            if s.quote_id in claims:
                row["claims"] = claims[s.quote_id]
            happens.append((s.at, row))
    seen = {*scene.cast, *scene.others}
    named = [p.figure.label for p in canto.presence() if any(n in inside for n in p.mentioned) and p.figure.label not in seen
             and p.figure.id not in journey.company]
    aside = [p.figure.label for p in canto.presence() if any(n in inside and journey.off_stage(n) for n in p.shown)
             and p.figure.label not in seen and p.figure.id not in journey.company]
    region, cohort = region_at(canto.canticle, canto.number, scene.first)
    with_guide = journey.guide and (journey.guide in scene.cast or all(s.name != journey.guide for s in journey.stays))    # until he is gone
    return {"lines": [scene.first, scene.last], "region": region, "cohort": cohort, "place": scene.place, "why": list(scene.reasons),
            "company": ["Dante", journey.guide] if with_guide else ["Dante"],
            "cast": [n for n in scene.cast if n != journey.guide], "others": list(scene.others), "aside": aside,
            "mentioned": [n for n in named if n not in aside],
            "happens": [row for _, row in sorted(happens, key=lambda x: x[0])], "similes": _spans(similes)}


def _quotes(quotes):
    for q in quotes:
        yield q
        yield from _quotes(q.children)


def views(canticle: str, number: int, everything: bool = False) -> list[dict[str, object]]:
    journey = Journey(canticle, number)
    return [scene_view(journey, s, everything) for s in journey.scenes]


def _line(row: dict[str, object]) -> str:
    args = {a["role"]: a["who"] for a in row["args"]}
    subject = args.pop("subj", "")
    rest = ", ".join(f"{who}" if role == "obj" else f"{role} {who}" for role, who in args.items())
    where = f"  ({' > '.join(row['contexts'])})" if row.get("contexts") else ""
    return f"{subject + ': ' if subject else ''}{row['verb']}{' → ' + rest if rest else ''}{where}"


def text(view: dict[str, object]) -> str:
    first, last = view["lines"]
    region = " · ".join(filter(None, (view["region"], view["cohort"])))
    out = [f"{first}-{last}  {view['place'] or '?'}{f'  [{region}]' if region else ''}", f"  cast       {', '.join([*view['company'], *view['cast']])}"]
    out += [f"  {key:10} {', '.join(view[key])}" for key in ("others", "aside", "mentioned") if view[key]]
    if view["similes"]:
        out.append(f"  similes    {', '.join(str(a) if a == b else f'{a}-{b}' for a, b in view['similes'])}")
    for row in view["happens"]:
        if row["kind"] == "event":
            out.append(f"  {row['line']:4} {_line(row)}")
        else:
            where = f"  ({' > '.join(row['contexts'])})" if row.get("contexts") else ""
            out.append(f"  {row['line']:4} «» {row['speaker']} to {row['addressee']}, {row['line']}-{row['last']}{where}")
            out += [f"           {c['line']:4} {_line(c)}" for c in row.get("claims", ())]
    return "\n".join(out)


def main(argv: list[str] | None = None, prog: str | None = None) -> int:
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("canticle", choices=dc.canticles())
    ap.add_argument("canto", type=int)
    ap.add_argument("--line", type=int, help="only the scene of this verse")
    ap.add_argument("--all", action="store_true", help="also events without a figure")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    args = ap.parse_args(argv)
    found = [v for v in views(args.canticle, args.canto, args.all) if args.line is None or v["lines"][0] <= args.line <= v["lines"][1]]
    print(json.dumps(found, ensure_ascii=False, indent=1) if args.format == "json" else "\n\n".join(map(text, found)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

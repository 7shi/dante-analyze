#!/usr/bin/env python
"""Put together figures, events, speech and presence from stored answers. No model is called.

  uv run python interpretations/assemble.py inferno -c 5 --answers tmp/whole/base2/05/run1
  uv run python interpretations/assemble.py inferno -c 5 --answers tmp/whole/base2/05/run1 --doubts
"""
from __future__ import annotations

import argparse
from pathlib import Path

from dante_corpus import api as dc_api
from dante_corpus.coref.questions import answers_path

from dante_analyze import CantoAdapter, load_scenes
from dante_analyze.assembly import Assembly, assemble


def spans(lines: tuple[int, ...]) -> str:
    """`3-5, 9`"""
    out: list[list[int]] = []
    for n in lines:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(f"{a}-{b}" if a != b else str(a) for a, b in out)


def print_all(a: Assembly) -> None:
    print("Figures")
    for f in filter(a.is_actor, a.figures):
        parts = f"  [holds {', '.join(p.id for p in f.parts)}]" if f.parts else ""
        print(f"  {f.id}  ({f.kind or 'unclassified'}, {len(f.mentions)} positions){parts}")
    print("Speech")
    for s in a.speeches:
        who = (f"{x.id if x else '?'} ({s.source[r] or 'open'})"
               for r, x in (("speaker", s.speaker), ("addressee", s.addressee)))
        print(f"  {s.lines[0]}-{s.lines[1]}  {' -> '.join(who)}")
    print("Events")
    for e in a.events:
        args = "; ".join(f"{r} {' + '.join(f.id for f in found)}" for r, found in e.args)
        flags = "".join(f" [{x}]" for x in ("not" if e.negated else "", e.voice if e.voice == "passive" else "",
                                            e.mood if e.mood == "imperative" else "",
                                            f"in {e.quote_id}" if e.quote_id else "") if x)
        labels = ", ".join(f"{x.subj.id} {x.label} {x.obj.id}" for x in e.relations() if x.label)
        print(f"  {e.at[0]}  {e.lemma}: {args}{flags}" + (f"  => {labels}" if labels else ""))
    print("Presence")
    for p in a.presence:
        print(f"  {p.figure.id}: shown {spans(p.shown) or '-'}; mentioned {spans(p.mentioned) or '-'}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("canticle", choices=dc_api.VALID_CANTICLES)
    ap.add_argument("-c", "--cantos", required=True, help=dc_api.CANTO_SPEC_HELP)
    ap.add_argument("--answers", type=Path, required=True, help="folder that holds <canticle>/NN.jsonl")
    ap.add_argument("--doubts", action="store_true", help="only the positions to check first")
    args = ap.parse_args()
    if err := dc_api.check_canto_spec([args.canticle], args.cantos):
        ap.error(err)
    for number in dc_api.select_cantos(args.canticle, args.cantos):
        path = answers_path(args.answers, args.canticle, number)
        if not path.exists():
            ap.error(f"no answers: {path}")
        a = assemble(CantoAdapter(args.canticle, number, load_scenes(args.canticle, number)[1]), path)
        print(f"=== {args.canticle} {number}: {len(a.asked)} answers, {len(a.missing)} missing, "
              f"{len(a.stale)} to questions that read differently now, {len(a._corrected)} positions corrected")
        if args.doubts:
            for d in a.doubts():
                verse = a.canto.line(d.line).text if d.line else ""
                print(f"  {d.coord:16} {d.reason}: {d.answer}\n{'':19}{d.line} {verse}")
        else:
            print_all(a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

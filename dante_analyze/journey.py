"""Where the travellers are, who comes and goes, and the scenes cut by it.

Rules over the events of `dante-corpus`, with exceptions laid over them from `interpretations/journey/<canticle>.tsv`. No
model is asked, and nothing but the exceptions is stored.

  uv run python -m dante_analyze.journey inferno 8            # places, figures and scenes
  uv run python -m dante_analyze.journey inferno 8 --raw      # what the rules give without exceptions
  uv run python -m dante_analyze.journey --check              # exceptions that no longer fit or do nothing

A scene begins where the travellers come to another place, where a main figure comes or goes, and where a vision begins or
ends, always with a sentence. A main figure is one who speaks with the travellers or does something to them.

Kinds of exception (`lines` is one verse or a range; `words` is how the first verse begins):

  place    the travellers are here from the first verse on, and what the rules find in the range does not hold; `-` for no move
  aside    not on the stage of the journey: figures and moves in it do not count
  vision   the same, and it is a scene of its own, such as a dream
  apart    the figure is away from the others in these verses
  enter    the figure is on stage from here, and a main one; `-Name` for one who is not there at all
  leave    the figure goes here
  turn     a place where a long scene could be divided
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, field
from functools import cache, cached_property

import dante_corpus as dc
from dante_corpus.coref.tables import guide
from dante_corpus.events import Event

from ._paths import ROOT_DIR

EXCEPTIONS = ROOT_DIR / "interpretations" / "journey"
KINDS = frozenset({"place", "aside", "vision", "apart", "enter", "leave", "turn"})
NONE = "-"                                      # as a value: what the rules find here does not hold

_GOING = frozenset({"andare", "venire", "giungere", "entrare", "intrare", "salire", "scendere", "discendere", "uscire", "passare",
                    "muovere", "appressare", "correre", "montare", "arrivare", "trapassare", "varcare", "partire", "dipartire",
                    "levare", "girare"})
_TAKING = frozenset({"mettere", "trarre", "menare", "condurre", "portare", "porre", "posare", "pingere", "spingere"})
_BEING = frozenset({"essere", "stare", "sedere"})
_FINDING = frozenset({"trovare", "ritrovare"})                  # oneself: *mi ritrovai per una selva*
_CROSSED = frozenset({"passare", "trapassare", "varcare", "salire", "scendere", "discendere", "montare", "girare", "correre"})
_NO_PLACE = frozenset({"notte", "giorno", "ora", "tempo", "passo", "compagnia", "mezzo", "arco"})
_LEAVING = frozenset({"andare", "partire", "dipartire", "tornare", "ritornare", "fuggire", "sparire", "svanire", "ricorrere",
                      "raccogliere", "dileguare", "volare", "rimanere"})
_AT = ("obl:in", "obl:dentro", "obl:su", "obl:sopra", "obl:a", "obl:per", "obl", "obj")
_US = frozenset({"narrator", "travellers"})
LONG = 36                                       # verses from which a scene is looked at again


@dataclass(frozen=True)
class Override:
    canto: int
    first: int
    last: int
    kind: str
    value: str
    words: str                                  # how the first verse begins, so that a change of the text is noticed
    reason: str


@dataclass(frozen=True)
class Move:
    line: int
    place: str                                  # empty where the verse does not say
    source: str                                 # told | said by ... | carried | by hand


@dataclass
class Stay:
    """A figure who is on stage, from the verse that first shows it."""
    name: str
    enter: int
    leave: int
    told: bool                                  # whether the verse says that it goes, or it is only not shown any more
    main: bool = False
    left_behind: bool = False                   # the travellers go, not the figure


@dataclass(frozen=True)
class Scene:
    first: int
    last: int
    place: str
    cast: tuple[str, ...]                       # main figures
    others: tuple[str, ...]                     # who else the poet shows, on stage or only in a picture of the hour or a myth
    reasons: tuple[str, ...]
    turns: tuple[tuple[int, str], ...] = field(default=())     # where a long scene could be divided


@cache
def exceptions(canticle: str) -> tuple[Override, ...]:
    path = EXCEPTIONS / f"{canticle}.tsv"
    if not path.exists():
        return ()
    out = []
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            first, _, last = row["lines"].partition("-")
            if row["kind"] not in KINDS:
                raise ValueError(f"{path}: {row['canto']}:{row['lines']}: unknown kind {row['kind']}")
            out.append(Override(int(row["canto"]), int(first), int(last or first), row["kind"], row["value"], row["words"], row["reason"]))
    return tuple(out)


class Journey:
    def __init__(self, canticle: str, number: int, rows: tuple[Override, ...] | None = None):
        """`rows` stands for exceptions other than the stored ones of this canto."""
        self.canto = dc.canto(canticle, number)
        self.events = self.canto.events()
        self.rows = tuple(e for e in exceptions(canticle) if e.canto == number) if rows is None else rows
        self.end = self.canto.lines()[-1].no
        self.guide = guide(canticle, number)
        self.company = {f.id for f in self.canto.figures() if f.id in _US or f.name == self.guide}

    def _by_hand(self, kind: str) -> list[Override]:
        return [e for e in self.rows if e.kind == kind]

    def _off(self, line: int) -> bool:
        """Whether the verse is not on the stage of the journey."""
        return any(e.first <= line <= e.last for e in self.rows if e.kind in ("aside", "vision"))

    def start(self, line: int) -> int:
        """The first verse of the sentence."""
        return self.canto.enclosing_unit_range(line, line)[0]

    # --- Places ----------------------------------------------------------------------

    def _ids(self, e: Event, role: str) -> set[str]:
        return {f.id for a in e.args if a.role == role and a.who for f in a.who.figures}

    def _no_place(self, f: dc.Figure) -> bool:
        line, _, token = f.id.partition(".")
        return line.isdigit() and token.isdigit() and self.canto.morph()[int(line)][int(token) - 1].lemma in _NO_PLACE

    def _where(self, e: Event) -> str:
        lemma = e.lemma.split("+")[0]
        found = {a.role: f for a in reversed(e.args) if a.role in _AT and a.who
                 and not (a.role == "obj" and lemma not in _CROSSED)
                 for f in a.who.figures if not self.events.stage.acts(f) and not self._no_place(f)}
        role = next((r for r in _AT if r in found), None)
        return found[role].label if role else ""

    def _moving(self, e: Event) -> str | None:
        """Whether the verse says that the travellers come to a place, or are there, and on whose word."""
        lemma, form = e.lemma.split("+")[0], e.form.summary()
        said = e.contexts[0].who if len(e.contexts) == 1 and e.contexts[0].kind == "speech" else None
        if e.contexts and not (said and any(f.id in self.company for f in said.figures)) or "future" in form or "pluperfect" in form:
            return None
        if said and not any(t in form for t in ("remote past", "perfect")):
            return None
        goes = (lemma in _GOING or lemma in _TAKING | _FINDING and not self._ids(e, "obj") - _US) and self._ids(e, "subj") & _US or lemma in _TAKING and self._ids(e, "obj") & _US
        is_there = lemma in _BEING and not said and self._ids(e, "subj") & _US and self._where(e)
        return ("told" if e.told else f"said by {said}") if goes or is_there else None

    @cached_property
    def own_moves(self) -> list[Move]:
        """Without the place carried over from the canto before."""
        found = {}
        for e in self.events:
            if (source := self._moving(e)) and not self._off(e.at[0]):
                place = self._where(e)
                if e.at[0] not in found or place and not found[e.at[0]].place:
                    found[e.at[0]] = Move(e.at[0], place, source)
        for x in self._by_hand("place"):
            for n in range(x.first, x.last + 1):
                found.pop(n, None)
            if x.value != NONE:
                found[x.first] = Move(x.first, x.value, "by hand")
        return [found[n] for n in sorted(found)]

    @cached_property
    def moves(self) -> list[Move]:
        if any(m.line == 1 for m in self.own_moves):
            return self.own_moves
        return [Move(1, place_at_end(self.canto.canticle, self.canto.number - 1), "carried"), *self.own_moves]

    def place(self, line: int) -> str:
        return next((m.place for m in reversed(self.moves) if m.line <= line and m.place), "")

    # --- Figures ---------------------------------------------------------------------

    @cached_property
    def stays(self) -> list[Stay]:
        talkers = set()
        for s in self.events.sayings:
            if s.told and s.speaker and s.addressee and not self._off(s.at[0]):
                for a, b in ((s.speaker, s.addressee), (s.addressee, s.speaker)):
                    if any(f.id in self.company for f in a.figures):
                        talkers |= {f.id for f in b.figures}
        for e in self.events:                                   # or who does something to them
            if e.told and not self._off(e.at[0]):
                talkers |= {p.doer.id for p in e.pairs() if p.other.id in _US}
        reader = {f.id for c in self.events.calls for f in c.who.figures}
        gone, behind = {}, set()
        for e in self.events:
            if not e.told or self._off(e.at[0]):
                continue
            lemma = e.lemma.split("+")[0]
            if lemma in _LEAVING and not self._ids(e, "obj") - self._ids(e, "subj"):
                for i in self._ids(e, "subj"):
                    gone.setdefault(i, []).append(e.at[0])
            if lemma == "lasciare" and self._ids(e, "subj") & self.company:
                for i in self._ids(e, "obj"):
                    behind.add((i, e.at[0]))
                    gone.setdefault(i, []).append(e.at[0])
        out = []
        for p in self.canto.presence():
            shown = [n for n in p.shown if not self._off(n)]
            f = p.figure
            if not shown or f.id in _US or f.id in reader or f.name == self.guide:
                continue
            left = max((n for n in gone.get(f.id, ()) if n >= shown[-1] - 6), default=None)
            out.append(Stay(f.label, shown[0], left or shown[-1], left is not None, f.id in talkers, (f.id, left) in behind))
        for x in self.rows:
            if x.kind not in ("enter", "leave"):
                continue
            name, _, other = x.value.partition("=")                 # `Name`, or `-Name` for someone who is not there
            name = name.strip()
            if x.kind == "enter" and name.startswith(NONE):
                out = [s for s in out if s.name != name[1:]]
                continue
            stay = next((s for s in out if s.name == name), None)
            if stay is None:
                out.append(stay := Stay(name, x.first, x.last, False))
            stay.main = True
            if x.kind == "enter":
                stay.enter = x.first
            else:
                stay.leave, stay.told = x.first, True
        return sorted(out, key=lambda s: s.enter)

    # --- Scenes ----------------------------------------------------------------------

    @cached_property
    def scenes(self) -> list[Scene]:
        cuts: dict[int, list[str]] = {1: []}
        here = self.moves[0].place
        for m in self.moves[1:]:
            if m.place and m.place != here:
                cuts.setdefault(self.start(m.line), []).append(f"to {m.place} ({m.line})")
                here = m.place
        for s in self.stays:
            if s.main:
                if self.start(s.enter) > 1:
                    cuts.setdefault(self.start(s.enter), []).append(f"{s.name} appears ({s.enter})")
                if s.told and s.left_behind:
                    cuts.setdefault(self.start(s.leave), []).append(f"{s.name} is left ({s.leave})")
                elif s.told and (after := self.canto.enclosing_unit_range(s.leave, s.leave)[1] + 1) <= self.end:
                    cuts.setdefault(after, []).append(f"{s.name} has gone ({s.leave})")
        for x in self._by_hand("apart"):
            cuts.setdefault(self.start(x.first), []).append(f"{x.value} goes apart ({x.first})")
            if x.last < self.end:
                cuts.setdefault(self.start(x.last + 1), []).append(f"{x.value} is back ({x.last + 1})")
        for x in self._by_hand("vision"):
            cuts.setdefault(self.start(x.first), []).append(f"{x.value} begins ({x.first})")
            if x.last < self.end:
                cuts.setdefault(self.start(x.last + 1), []).append(f"{x.value} ends ({x.last})")
        firsts = sorted(cuts)
        out = []
        for a, b in zip(firsts, [n - 1 for n in firsts[1:]] + [self.end]):
            here = [s for s in self.stays if s.enter <= b and s.leave >= a and not (s.left_behind and s.leave >= a > s.enter)]
            cast, others = (tuple(s.name for s in here if s.main is main) for main in (True, False))
            place = next((x.value for x in self._by_hand("vision") if x.first <= a <= x.last), None) or self.place(b)
            out.append(Scene(a, b, place, cast, others, tuple(cuts[a]), self._turns(a, b) if b - a + 1 >= LONG else ()))
        return out

    def _turns(self, first: int, last: int) -> tuple[tuple[int, str], ...]:
        """Where a long scene could be divided: another speaks at the outer level, or a turn of topic noted by hand."""
        out, before = {}, None

        def within(quotes):
            for q in quotes:
                yield q
                if q.end_line - q.start_line + 1 >= LONG:       # what a long speech quotes
                    yield from within(q.children)

        for q in within(self.canto.quotes()):
            if first <= q.start_line <= last:
                who = str(self.canto.parties(q).speaker)
                if who != before and self.start(q.start_line) > first:
                    out[self.start(q.start_line)] = f"{who} speaks"
                before = who
        for x in self._by_hand("turn"):
            if first < x.first <= last:
                out[x.first] = x.value
        return tuple(sorted(out.items()))


@cache
def place_at_end(canticle: str, number: int) -> str:
    """The last place that a verse of this canto or one before it names."""
    if number < 1:
        return ""
    own = next((m.place for m in reversed(Journey(canticle, number).own_moves) if m.place), "")
    return own or place_at_end(canticle, number - 1)


def check() -> list[str]:
    """Exceptions whose verse reads otherwise, and those that change nothing."""
    out = []
    for canticle in dc.canticles():
        rows = exceptions(canticle)
        for number in sorted({e.canto for e in rows}):
            own = tuple(e for e in rows if e.canto == number)
            full = Journey(canticle, number, own)
            for e in own:
                where = f"{canticle} {number}:{e.first} {e.kind} {e.value}"
                if not full.canto.line(e.first).text.startswith(e.words) or not e.words:
                    out.append(f"{where}: the verse reads {full.canto.line(e.first).text!r}")
                rest = Journey(canticle, number, tuple(x for x in own if x is not e))
                if (rest.moves, rest.stays, rest.scenes) == (full.moves, full.stays, full.scenes):
                    out.append(f"{where}: changes nothing")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("canticle", nargs="?", choices=dc.canticles())
    ap.add_argument("canto", nargs="?", type=int)
    ap.add_argument("--raw", action="store_true", help="without exceptions for this canto")
    ap.add_argument("--check", action="store_true", help="test the exceptions of all cantos")
    args = ap.parse_args()
    if args.check:
        problems = check()
        print("\n".join(problems) or "all exceptions fit")
        return bool(problems)
    if args.canto is None:
        ap.error("a canticle and a canto, or --check")
    j = Journey(args.canticle, args.canto, () if args.raw else None)
    print("places")
    for m in j.moves:
        print(f"  {m.line:4} {m.place or '(not said)'}  [{m.source}]")
    print("figures")
    for s in j.stays:
        print(f"  {s.enter:4}-{s.leave:<4}{'leaves' if s.told else 'last seen':10} {'*' if s.main else ' '} {s.name}")
    print("scenes")
    for s in j.scenes:
        print(f"  {s.first}-{s.last}  {s.place or '?'}  | {', '.join(s.cast) or '-'}{f" ({', '.join(s.others)})" if s.others else ''} | {'; '.join(s.reasons)}")
        for n, why in s.turns:
            print(f"      {n}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

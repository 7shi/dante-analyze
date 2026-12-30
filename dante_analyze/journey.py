"""Where the travellers are, who comes and goes, and the scenes cut by it.

Rules over the events of `dante-corpus`, with exceptions laid over them from `interpretations/journey/<canticle>.tsv`. No
model is asked, and nothing but the exceptions is stored.

  uv run python -m dante_analyze.journey inferno 8            # places, figures and scenes
  uv run python -m dante_analyze.journey inferno 8 --raw      # what the rules give without exceptions
  uv run python -m dante_analyze.journey --check              # exceptions that no longer fit or do nothing

A scene begins where the travellers come to another place, where a main figure comes or goes, and where a vision begins or
ends, always with a sentence. A main figure is one who speaks with the travellers or does something to them, or who has a name and
speaks near them.

Kinds of exception (`lines` is one verse or a range; `words` is how the first verse begins):

  place    the travellers are here from the first verse on, and what the rules find in the range does not hold; `-` for no move
  aside    not on the stage of the journey: figures and moves in it do not count
  vision   the same, and it is a scene of its own, such as a dream
  apart    the figure is away from the others in these verses
  enter    the figure is on stage from here, and a main one; `-Name` for one who is not there at all
  among    these figures, separated by `; `, are some of those who are on stage already, so that no scene begins with them
  leave    the figure goes here
  turn     a place where a long scene could be divided
"""
from __future__ import annotations

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from functools import cache, cached_property

import dante_corpus as dc
from dante_corpus.coref.tables import guide
from dante_corpus.events import Event

from ._paths import ROOT_DIR

EXCEPTIONS = ROOT_DIR / "interpretations" / "journey"
KINDS = frozenset({"place", "aside", "vision", "apart", "enter", "among", "leave", "turn"})
NONE = "-"                                      # as a value: what the rules find here does not hold

_GOING = frozenset({"andare", "gire", "venire", "giungere", "entrare", "intrare", "salire", "scendere", "discendere", "uscire", "passare",
                    "muovere", "appressare", "correre", "montare", "arrivare", "trapassare", "varcare", "partire", "dipartire",
                    "levare", "girare", "divenire"})
_TAKING = frozenset({"mettere", "trarre", "menare", "condurre", "portare", "porre", "posare", "pingere", "spingere"})
_BEING = frozenset({"essere", "stare", "ristare", "restare", "sedere"})
_FINDING = frozenset({"trovare", "ritrovare"})                  # oneself: *mi ritrovai per una selva*
_CROSSED = frozenset({"passare", "trapassare", "varcare", "salire", "scendere", "discendere", "montare", "girare", "correre"})
_NO_PLACE = frozenset({"notte", "giorno", "ora", "tempo", "passo", "compagnia", "mezzo", "arco", "pena", "vespero", "guisa", "tale", "rene", "forse", "disio",
                       "mente", "pensiero", "errore", "cura", "fede", "libertà", "parola", "vista"})       # nor what one thinks, says or sees
_WAY = frozenset({"via", "cammino", "sentiero", "strada"})
_TOWARD = ("inver", "ver'", "ver’", "verso")                   # not there yet: *inver' la terra*
_PARTING = {"lasciare": "obj", "partire": "obl:da", "dipartire": "obl:da"}
_THERE = frozenset({"là", "lì", "quivi", "ivi", "colà"})
_VANISHING = frozenset({"sparire", "disparire", "svanire", "dileguare"})   # not there any more, though the poet names them later
_LEAVING = _VANISHING | frozenset({"andare", "gire", "partire", "dipartire", "tornare", "ritornare", "fuggire", "ricorrere",
                      "raccogliere", "volare", "rimanere", "ascondere", "nascondere"})
_AT = ("obl:in", "obl:dentro", "obl:su", "obl:sopra", "obl:a", "obl:per", "obl:lungo", "obl", "obj")
_US = frozenset({"narrator", "travellers"})
WITH_THEM = {"Stazio": (21, 33)}                 # from one canto of the Purgatorio to the other; a convention like `guide`: the verse seldom says that he is there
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
    among: bool = False                         # one of those who are there already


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
        self._skel = {(s.line, s.token): s for s in self.canto.skel()}
        self.rows = tuple(e for e in exceptions(canticle) if e.canto == number) if rows is None else rows
        self.end = self.canto.lines()[-1].no
        self.guide = guide(canticle, number)
        self.company = {f.id for f in self.canto.figures() if f.id in _US or f.name == self.guide}

    def _by_hand(self, kind: str) -> list[Override]:
        return [e for e in self.rows if e.kind == kind]

    def off_stage(self, line: int) -> bool:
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

    def arguments_at(self, e: Event) -> list[tuple[str, tuple[int, int]]]:
        return [(a.role, (a.line, a.token)) for a in self._skel[e.at].args if a.line] if e.at in self._skel else []

    def _takes_way(self, e: Event) -> bool:
        """*prendemmo via giù per lo scarco*"""
        return e.lemma in ("prendere", "riprendere") and any(
            role == "obj" and self.canto.morph()[line][token - 1].lemma in _WAY for role, (line, token) in self.arguments_at(e))

    def _where(self, e: Event) -> str:
        lemma = e.lemma.split("+")[0]
        aimed = {role for role, (line, token) in self.arguments_at(e) if any(
            d.deprel == "case" and (d.head_line, d.head_token) == (line, token) and d.word.lower().startswith(_TOWARD)
            for d in self.canto.dep()[line])}
        found = {a.role: f for a in reversed(e.args) if a.role in _AT and a.role not in aimed and a.who
                 and not (a.role == "obj" and lemma not in _CROSSED)
                 for f in a.who.figures if not self.events.stage.acts(f) and not self._no_place(f)}
        role = next((r for r in _AT if r in found), None) if lemma != "divenire" or (
            "travellers" in self._ids(e, "subj")) else None      # *Noi divenimmo a piè del monte*, but *tal divenn' io a le parole*
        if role:
            return found[role].label
        for d in (d for n in (e.at[0], e.at[0] + 1) if n in self.canto.dep() for d in self.canto.dep()[n]):
            if (d.head_line, d.head_token) == e.at and d.deprel == "advmod" and d.word.lower() in _THERE:
                if (who := self.canto.referent((d.line, d.token))) and len(who.figures) == 1 and not self._no_place(who.figures[0]):
                    return who.figures[0].label                 # *divenimmo là 've spiccia ... un picciol fiumicello*
        return ""

    def _moving(self, e: Event) -> str | None:
        """Whether the verse says that the travellers come to a place, or are there, and on whose word."""
        lemma, form = e.lemma.split("+")[0], e.form.summary()
        said = e.contexts[0].who if len(e.contexts) == 1 and e.contexts[0].kind == "speech" else None
        if e.contexts and not (said and any(f.id in self.company for f in said.figures)) or "future" in form or "pluperfect" in form:
            return None
        if said and ("perfect" not in form or "remote" in form):      # *siam venuti*, not what they once did
            return None
        # *leväi li occhi a' monti*: only the eyes go
        moves_else = lemma not in _CROSSED and any(role == "obj" for role, _ in self.arguments_at(e)) and not self._ids(e, "obj") & _US
        goes = (lemma in _GOING and not moves_else or self._takes_way(e) or lemma in _TAKING | _FINDING and not self._ids(e, "obj") - _US) and self._ids(e, "subj") & _US or lemma in _TAKING and self._ids(e, "obj") & _US
        is_there = lemma in _BEING and not said and not any(a.role == "attr" for a in e.args) and self._ids(e, "subj") & _US and self._where(e)
        return ("told" if e.told else f"said by {said}") if goes or is_there else None

    @cached_property
    def own_moves(self) -> list[Move]:
        """Without the place carried over from the canto before."""
        found = {}
        for e in self.events:
            if (source := self._moving(e)) and not self.off_stage(e.at[0]):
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
        return self.stays_after(at_the_end(self.canto.canticle, self.canto.number - 1))

    def stays_after(self, before: frozenset[str]) -> list[Stay]:
        """Given who is there when the canto begins."""
        talkers = set()
        for s in self.events.sayings:
            if s.told and s.speaker and not self.off_stage(s.at[0]):
                for a, b in ((s.speaker, s.addressee), (s.addressee, s.speaker)) if s.addressee else ():
                    if any(f.id in self.company for f in a.figures):
                        talkers |= {f.id for f in b.figures}
                talkers |= {f.id for f in s.speaker.figures if f.name}      # those hunted by dogs in *Inf.* 13
        for e in self.events:                                   # or who does something to them
            if e.told and not self.off_stage(e.at[0]):
                talkers |= {p.doer.id for p in e.pairs() if p.other.id in _US}
        reader = {f.id for c in self.events.calls for f in c.who.figures} - talkers     # not *o anima lombarda*, who answers
        gone, behind, vanished = {}, set(), {}
        for e in self.events:
            if not e.told or self.off_stage(e.at[0]):
                continue
            lemma = e.lemma.split("+")[0]
            if lemma in _LEAVING and not self._ids(e, "obj") - self._ids(e, "subj"):
                for i in self._ids(e, "subj"):
                    gone.setdefault(i, []).append(e.at[0])
                    if lemma in _VANISHING:
                        vanished[i] = e.at[0]
            if lemma in _PARTING and self._ids(e, "subj") & self.company:
                for i in self._ids(e, _PARTING[lemma]):
                    behind.add((i, e.at[0]))
                    gone.setdefault(i, []).append(e.at[0])
        out = []
        for p in self.canto.presence():
            shown = [n for n in p.shown if not self.off_stage(n)]
            f = p.figure
            if not shown or f.id in _US or f.id in reader or f.name == self.guide:
                continue
            left = max((n for n in gone.get(f.id, ()) if n >= shown[-1] - 6), default=None) or vanished.get(f.id)
            out.append(Stay(f.label, shown[0], left or shown[-1], left is not None, f.id in talkers, (f.id, left) in behind))
        for s in out:
            if s.name in before:                                # Stazio goes on with them
                s.enter, s.main = 1, True
        for name, (first, last) in WITH_THEM.items() if self.canto.canticle == "purgatorio" else ():
            if first <= self.canto.number <= last:
                stay = next((s for s in out if s.name == name), None)
                if stay is None:
                    out.append(stay := Stay(name, 1, self.end, False))
                if self.canto.number > first:
                    stay.enter = 1
                stay.leave, stay.told, stay.main = self.end, False, True
        for x in self.rows:
            if x.kind == "among":
                for s in out:
                    s.among |= s.name in x.value.split("; ")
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
        for s in self.stays:                                    # first who comes, since one may go as another comes
            if s.main:
                if self.start(s.enter) > 1 and not s.among:
                    cuts.setdefault(self.start(s.enter), []).append(f"{s.name} appears ({s.enter})")
        for s in self.stays:
            if s.main:
                if s.told and (s.left_behind or self.start(s.leave) in cuts):
                    cuts.setdefault(self.start(s.leave), []).append(f"{s.name} {'is left' if s.left_behind else 'goes'} ({s.leave})")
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
            here = [s for s in self.stays if s.enter <= b and s.leave >= a and not (s.left_behind and self.start(s.leave) == a > s.enter)]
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


@cache
def at_the_end(canticle: str, number: int) -> frozenset[str]:
    """The main figures with a name whom the canto leaves on stage. It does not look further back than this one canto."""
    if number < 1:
        return frozenset()
    one = Journey(canticle, number)
    named = {f.label for f in one.canto.figures() if f.name}
    return frozenset(s.name for s in one.stays_after(frozenset()) if s.main and s.name in named and not s.told and s.leave >= one.end - LONG)


def _check_canto(canticle: str, number: int) -> list[str]:
    out, own = [], tuple(e for e in exceptions(canticle) if e.canto == number)
    full = Journey(canticle, number, own)
    for e in own:
        where = f"{canticle} {number}:{e.first} {e.kind} {e.value}"
        if not full.canto.line(e.first).text.startswith(e.words) or not e.words:
            out.append(f"{where}: the verse reads {full.canto.line(e.first).text!r}")
        rest = Journey(canticle, number, tuple(x for x in own if x is not e))
        if (rest.moves, rest.stays, rest.scenes) == (full.moves, full.stays, full.scenes):
            out.append(f"{where}: changes nothing")
    return out


def check(workers: int = 1) -> list[str]:
    """Exceptions whose verse reads otherwise, and those that change nothing."""
    cantos = [(c, n) for c in dc.canticles() for n in sorted({e.canto for e in exceptions(c)})]
    if workers == 1:
        return [p for c, n in cantos for p in _check_canto(c, n)]
    with ProcessPoolExecutor(workers) as pool:
        return [p for found in pool.map(_check_canto, *zip(*cantos)) for p in found]


def main(argv: list[str] | None = None, prog: str | None = None) -> int:
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("canticle", nargs="?", choices=dc.canticles())
    ap.add_argument("canto", nargs="?", type=int)
    ap.add_argument("--raw", action="store_true", help="without exceptions for this canto")
    ap.add_argument("--check", action="store_true", help="test the exceptions of all cantos")
    args = ap.parse_args(argv)
    if args.check:
        problems = check(workers=4)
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
        others = f" ({', '.join(s.others)})" if s.others else ""
        print(f"  {s.first}-{s.last}  {s.place or '?'}  | {', '.join(s.cast) or '-'}{others} | {'; '.join(s.reasons)}")
        for n, why in s.turns:
            print(f"      {n}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

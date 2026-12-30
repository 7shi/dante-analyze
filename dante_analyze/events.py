"""Who does what to whom, and on whose word: the predicates of a canto with figures and contexts.

Read off `dante-corpus` on each call. No model is asked and nothing is stored. Only the public API of `dante_corpus` is
used, so that the module, or a part of it, can move there.

  uv run python -m dante_analyze.events inferno 13                      # the events of a canto
  uv run python -m dante_analyze.events inferno 5 --figure Francesca    # those of one figure

An event does not simply hold: it holds in contexts, listed from the outermost in. Without any, the poet tells it as
having happened. With `speech` alone, a figure says so.

A quote is listed as a saying: who speaks to whom, in the contexts of the verb that brings it in. A noun that belongs to
someone is a tie: *lo mio maestro*, *figliuol d'Anchise*.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from typing import Iterator

import dante_corpus as dc
from dante_corpus.skel import Proposition, proposition

from .tables import verb_labels

Pos = tuple[int, int]

SPEECH = "speech"               # said in a quote; `who` is its speaker
NEGATED = "negated"             # denied, or done without (*sanza far motto*)
CONDITION = "condition"         # after *se*
HYPOTHETICAL = "hypothetical"   # conditional mood
COMMAND = "command"             # imperative
WISH = "wish"                   # subjunctive of a main clause
AIM = "aim"                     # what something is done for; whether it comes about is not said
CONTENT = "content"             # what someone sees, thinks, asks; `who` is the subject of that verb
COMPARED = "compared"           # the picture of a simile

_COMPLEMENTS = frozenset({"ccomp", "xcomp", "csubj"})
_KEPT = frozenset({"compared", "content"})                      # contexts that also hold what is taken for granted
_COMPARING = frozenset({"come", "quale", "siccome"})
_ANSWERING = frozenset({"sì", "così", "tale", "cotale"})        # what takes a simile up again
_SEEMING = frozenset({"parere", "sembrare", "sembiare", "credere", "stimare", "giudicare", "chiamare", "dire"})
_CONCEDING = frozenset({"benché", "avvegna", "avvegnaché", "quantunque", "tuttoché"})
_AIMING = frozenset({"per", "a", "acciò", "acciocché", "perché", "che", "affinché"})
_IN_TIME = frozenset({"quando", "finché", "fino", "infino", "mentre"})
_BEFORE_CHE = frozenset({"ancora", "prima", "pria", "innanzi", "anzi", "fino", "infino"})   # *ancor che*, *prima che*
# With a verb that has no person these say that it is done, seen or let happen: *cominciò a dire*, *vidi venire*,
# *van cantando*, *avere disgiunto*.
_CARRIED_OUT = frozenset({"cominciare", "incominciare", "ricominciare", "fare", "lasciare", "vedere", "udire", "sentire",
                          "andare", "venire", "stare", "avere", "tenere"})
_GOING = frozenset({"andare", "venire", "volgere", "muovere", "correre", "tornare", "salire", "scendere", "giungere",
                    "mandare", "menare"})                       # *venite a noi parlar*: what for
_WHEN = frozenset({"remote past", "past anterior"})             # *Come noi fummo giù* is "when"
_SOON = frozenset({"tosto", "ratto", "subito"})                 # *Sì tosto come il vento a noi li piega*
_WITNESSED = frozenset({"vedere", "sapere", "udire", "dire", "sentire"})        # *come vedi* says that it is so
# Nouns that name someone by what is theirs or by a part of a group: *l'ombra d'Abèl*, *la prima di color*
_THEMSELVES = frozenset({"ombra", "anima", "alma", "spirito", "spiro", "luce", "lume", "vita", "splendore", "corpo", "primo",
                         "secondo", "parte", "collegio", "turba"})
_TARGETS = {"iobj": "to", "obl:a": "to", "obl:con": "con", "obl:dietro": "dietro"}     # roles of the verb table
_LIKENED = frozenset({"obl:come", "obl:quale", "obl:siccome"})  # *andavam com' om che torna*
# Adverbs that say where, with *a*, *da* or *di* before whom: *dietro a me*, *di là da noi*
_WHERE = frozenset({"dietro", "retro", "innanzi", "dinanzi", "sopra", "sotto", "presso", "appresso", "vicino", "accanto", "allato",
                    "intorno", "dintorno", "dentro", "fuori", "incontro", "contro", "lungi", "là", "qua"})
_SAME = {"retro": "dietro"}


@dataclass(frozen=True)
class Context:
    kind: str
    at: Pos                                     # the predicate that opens it, or where the quote starts
    verb: str = ""                              # content: the verb it belongs to
    who: dc.Referent | None = None              # speech, content
    quote_id: str = ""

    def __str__(self) -> str:
        if self.kind == SPEECH:
            return f"said by {self.who}"
        return f"{self.kind} of {self.verb} ({self.who})" if self.kind == CONTENT else self.kind


@dataclass(frozen=True)
class Arg:
    role: str                                   # of `skel`; the subject of a passive stays `subj`
    who: dc.Referent | None                     # None: a clause, a predicate noun, a word that means nobody


@dataclass(frozen=True)
class Pair:
    """Someone does something that concerns someone else. In the passive the subject undergoes it."""
    doer: dc.Figure
    label: str | None                           # None: the verb table has none for this verb and role
    role: str
    other: dc.Figure
    event: "Event | Saying | Tie"


class _InContexts:
    contexts: tuple[Context, ...]

    @property
    def told(self) -> bool:
        """The poet tells it as having happened."""
        return not self.contexts

    @property
    def claimed(self) -> bool:
        """Someone, the poet or a speaker, says that it is so."""
        return all(c.kind == SPEECH for c in self.contexts)


@dataclass(frozen=True)
class Event(_InContexts):
    at: Pos
    word: str
    lemma: str
    args: tuple[Arg, ...]
    form: Proposition                           # tense, mood, modal, voice, polarity
    contexts: tuple[Context, ...]
    conditions: tuple[Pos, ...] = ()            # clauses with *se* that depend on it

    @property
    def figures(self) -> tuple[dc.Figure, ...]:
        return tuple(dict.fromkeys(f for a in self.args if a.who for f in a.who.figures))

    def pairs(self) -> list[Pair]:
        passive = self.form.voice == "passive"
        by = {"obl:da", "obl:agent"} if passive else {"subj"}
        doers = [f for a in self.args if a.who and a.role in by for f in a.who.figures]
        lemma, out = self.lemma.split("+")[0], []
        for a in self.args:
            if a.who is None or a.role in by or a.role == "attr" or a.role in _COMPLEMENTS:
                continue                                # `skel` cites a clause by its predicate, which may stand for someone
            role = "obj" if passive and a.role == "subj" else a.role
            label = "compares" if role in _LIKENED else verb_labels().get((lemma, _TARGETS.get(role, role)))
            out += [Pair(d, label, role, f, self) for d in doers for f in a.who.figures if d.id != f.id]
        return out

    def __str__(self) -> str:
        args = ", ".join(f"{a.role}: {a.who}" for a in self.args if a.who)
        where = " > ".join(map(str, self.contexts)) or "told"
        return f"{self.at[0]}.{self.at[1]} {self.lemma} ({args}) [{self.form.summary()}] {where}"


@dataclass(frozen=True)
class Saying(_InContexts):
    """A quote as an act: *Non dimandai "Che hai?"* did not take place. The contexts are those of the act, not of what
    is said in it."""
    quote_id: str
    at: Pos                                     # where the quote starts
    verb: Pos | None                            # the predicate that brings it in, if any
    speaker: dc.Referent | None
    addressee: dc.Referent | None
    contexts: tuple[Context, ...]

    @property
    def figures(self) -> tuple[dc.Figure, ...]:
        return tuple(dict.fromkeys(f for who in (self.speaker, self.addressee) if who for f in who.figures))

    def pairs(self) -> list[Pair]:
        """Nobody is paired with themselves, as in a soliloquy."""
        if self.speaker is None or self.addressee is None:
            return []
        return [Pair(s, "speaks-to", "addressee", a, self)
                for s in self.speaker.figures for a in self.addressee.figures if s.id != a.id]

    def __str__(self) -> str:
        where = " > ".join(map(str, self.contexts)) or "told"
        return f"{self.at[0]}.{self.at[1]} «» ({self.speaker} to {self.addressee}) {where}"


@dataclass(frozen=True)
class Tie(_InContexts):
    """What someone is to someone, said by a noun. Whose is known after *di*, with *mio* and *tuo* from who speaks to whom,
    and with *suo* and *loro* from `coref`, where it has a row."""
    at: Pos                                     # the noun
    word: str
    lemma: str
    who: dc.Referent
    whose: tuple[dc.Figure, ...]
    contexts: tuple[Context, ...]

    @property
    def figures(self) -> tuple[dc.Figure, ...]:
        return tuple(dict.fromkeys((*self.who.figures, *self.whose)))

    def pairs(self) -> list[Pair]:
        if {f.id for f in self.who.figures} & {f.id for f in self.whose}:
            return []                                                   # one of them: *servo de' servi*
        return [Pair(a, None, "of", b, self) for a in self.who.figures for b in self.whose]

    def __str__(self) -> str:
        where = " > ".join(map(str, self.contexts)) or "told"
        return f"{self.at[0]}.{self.at[1]} {self.lemma} ({self.who} of {' + '.join(f.label for f in self.whose)}) {where}"


@dataclass(frozen=True)
class Call:
    """The poet calls upon someone outside of any quote: *O muse*, *Pensa, lettor*."""
    at: Pos
    caller: dc.Figure
    who: dc.Referent


class Events:
    """The events of one canto, in reading order."""

    def __init__(self, canto: dc.Canto):
        self.canto = canto
        self._dep = {(r.line, r.token): r for rows in canto.dep().values() for r in rows}
        self._kids: dict[Pos, list] = defaultdict(list)
        for r in self._dep.values():
            self._kids[r.head_line, r.head_token].append(r)
        self._morph = {(n, i): r for n, rows in canto.morph().items() for i, r in enumerate(rows, 1)}
        self._skel = {(s.line, s.token): s for s in canto.skel()}
        # `skel` has a copula for its predicate, the tree the noun or adjective beside it
        self._pred = {self._host(p): p for p in self._skel}
        self._form = {p: proposition(s, self._dep, self._kids, self._morph) for p, s in self._skel.items()}
        self._within: dict[str, str | None] = {}
        self._spans: dict[str, dc.QuoteSpan] = {}
        self._walk(canto.quotes(), None)
        self._outer: dict[Pos, tuple[Context, ...]] = {}
        self._open: set[Pos] = set()

    def __iter__(self) -> Iterator[Event]:
        return iter(self.all)

    @cached_property
    def all(self) -> tuple[Event, ...]:
        ifs: dict[Pos, list[Pos]] = defaultdict(list)
        for p, form in self._form.items():
            if form.relation.startswith("advcl") and self._marks(p) & {"se"} and form.governor:
                ifs[self._pred.get(form.governor, form.governor)].append(p)
        return tuple(Event(p, s.word, self._morph[p].lemma, self._args(p), self._form[p],
                           self._speech(p) + self.outer(p) + self._own(p), tuple(ifs.get(p, ())))
                     for p, s in sorted(self._skel.items()))

    @cached_property
    def sayings(self) -> tuple[Saying, ...]:
        """The quotes of the canto, those within others included."""
        tokens: dict[str, list[Pos]] = defaultdict(list)
        for p in self._dep:
            if q := self._quote(p):
                tokens[q].append(p)
        out = []
        for q in self._spans:
            who, outer, verb = self.canto.parties(q), self._within[q], self._brings_in(q, tokens[q])
            above = (self._speech(verb) + self.outer(verb) + self._own(verb) if verb
                     else self._said_in(outer))
            # The words of an inner quote may hold all the tokens of the outer one.
            start = min(p for i in (q, *self._inside(q)) for p in tokens[i])
            out.append(Saying(q, start, verb, who.speaker, who.addressee, above))
        return tuple(sorted(out, key=lambda s: s.at))

    @cached_property
    def ties(self) -> tuple[Tie, ...]:
        """Nouns that stand for a figure and belong to one."""
        out = []
        for p in sorted(self._dep):
            if not self._morph[p].pos.startswith("noun") or self._lemma(p) in _THEMSELVES:
                continue
            whose = tuple(dict.fromkeys(f for k in tuple(self._kids.get(p, ())) for f in self._owner(k)))
            who = self.canto.referent(p) if whose else None
            if who is None or not who.figures:
                continue
            if p in self._pred and self._pred[p] != p:                  # *Tu se' lo mio maestro*
                verb = self._pred[p]
                contexts = self._speech(verb) + self.outer(verb) + self._own(verb)
            else:
                contexts = self._speech(p) + ((Context(COMPARED, p),) if self.in_simile(p) else ())
            out.append(Tie(p, self._morph[p].word, self._morph[p].lemma, who, whose, contexts))
        return tuple(out)

    @cached_property
    def poet(self) -> dc.Figure | None:
        """He who speaks outside of any quote."""
        return next((f for f in self.canto.figures() if f.id == "narrator"), None)

    @cached_property
    def calls(self) -> tuple[Call, ...]:
        out = []
        for p, r in sorted(self._dep.items()):
            if r.deprel == "vocative" and self.poet and self._quote(p) is None:
                who = self.canto.referent(p)
                if who and who.figures:
                    out.append(Call(p, self.poet, who))
        return tuple(out)

    def _owner(self, k) -> tuple[dc.Figure, ...]:
        """Whose the noun over `k` is, if `k` says so."""
        p = k.line, k.token
        if k.deprel.startswith("nmod"):
            of = any(c.deprel == "case" and self._lemma((c.line, c.token)) == "di" for c in self._kids.get(p, ()))
            who = self.canto.referent(p) if of else None
        elif k.deprel.startswith("det") and self._lemma(p) in ("mio", "tuo"):
            q = self._quote(p)
            if q is None:                       # outside a quote *tuo* is said to someone whom the poet calls upon
                return (self.poet,) if self.poet and self._lemma(p) == "mio" else ()
            who = self.canto.parties(q)[self._lemma(p) == "tuo"]
            if who and len(who.figures) > 1:
                return ()
        elif k.deprel.startswith("det") and self._lemma(p) in ("suo", "loro", "nostro", "vostro"):
            who = self.canto.referent(p)
        else:
            return ()
        return who.figures if who else ()

    def _inside(self, quote_id: str) -> Iterator[str]:
        for q, parent in self._within.items():
            if parent == quote_id:
                yield q
                yield from self._inside(q)

    def _brings_in(self, quote_id: str, tokens: list[Pos]) -> Pos | None:
        for p in sorted(tokens):
            up = self._dep[p].head_line, self._dep[p].head_token
            if up in self._dep and up in self._pred and self._quote(up) == self._within[quote_id]:
                return self._pred[up]
        return None

    def at(self, line: int, token: int) -> Event:
        return next(e for e in self.all if e.at == (line, token))

    def quote(self, quote_id: str) -> dc.QuoteSpan:
        return self._spans[quote_id]

    def in_simile(self, p: Pos) -> bool:
        """Whether the word belongs to the picture of a simile: under *come*, or under a verb that is."""
        seen: set[Pos] = set()
        while p in self._dep and p not in seen:
            seen.add(p)
            if p in self._pred:
                return any(c.kind == COMPARED for c in self.outer(self._pred[p]))
            if self._under_come(p):
                return True
            p = self._dep[p].head_line, self._dep[p].head_token
        return False

    def _under_come(self, p: Pos) -> bool:
        return any(self._lemma((k.line, k.token)) in _COMPARING and k.deprel in ("case", "mark")
                   for k in self._kids.get(p, ()))

    # --- The tree --------------------------------------------------------------------

    def _host(self, p: Pos) -> Pos:
        r = self._dep[p]
        return (r.head_line, r.head_token) if r.deprel == "cop" else p

    def _walk(self, spans, parent: str | None) -> None:
        for s in spans:
            self._within[s.quote_id], self._spans[s.quote_id] = parent, s
            self._walk(s.children, s.quote_id)

    def _lemma(self, p: Pos) -> str:
        return self._morph[p].lemma.split("+")[0]

    def _marks(self, p: Pos) -> set[str]:
        """What introduces the clause, also a preposition before an infinitive."""
        out = {m.lemma for m in self._form[p].markers}
        return out | {self._lemma((k.line, k.token)) for k in self._kids.get(self._host(p), ())
                      if k.deprel in ("mark", "case")}

    def _quote(self, p: Pos) -> str | None:
        q = self.canto.enclosing_quote(p)
        return q.quote_id if q else None

    # --- Arguments -------------------------------------------------------------------

    def _args(self, p: Pos) -> tuple[Arg, ...]:
        args = [Arg(a.role, who) for a, who in self.canto.arguments(self._skel[p])]
        if not any(a.role == "subj" for a in args):     # `skel` leaves out that of an infinitive or gerund
            who = self.canto.referent(f"{p[0]}.{p[1]}:subj")
            if who is not None:
                args.insert(0, Arg("subj", who))
        return self._where(p, args)

    def _where(self, p: Pos, args: list[Arg]) -> tuple[Arg, ...]:
        """With those whom an adverb of place is measured from: *Vien dietro a me*, *Or mi vien dietro*. The former stand
        under the adverb in the tree, where `skel` does not look."""
        out = list(args)
        for k in self._kids.get(self._host(p), ()):
            adverb = k.line, k.token
            if self._lemma(adverb) not in _WHERE or k.deprel.split(":")[0] not in ("obl", "advmod"):
                continue
            where = _SAME.get(self._lemma(adverb), self._lemma(adverb))
            if where == "dietro" and not self._kids.get(adverb):
                out = [Arg("obl:dietro", a.who) if a.role == "iobj" else a for a in out]
            for d in self._kids.get(adverb, ()):
                at = d.line, d.token
                if d.deprel.split(":")[0] in ("obl", "nmod") and any(
                        c.deprel == "case" and self._lemma((c.line, c.token)) in ("a", "da", "di") for c in self._kids.get(at, ())):
                    out.append(Arg(f"obl:{where}", self.canto.referent(at)))
        return tuple(out)

    def _subject(self, p: Pos) -> dc.Referent | None:
        args = {a.role: a.who for a in self._args(p) if a.who and a.who.figures}
        return args.get("subj") or args.get("iobj")     # *mi piace*, *a cui pareva*

    # --- Contexts --------------------------------------------------------------------

    def _speech(self, p: Pos) -> tuple[Context, ...]:
        return self._said_in(self._quote(p))

    def _said_in(self, q: str | None) -> tuple[Context, ...]:
        out = []
        while q:
            s = self._spans[q]
            out.append(Context(SPEECH, (s.start_line, 0), who=self.canto.parties(q).speaker, quote_id=q))
            q = self._within[q]
        return tuple(reversed(out))

    def _own(self, p: Pos) -> tuple[Context, ...]:
        """What the predicate itself says about its holding. It covers what it governs, but not a clause beside it."""
        form, out = self._form[p], []
        if form.mood == "conditional":
            out.append(Context(HYPOTHETICAL, p))
        elif form.mood == "imperative" or (form.mood == "infinitive" and form.polarity == "negative" and self._quote(p)
                                           and form.relation in ("", "conj", "parataxis")):    # *Non impedir*
            out.append(Context(COMMAND, p))
        elif form.mood == "subjunctive" and form.relation in ("", "conj", "parataxis") and not self.outer(p):
            out.append(Context(WISH, p))
        if self._denied(p):
            out.append(Context(NEGATED, p))
        return tuple(out)

    def _denied(self, p: Pos) -> bool:
        form, kids = self._form[p], self._kids.get(self._host(p), ())
        for n in form.negators:         # *che Prato, non ch'altri, t'agogna*: "let alone others"
            after = n[0], n[1] + 1
            if self._lemma(n) == "non" and after in self._morph and self._lemma(after) == "senza":
                continue                # *non sanza virtù ... cerchi*
            if not (self._lemma(n) == "non" and after in self._morph and self._lemma(after) == "che"
                    and any((k.line, k.token) == after and k.deprel == "mark" for k in kids)):
                return True
        return any(k.deprel.startswith(("nsubj", "obj", "obl")) and (k.line, k.token) < p     # *né dolcezza ... potero*
                   and any(self._lemma((d.line, d.token)) == "né" for d in self._kids.get((k.line, k.token), ()))
                   for k in kids)

    def outer(self, p: Pos) -> tuple[Context, ...]:
        """The contexts the clause stands in, those of its quote and its own left out."""
        if p not in self._outer:
            if p in self._open:                         # a circle through a copula
                return ()
            self._open.add(p)
            self._outer[p] = self._find_outer(p)
            self._open.discard(p)
        return self._outer[p]

    def _find_outer(self, p: Pos) -> tuple[Context, ...]:
        form, marks = self._form[p], self._marks(p)
        relation, up = form.relation.split(":")[0], form.governor
        if relation == "cop" or up is None or self._quote(up) != self._quote(p):
            return self._link(p, marks)                 # a quote is a context of its own
        g = self._pred.get(up)
        if g is None or relation not in _COMPLEMENTS | {"advcl", "conj", "parataxis"}:
            return self._in_phrase(p, up)
        if relation in ("conj", "parataxis"):
            above = self.outer(g)
            if form.mood in ("imperative", "conditional") and form.mood != self._form[g].mood:
                above = tuple(c for c in above if c.kind in _KEPT)              # *Se ... ti piaccia ..., e dinne*
            elif "ma" in marks and above and above[-1].kind == NEGATED:
                above = above[:-1]                                              # *non a viver ..., ma per seguir*
            return above + self._link(p, marks)
        if relation == "advcl":
            above, link = self.outer(g), self._link(p, marks)
            if form.mood == "indicative" and not link:      # *quando li alti versi scrissi*, whatever it stands beside
                above = tuple(c for c in above if c.kind in _KEPT)
            return above + link
        above = self.outer(g) + self._own(g)
        verb = self._lemma(g)
        if verb == "avvenire" and "che" in marks and form.mood == "subjunctive":     # *Avvegna che*: although
            return self.outer(g)
        if form.mood == "" and relation == "xcomp" and verb not in _SEEMING:          # *vid' io ... pudica in faccia*
            return above
        if form.mood in ("infinitive", "gerund", "participle"):
            if form.mood == "infinitive" and (verb in _GOING or verb == "fare" and marks & {"a", "per"}) and self._quote(g) == self._quote(p):
                return above + (Context(AIM, p),)
            if verb in _CARRIED_OUT:
                return above
        return above + (Context(CONTENT, g, verb, self._subject(g)),)

    def _link(self, p: Pos, marks: set[str]) -> tuple[Context, ...]:
        form = self._form[p]
        if "se" in marks:
            return (Context(CONDITION, p),)
        if found := self._compared(p, marks):
            return found
        if "senza" in marks or "sanza" in marks:
            return (Context(NEGATED, p),)
        if form.relation.startswith("advcl"):
            if form.mood == "infinitive" and marks & {"per", "a"}:
                return (Context(AIM, p),)
            if form.mood == "subjunctive" and marks & _AIMING and not marks & (_CONCEDING | _IN_TIME) \
                    and not self._ancor_che(p):
                return (Context(AIM, p),)
        return ()

    def _ancor_che(self, p: Pos) -> bool:
        """*ancor che fosse tardi*, *prima che*: the first word depends on another in the tree."""
        return any((m.line, m.token - 1) in self._morph and self._lemma((m.line, m.token - 1)) in _BEFORE_CHE
                   for m in self._form[p].markers if m.lemma == "che")

    def _compared(self, p: Pos, marks: set[str]) -> tuple[Context, ...]:
        """*come* before a clause, unless it means "when" or "as is the case", or the clause is what the picture is
        compared with."""
        form, host = self._form[p], self._host(p)
        if form.relation.startswith("advcl"):
            marks = marks | {self._lemma((k.line, k.token)) for k in self._kids.get(host, ()) if k.deprel == "advmod"
                             and self._lemma((k.line, k.token)) == "come"}
        if "come" in marks and any(k.deprel == "advmod" and self._lemma((k.line, k.token)) in ("più", "meno")
                                   for k in self._kids.get(host, ())):
            return ()                                           # *com' più m'attempo*: the more
        if marks & _COMPARING and (form.tense not in _WHEN or "quale" in marks) and not self._taken_up(p) and not self._as_it_is(p):
            return (Context(COMPARED, p),)
        if form.relation.startswith("advcl"):
            if host != p and self._lemma(host) == "quale":      # *E qual è quei che ...*
                return (Context(COMPARED, p),)
            for k in self._kids.get(host, ()):  # *Quali colombe ... vegnon*, *Quante 'l villan ... vede lucciole*
                if k.deprel.startswith(("nsubj", "obj")) and any(
                        self._lemma((d.line, d.token)) in ("quale", "quanto") and d.deprel.startswith("det")
                        for d in self._kids.get((k.line, k.token), ())):
                    return (Context(COMPARED, p),)
        return ()

    def _as_it_is(self, p: Pos) -> bool:
        """*come vedi*, *come fa* of the same subject, *sì tosto come*."""
        form = self._form[p]
        if form.mood != "indicative" or form.governor is None:
            return False
        g = self._pred.get(form.governor)
        if g is None:
            return self._lemma(form.governor) in _SOON
        if self._lemma(p) in _WITNESSED and self._morph[p].person in ("1", "2"):
            return True
        one, other = self._subject(p), self._subject(g)
        return bool(self._lemma(p) == "fare" and one and other and set(one.figures) & set(other.figures))

    def _taken_up(self, p: Pos) -> tuple[Pos, Pos] | None:
        """*Come d'un stizzo verde ..., sì de la scheggia rotta usciva*: from *come* to *sì*, of one verb."""
        kids = [(k.line, k.token) for k in self._kids.get(self._host(p), ())]
        start = next((k for k in sorted(kids) if self._lemma(k) in _COMPARING), None)
        end = next((k for k in sorted(kids) if start and k > start and self._lemma(k) in _ANSWERING), None)
        return (start, end) if start and end else None

    def _in_phrase(self, p: Pos, up: Pos) -> tuple[Context, ...]:
        """A clause that belongs to a noun. It stands in the contexts of the noun as far as it needs them: a picture
        colours all that is in it, but *non vidi l'uomo che venne* does not deny that he came, while
        *non vedea persona che 'l facesse* does."""
        compared, seen = False, set()
        while up not in self._pred and up in self._dep and up not in seen:
            seen.add(up)
            compared |= self._under_come(up)
            r = self._dep[up]
            below, up = up, (r.head_line, r.head_token)
        g = self._pred.get(up)
        if g is None or self._quote(g) != self._quote(p):
            above = ()
        else:
            if seen and (span := self._taken_up(g)):
                compared |= span[0] < below < span[1]
            above = self.outer(g) + self._own(g)
        if self._form[p].mood != "subjunctive":
            above = tuple(c for c in above if c.kind == COMPARED)
        if not self._form[p].relation.startswith("acl"):
            above += self._link(p, self._marks(p))
        if compared and not any(c.kind == COMPARED for c in above):
            above += (Context(COMPARED, p),)
        return above


def events(canticle: str, canto: int) -> Events:
    return Events(dc.canto(canticle, canto))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("canticle", choices=dc.canticles())
    ap.add_argument("canto", type=int)
    ap.add_argument("--figure", help="only events with a figure whose name holds this")
    ap.add_argument("--verses", action="store_true", help="print each verse before its events")
    args = ap.parse_args()
    line, found = 0, events(args.canticle, args.canto)
    for e in sorted((*found.sayings, *found.ties, *found), key=lambda e: e.at):      # a saying before its first word
        if args.figure and not any(args.figure in f.label for f in e.figures):
            continue
        if args.verses and e.at[0] != line:
            line = e.at[0]
            print(f"{line:4} {dc.canto(args.canticle, args.canto).line(line).text}")
        print(("     " if args.verses else "") + str(e))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

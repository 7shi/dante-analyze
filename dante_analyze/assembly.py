"""Stage 3 of the architecture: figures, events, speech and presence, read off the corpus, the
stored answers and the corrections. No model is called and nothing here is a source: it is rebuilt.

Corrections (`interpretations/corrections/<canticle>/NN.tsv`) hold what a check against the
commentaries changed. They stand apart from the answers, win over them, and outlive a rerun.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Iterable

import dante_corpus as dc

from ._paths import INTERPRETATIONS_DIR
from .corpus_adapter import CantoAdapter, SkelArgItem, SkelItem
from .frame import TRAVELLERS, Node, parse_mention, slot_mention
from .labels import fold_key
from .questions import (
    ANYONE, CLAUSE, NONE, UNKNOWN_NAMES, Question, Questions, Reply, load_answers, name_parts, same_name,
)

CORRECTIONS_DIR = INTERPRETATIONS_DIR / "corrections"
TABLES_DIR = INTERPRETATIONS_DIR / "tables"
_FIELDS = ("kind", "coord", "word", "answer", "source", "note")
_GOD = "Dio"                                       # narration that names God does not show God
_KINDS = {"PERSON": "person", "DEITY": "person", "GROUP": "person", "CREATURE": "creature", "PLACE": "place"}
_TARGETS = {"obj": "obj", "iobj": "to", "obl:a": "to", "obl:con": "con"}      # roles of the verb table


@cache
def noun_kinds() -> dict[str, str]:
    """Noun lemma -> person | creature | either. A noun that is not listed is a thing."""
    return {row["lemma"]: row["kind"] for row in _table("nouns")}


@cache
def verb_labels() -> dict[tuple[str, str], str]:
    """(verb lemma, obj | to | con) -> one of the 31 relation labels, for verbs that have one meaning."""
    return {(row["lemma"], row["role"]): row["label"] for row in _table("verbs")}


def _table(name: str) -> list[dict[str, str]]:
    with (TABLES_DIR / f"{name}.tsv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def guide(canticle: str, canto: int) -> str:
    """Who goes with Dante: like the narrator's *io*, a convention of the work and not grammar."""
    if canticle == "inferno" or canticle == "purgatorio" and canto <= 30:
        return "Virgilio"
    return "Beatrice" if canticle == "purgatorio" or canto <= 30 else "Bernardo di Chiaravalle"


# --- Corrections -------------------------------------------------------------------------

@dataclass(frozen=True)
class Correction:
    kind: str       # figure: the whole group of `coord`; position: `coord` alone
    coord: str      # a mention (`13.7`, `7.2:subj`) or a party of a quote (`speaker:5:88`)
    word: str       # the word there, to notice a change of the corpus; empty for a party
    answer: str     # a name, `=13.7` (the figure of that position), `(anyone)` or `(clause)`
    source: str     # what it rests on, such as `Serravalle 13:58`
    note: str = ""


def corrections_path(canticle: str, canto: int) -> Path:
    return CORRECTIONS_DIR / canticle / f"{canto:02}.tsv"


def load_corrections(path: Path) -> list[Correction]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    out = []
    for number, row in enumerate(rows, start=2):
        c = Correction(**{k: (row.get(k) or "").strip() for k in _FIELDS})
        if c.kind not in ("figure", "position") or not c.coord or not c.answer or not c.source:
            raise ValueError(f"{path}:{number}: needs figure or position, a coord, an answer and a source")
        out.append(c)
    return out


# --- What comes out ----------------------------------------------------------------------

@dataclass(eq=False)
class Figure:
    """Whatever a group of positions stands for."""
    id: str                                         # its name, or `name@line` for a description
    name: str
    line: int                                       # where it first occurs
    kind: str                                       # person | creature | place | thing | "" (either)
    nodes: list[Node] = field(default_factory=list)
    parts: list["Figure"] = field(default_factory=list)     # who a pair or group is known to hold

    @property
    def mentions(self) -> list[dc.Mention]:
        return sorted(n for n in self.nodes if isinstance(n, dc.Mention))


@dataclass(frozen=True)
class Event:
    at: tuple[int, int]
    word: str
    lemma: str
    args: tuple[tuple[str, tuple[Figure, ...]], ...]        # (role, figures; several if coordinated)
    negated: bool
    voice: str
    mood: str                                       # an imperative asks for it and does not tell it
    quote_id: str | None

    @property
    def figures(self) -> set[Figure]:
        return {f for _, found in self.args for f in found}

    def relations(self) -> list["Relation"]:
        """Who does it, and to whom, for each pair. In the passive the subject undergoes it."""
        passive = self.voice == "passive"
        does, others = [], []
        for role, found in self.args:
            if role == ("obl:da" if passive else "subj"):
                does += found
            elif role != "attr":
                others += [("obj" if passive and role == "subj" else role, f) for f in found]
        return [Relation(a, verb_labels().get((self.lemma, _TARGETS.get(role, role))), role, b, self)
                for a in does for role, b in others if a is not b]


@dataclass(frozen=True)
class Relation:
    subj: Figure
    label: str | None                               # None: the verb table has none for this verb and role
    role: str
    obj: Figure
    event: Event


@dataclass(frozen=True)
class Speech:
    quote_id: str
    lines: tuple[int, int]
    speaker: Figure | None
    addressee: Figure | None
    source: dict[str, str]                          # role -> syntax | answer | correction


@dataclass(frozen=True)
class Presence:
    figure: Figure
    shown: tuple[int, ...]                          # verses that show it: narrated, speaking, pointed at
    mentioned: tuple[int, ...]                      # verses where only a quote refers to it


@dataclass(frozen=True)
class Doubt:
    """A position worth checking first against the commentaries."""
    coord: str
    line: int
    reason: str
    answer: str


# --- Assembly ----------------------------------------------------------------------------

class Assembly:
    def __init__(self, adapter: CantoAdapter, records: dict[str, dict],
                 corrections: Iterable[Correction] = ()):
        self.adapter, self.canto = adapter, adapter.canto
        self.questions = Questions(adapter)
        self.frame = self.questions.frame
        self.missing: list[str] = []                # questions without a stored answer
        self.stale: list[str] = []                  # answered, but the question reads differently now
        self.asked: list[tuple[Question, Reply]] = []
        for q in self.questions.ask():
            rec = records.get(q.id)
            if rec is None:
                self.missing.append(q.id)
                continue
            if rec["digest"] != q.digest:
                self.stale.append(q.id)
            reply = Reply(rec["answer"], rec["line"])
            if q.kind != "Identity" and reply.choice not in {o.node for o in q.options}:
                self.missing.append(q.id)           # the option is gone: as if never answered
                continue
            self.questions.answer(q, reply)
            self.asked.append((q, reply))
        self._categories = {m.canonical: m.category for m in adapter.entities}
        self._of: dict[Node, Figure | None] = {}    # every position, after corrections
        self._corrected: set[Node] = set()
        self.figures = self._build_figures()
        self._name_companies()
        for c in sorted(corrections, key=lambda c: c.kind != "figure"):
            self._correct(c)
        self._finish_figures()
        self.events = self._build_events()
        self.speeches = self._build_speeches()
        self.presence = self._build_presence()

    # --- Figures ---------------------------------------------------------------------

    def _line(self, node: Node) -> int:
        if isinstance(node, dc.Mention):
            return node.line
        rest = node.partition(":")[2]
        return self.adapter.quote_by_id[rest].span.start_line if rest in self.adapter.quote_by_id else 1

    def _build_figures(self) -> list[Figure]:
        frame, q = self.frame, self.questions
        found = []
        for root, nodes in frame.groups().items():
            mentions = {n for n in nodes if isinstance(n, dc.Mention)}
            if mentions & (q.clauses | q.anyone | frame.impersonal):
                self._of.update(dict.fromkeys(nodes))
                continue
            line = min(map(self._line, nodes))
            figure = Figure("", frame.names.get(root) or self._describe(root, nodes, line), line, "", nodes)
            self._of.update(dict.fromkeys(nodes, figure))
            found.append(figure)
        return found

    def _describe(self, root: Node, nodes: list[Node], line: int) -> str:
        mention = self.frame.shown(root, line)
        return self.frame.text(mention) if mention is not None else self.frame.describe(root, line)

    def _name_companies(self) -> None:
        """The travellers, and the speaker with the one spoken to, are named after those they hold.
        Companies of the same people are one figure."""
        for f in list(self.figures):
            roles = [n for n in f.nodes if isinstance(n, str)]
            both = next((n.partition(":")[2] for n in roles if n.startswith("both:")), None)
            other = next((n.partition(":")[2] for n in roles if n.startswith("with:")), None)
            if TRAVELLERS in roles:
                names = ["Dante", guide(self.adapter.canticle, self.adapter.number)]
            elif both is not None:
                names = [x.name for r in ("speaker", "addressee") if (x := self._of.get(f"{r}:{both}"))]
            elif other is not None and (x := self._of.get(f"addressee:{other}")):
                f.name = f"{x.name} e altri"
                continue
            else:
                continue
            people = dict.fromkeys(p for n in names for p in name_parts(n))
            f.name = " e ".join(sorted(people, key=lambda p: p != "Dante"))
            others = [x for x in self.figures if x is not f and len(name_parts(x.name)) > 1]
            name = same_name(f.name, [x.name for x in others])
            if twin := next((x for x in others if x.name == name), None):
                twin.nodes += f.nodes
                self._of.update(dict.fromkeys(f.nodes, twin))
                self.figures.remove(f)

    def _correct(self, c: Correction) -> None:
        node: Node = parse_mention(c.coord) if c.coord[0].isdigit() else c.coord
        if node not in self._of:
            raise ValueError(f"correction of {c.coord}: no such position")
        if isinstance(node, dc.Mention) and self.canto.line(node.line).tokens[node.token - 1] != c.word:
            raise ValueError(f"correction of {c.coord}: the word there is not «{c.word}»")
        old = self._of[node]
        nodes = [node] if c.kind == "position" or old is None else list(old.nodes)
        if c.answer in (ANYONE, CLAUSE):
            new = None
        elif c.answer.startswith("="):
            new = self._of[parse_mention(c.answer[1:]) if c.answer[1].isdigit() else c.answer[1:]]
        else:
            named = [f for f in self.figures if self.questions.is_proper(f.name)]
            name = same_name(c.answer, [f.name for f in named], self._categories)
            new = next((f for f in named if f.name == name), None)
            if new is None and c.kind == "figure" and old is not None:
                old.name = c.answer
                new = old
            elif new is None:
                new = Figure("", c.answer, self._line(node), "")
                self.figures.append(new)
        for n in nodes:
            if old is not None and old is not new:
                old.nodes.remove(n)
            if new is not None and n not in new.nodes:
                new.nodes.append(n)
            self._of[n] = new
        self._corrected.update(nodes)

    def _finish_figures(self) -> None:
        self.figures = [f for f in self.figures if any(     # no word stands for an unused option
            isinstance(n, dc.Mention) or n.startswith(("speaker:", "addressee:")) for n in f.nodes)]
        for f in self.figures:
            f.line = min(map(self._line, f.mentions or f.nodes))
            f.kind = self._kind(f)
        self.figures.sort(key=lambda f: (f.line, f.name))
        proper = {f.name: f for f in self.figures if self.questions.is_proper(f.name)}
        for f in self.figures:
            f.id = f.name if proper.get(f.name) is f else f"{f.name}@{f.line}"
        used: dict[str, int] = defaultdict(int)     # two of one description may start in one line
        for f in self.figures:
            used[f.id] += 1
            if used[f.id] > 1:
                f.id += f".{used[f.id]}"
        for f in self.figures:
            parts = name_parts(f.name) if proper.get(f.name) is f else []
            if len(parts) > 1:
                singles = [n for n in proper if len(name_parts(n)) == 1]
                self._add_parts(f, (proper.get(same_name(p, singles, singles)) for p in parts))
            for n in f.nodes:
                role, _, rest = n.partition(":") if isinstance(n, str) else ("", "", "")
                if role == "one":
                    self._add_parts(self._of.get(parse_mention(rest)), [f])
                elif role == "with":
                    self._add_parts(f, [self._of.get(f"addressee:{rest}")])

    @staticmethod
    def _add_parts(whole: Figure | None, parts: Iterable[Figure | None]) -> None:
        for p in parts:
            if whole is not None and p is not None and p is not whole and p not in whole.parts \
                    and whole not in p.parts:
                whole.parts.append(p)

    def _kind(self, f: Figure) -> str:
        category = self._categories.get(f.name)
        if category is not None:
            return _KINDS.get(category, "thing")
        slots = (self.frame.slots.get(n) for n in f.nodes if isinstance(n, dc.Mention))
        if any(isinstance(n, str) for n in f.nodes) or any(x is not None and x.quote_party for x in slots):
            return "person"                         # it speaks, is spoken to, or holds someone who does
        if self.questions.is_proper(f.name):
            return "person"
        nouns = [self.adapter.morph_idx[m.pos] for m in f.mentions if self.frame.is_noun(m)]
        kinds = {noun_kinds().get(r.lemma) or noun_kinds().get(r.lemma.split("+")[0])
                 or ("thing" if "noun" in r.pos else "either") for r in nouns}
        found = next((k for k in ("person", "creature", "either", "thing") if k in kinds), "either")
        return "" if found == "either" else found

    def figure(self, node: Node) -> Figure | None:
        """The figure of a position; None for a clause, anyone, or a position of no group."""
        return self._of.get(node)

    # --- Events ----------------------------------------------------------------------

    def _arg_mentions(self, item: SkelItem, arg: SkelArgItem) -> list[dc.Mention]:
        """The positions an argument binds, a relative pronoun through its antecedent."""
        if arg.is_implicit:
            return [dc.Mention(*item.coord, "subj")]
        pos = arg.head.line, arg.head.token
        if arg.antecedent is not None:
            return [dc.Mention(arg.antecedent.line, arg.antecedent.token)]
        fused = [x for x in self.adapter.case_items_at_pos.get(pos, ()) if "+" in x.pos]
        if fused:
            wanted = {"obj": "accusative", "iobj": "dative"}.get(arg.role)
            some = [x for x in fused if x.case == wanted] or (fused if len(fused) == 1 else [])
            return [slot_mention(x) for x in some[:1]]
        return [dc.Mention(*pos), *(dc.Mention(t.line, t.token) for t in arg.conjuncts)]

    def is_actor(self, f: Figure) -> bool:
        """A person or creature, or what may be one and is taken up by a pronoun or a subject."""
        return f.kind in ("person", "creature") or not f.kind and any(n in self.frame.slots for n in f.nodes)

    def _build_events(self) -> list[Event]:
        """Predicates that hold two figures or more."""
        out = []
        for item in self.adapter.skel_items:
            args = []
            for arg in item.args:
                found = [f for m in self._arg_mentions(item, arg) if (f := self._of.get(m)) and self.is_actor(f)]
                if found:
                    args.append((arg.role, tuple(dict.fromkeys(found))))
            event = Event(item.coord, item.word, item.lemma, tuple(args), item.negated, item.voice,
                          item.mood, item.enclosing_quote_id)
            if len(event.figures) > 1:
                out.append(event)
        return out

    # --- Speech and presence ---------------------------------------------------------

    def _build_speeches(self) -> list[Speech]:
        answered = {q.node for q, r in self.asked if q.kind in ("Speaker", "Addressee") and r.choice != NONE}
        out = []
        for qc in self.adapter.quote_contexts:
            qid, who, source = qc.span.quote_id, {}, {}
            for role in ("speaker", "addressee"):
                node = f"{role}:{qid}"
                settled = node in self._corrected or self.frame.is_settled(node)
                who[role] = self._of.get(node) if settled else None
                source[role] = ("correction" if node in self._corrected else "" if not settled
                                else "answer" if node in answered else "syntax")
            out.append(Speech(qid, (qc.span.start_line, qc.span.end_line), who["speaker"],
                              who["addressee"], source))
        return out

    def _build_presence(self) -> list[Presence]:
        """Who is on stage, by verse. Where a figure leaves is seldom said, so only the verses that
        show it are given. Parties of a quote within a quote are only told of."""
        shown: dict[Figure, set[int]] = defaultdict(set)
        told: dict[Figure, set[int]] = defaultdict(set)

        def add(place: dict[Figure, set[int]], f: Figure | None, lines: Iterable[int], seen=()) -> None:
            if f is None or f in seen or not self.is_actor(f):
                return
            place[f].update(lines)
            for p in f.parts:
                add(place, p, lines, (*seen, f))

        for f in self.figures:
            for m in f.mentions:
                if m in self.frame.similes:
                    continue
                here = (self.canto.enclosing_quote(m.pos) is None and f.name != _GOD
                        or self.adapter.is_pointed_at(m.pos))
                add(shown if here else told, f, [m.line])
        depth = {qc.span.quote_id: qc.depth for qc in self.adapter.quote_contexts}
        for s in self.speeches:
            for f in (s.speaker, s.addressee):
                add(told if depth[s.quote_id] else shown, f, range(s.lines[0], s.lines[1] + 1))
        return [Presence(f, tuple(sorted(shown[f])), tuple(sorted(told[f] - shown[f])))
                for f in self.figures if f in shown or f in told]

    # --- What to check first ---------------------------------------------------------

    def doubts(self) -> list[Doubt]:
        """Answers with a sign that something is off. A confident mistake leaves none, so a sample of
        the other positions has to be read as well. Corrected positions are left out."""
        out: list[Doubt] = []

        def add(node: Node, reason: str, answer: str) -> None:
            if node not in self._corrected:
                out.append(Doubt(str(node), self._line(node), reason, answer))

        last = {q.node: (q, r) for q, r in self.asked if q.kind != "Identity"}
        for node, (q, r) in last.items():
            f = self._of.get(node)
            if r.choice == NONE and (f is None or not self.questions.is_proper(f.name)):
                add(node, "no option fitted", f.name if f else "")
            option = next((o.text for o in q.options if o.node == r.choice), "")
            _, _, differs = option.partition(" [differs in ")
            if differs and set(differs.rstrip("]").split(", ")) & {"number", "gender"}:
                add(node, f"differs in {differs.rstrip(']')}", option.partition(" [")[0])
        for q, r in self.asked:
            if q.kind == "Identity" and fold_key(r.choice) in UNKNOWN_NAMES:
                add(q.node, "nobody known", r.choice)
        same: dict[str, list[Figure]] = defaultdict(list)
        for f in self.figures:
            if any(q.node in f.nodes for q, _ in self.asked if q.kind == "Identity"):
                same[fold_key(f.name)].append(f)
        for found in same.values():
            for f in found[1:]:
                add(f.nodes[0] if not f.mentions else f.mentions[0],
                    f"same description as line {found[0].line}", f.name)
        named = {fold_key(f.name): f for f in self.figures if self.questions.is_proper(f.name)}
        for f in self.figures:                      # *una lonza* (1:32) and the *Lonza* of 1:42
            for m in f.mentions if f.id not in self._categories else ():
                twin = named.get(fold_key(self.adapter.morph_idx[m.pos].lemma)) if self.frame.is_noun(m) else None
                if twin is not None and twin is not f:
                    add(m, f"may be {twin.id} of line {twin.line}", f.name)
        for conflict in self.frame.conflicts:
            out.append(Doubt("", 0, f"two names for one group ({conflict.why})", f"{conflict.a} / {conflict.b}"))
        return sorted(out, key=lambda d: (d.line, d.coord))


def assemble(adapter: CantoAdapter, answers: Path, corrections: Path | None = None) -> Assembly:
    """The assembly of one canto from its answer file and its corrections, if there are any."""
    path = corrections or corrections_path(adapter.canticle, adapter.number)
    return Assembly(adapter, load_answers(answers), load_corrections(path))

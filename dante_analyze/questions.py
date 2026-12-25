"""Stage 2 of the architecture: one judgement per model call, asked over a `Frame`.

`Questions.ask()` yields the questions of a canto in reading order. Each is built from what the
answers before it settled, so the caller must `answer()` one before taking the next. A question
left unanswered leaves its group open. One answered "not in this list" is put off: its group counts
as a figure of its own until the rest of the range is read, and is then asked about once more if
there is anything new to choose; the options refused before are offered with the new ones.

`QuestionAdapter` plugs this into `dante_corpus.harness.CorpusRunner`; `Session` carries the
conversation from question to question (experiment X2).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, TextIO

import dante_corpus as dc
from dante_corpus import quotes as dc_quotes
from dante_corpus.harness import CantoContext, UnitRunResult, UnitSpec, load_prompts

from ._paths import ROOT_DIR
from .corpus import load_scenes
from .corpus_adapter import CantoAdapter, CaseSlotItem, ProDropItem
from .frame import NARRATOR, TRAVELLERS, Frame, Node, parse_mention
from .labels import fold_key
from .tables import noun_kinds

PROMPTS = load_prompts(ROOT_DIR / "interpretations" / "QUESTIONS.md")
SCHEMA = "answers-v1"
CONTEXT, MARGIN = 9, 3
NONE, CLAUSE, ANYONE = "(none)", "(clause)", "(anyone)"
UNKNOWN_NAMES = frozenset({"unknown", "sconosciuto", "sconosciuta", "ignoto", "ignota"})

_FIXED_OPTIONS = {
    NONE: "the answer is not in this list",
    ANYONE: "anyone: no one in particular",
    CLAUSE: "no figure or thing: what a whole clause says, or nothing (impersonal)",
}
_ROLES = {"subj": "subject", "obj": "object", "iobj": "indirect object", "attr": "predicate"}
_NUMBER = {"sg.": "singular", "pl.": "plural"}
_GENDER = {"m.": "masculine", "f.": "feminine"}
_SINGLING = frozenset({"quello", "questo", "alcuno", "uno", "altro"})      # one out of several
_DEFINITE = frozenset({"il", "questo", "quello", "mio", "tuo", "suo", "nostro", "vostro", "loro"})
_PERSON = {"1": "1st person", "2": "2nd person", "3": "3rd person"}


@dataclass(frozen=True)
class Option:
    node: str                       # a mention, a role of `frame`, or a fixed option
    text: str
    members: tuple[str, ...] = ()   # the mentions the option stood for when it was offered


@dataclass(frozen=True)
class Question:
    id: str
    kind: str                       # Reference | We | You | Speaker | Addressee | Identity
    node: Node
    lines: tuple[int, int]          # verses shown
    at: tuple[int, int]             # verses the question is about
    options: tuple[Option, ...]
    values: dict[str, str]
    passage: str

    def prompt(self, passage: str | None = None) -> str:
        return PROMPTS[self.kind].format(
            passage=self.passage if passage is None else passage,
            options="\n".join(f"{letter(i)}. {o.text}" for i, o in enumerate(self.options)),
            **self.values)

    def heading(self) -> str:
        """The question alone, for the screen."""
        text = self.prompt(passage="").partition("Question: ")[2]
        question, _, rest = text.partition("\n\n")
        question = " ".join(question.split())
        if self.kind == "Identity":     # the words asked about follow as a list
            question += "\n" + rest.partition("\n\n")[0]
        return question

    def describe(self, choice: str) -> str:
        """An answer as the reader of the options sees it."""
        for index, option in enumerate(self.options):
            if option.node == choice:
                return f"{letter(index)}. {option.text}"
        return choice

    @property
    def digest(self) -> str:
        return hashlib.sha256((PROMPTS["System"] + "\n" + self.prompt()).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Reply:
    choice: str                     # node of the option, or the name given
    line: int


def letter(index: int) -> str:
    """A..Z, AA, AB..."""
    high, low = divmod(index, 26)
    return (chr(64 + high) if high else "") + chr(65 + low)


def _node(text: str) -> Node:
    return parse_mention(text) if text[0].isdigit() else text


_ARTICLE = re.compile(r"^(?:(?:il|lo|la|i|gli|le)\s+|l['’]\s*)", re.I)


def name_parts(name: str) -> list[str]:
    return [p for p in re.split(r"\s*,\s*|\s+ed?\s+", name.strip()) if p]


def _same_part(a: str, b: str) -> bool:
    """`Paolo` and `Paolo Malatesta`; a description must be the same word for word."""
    if fold_key(a) == fold_key(b):
        return True
    x, y = sorted((a.split(), b.split()), key=len)
    return x[0][:1].isupper() and [fold_key(w) for w in x] == [fold_key(w) for w in y[:len(x)]]


def same_name(name: str, known: Iterable[str], persons: Iterable[str] = ()) -> str:
    """The known name that `name` is another form of, else `name`.

    Two or more people may come in another order or with shorter names. A single name may be
    shorter or longer only for one of `persons`. If two known names fit, neither is taken."""
    known, persons = list(dict.fromkeys(known)), set(persons)
    if same := next((k for k in known if fold_key(k) == fold_key(name)), None):
        return same
    parts, fits = name_parts(name), []
    for k in known:
        others = name_parts(k)
        if len(parts) != len(others) or len(parts) == 1 and k not in persons:
            continue
        for p in parts:
            found = [o for o in others if _same_part(p, o)]
            if len(found) != 1:
                break
            others.remove(found[0])
        else:
            fits.append(k)
    return fits[0] if len(fits) == 1 else name


class Questions:
    def __init__(self, adapter: CantoAdapter, *, lines: tuple[int, int] | None = None,
                 readings: dict[tuple[int, int], str] | None = None):
        self.adapter = adapter
        self.canto = adapter.canto
        self.frame = Frame(adapter)
        last = self.canto.lines()[-1].no
        self.range = lines or (1, last)
        self.last = last
        self.readings = readings or {}
        self.clauses: set[dc.Mention] = set()
        self.anyone: set[dc.Mention] = set()
        self.contexts = {qc.span.quote_id: qc for qc in adapter.quote_contexts}
        self._first = {qid: self.canto.quote_tokens(qc.span)[0] for qid, qc in self.contexts.items()}
        self._replies: dict[str, Reply] = {}

    # --- Order -----------------------------------------------------------------------

    def _in_range(self, first: int, last: int) -> bool:
        return first <= self.range[1] and last >= self.range[0]

    def ask(self) -> Iterator[Question]:
        """Every open question, in reading order; the subject of an inquit comes before its quote."""
        items: dict[tuple, tuple[str, Node]] = {}
        for m in self.frame.slots:
            if self._in_range(m.line, m.line) and m not in self.frame.impersonal:
                items[(*m.pos, 3, m.part)] = "slot", m
        for qid, qc in self.contexts.items():
            if not self._in_range(qc.span.start_line, qc.span.end_line):
                continue
            first = self._first[qid]
            for m in self._inquit_slots(qc):
                items.pop((*m.pos, 3, m.part), None)
                items[(*min(first, m.pos), 0, *m.pos, m.part)] = "slot", m
            items[(*first, 1, qid)] = "speaker", f"speaker:{qid}"
            items[(*first, 2, qid)] = "addressee", f"addressee:{qid}"
        asked: set[Node] = set()
        put_off: list[tuple[Callable, Node, dict[str, tuple[str, ...]]]] = []
        for _, (kind, node) in sorted(items.items(), key=lambda x: x[0]):
            if node in asked or self.frame.is_settled(node):
                continue
            asked.add(node)
            build = {"slot": self._slot_question, "speaker": self._speech_question,
                     "addressee": self._speech_question}[kind]
            question = build(node, False)
            if question is None:
                continue
            yield question
            reply = self._replies.get(question.id)
            if reply and reply.choice == NONE:
                self.frame.decide(node)
                put_off.append((build, node, {o.node: o.members for o in question.options}))
        again: set[Node] = set()
        for build, node, shown in put_off:
            if self.frame.root(node) in again:      # one answer serves the whole group
                continue
            if question := build(node, True, shown):
                yield question
            again.add(self.frame.root(node))
        self.frame.join_parties()
        yield from self._identities()

    def _id(self, kind: str, node: Node) -> str:
        return f"ref:{node}" if kind == "slot" else str(node)

    def _inquit_slots(self, qc) -> list[dc.Mention]:
        found = []
        for x in qc.frame.elliptical_speakers:
            found += [dc.Mention(*x.speaker), *(dc.Mention(*p) for p in x.addressees)]
        for x in qc.frame.verbal_inquits:
            found += [dc.Mention(*p) if p != (0, 0) else dc.Mention(*x.predicate, "subj")
                      for p in x.subjects]
            found += [dc.Mention(*p) for p in x.addressees]
        return [m for m in found if m in self.frame.slots]

    # --- Answers ---------------------------------------------------------------------

    def answer(self, question: Question, reply: Reply) -> None:
        self._replies[question.id] = reply
        frame = self.frame
        if question.kind == "Identity":
            if fold_key(reply.choice) in UNKNOWN_NAMES:
                pass
            elif self.is_proper(reply.choice):
                persons = (m.canonical for m in self.adapter.entities if m.category == "PERSON")
                frame.name(question.node, same_name(reply.choice, frame.names.values(), persons))
            else:
                frame.name(question.node, reply.choice, merge=False)
        elif reply.choice == CLAUSE:
            self.clauses.add(question.node)
            frame.decide(question.node)
        elif reply.choice == ANYONE:
            self.anyone.add(question.node)
            frame.decide(question.node)
        elif reply.choice != NONE:
            frame.join(question.node, _node(reply.choice), question.id)

    def is_proper(self, name: str) -> bool:
        """Whether a name stands for one figure and not for a kind: every part is a figure of the
        corpus other than a group, or is written with capitals."""
        groups = {fold_key(m.canonical) for m in self.adapter.entities if m.category == "GROUP"}
        single = {fold_key(m.canonical) for m in self.adapter.entities} - groups
        for part in name_parts(name):
            words = _ARTICLE.sub("", part).split()
            if fold_key(part) in groups or fold_key(part) not in single and not (
                    words and words[0][:1].isupper() and words[-1][:1].isupper()):
                return False
        return True

    # --- Options ---------------------------------------------------------------------

    def _option(self, node: Node, near: int, note: str = "") -> tuple[tuple, Option]:
        frame = self.frame
        members = frame.members(node)
        mention = frame.shown(node, near)
        roles = sorted(n for n in members if isinstance(n, str))
        fixed = next((n for n in (NARRATOR, TRAVELLERS) if n in members), None)
        key = fixed or (mention if mention is not None else roles[0])
        order = (0,) if isinstance(key, str) else (1, *key)
        return order, Option(str(key), frame.describe(node, near) + note,
                             tuple(str(m) for m in frame.mentions(node)))

    def _options(self, found: dict[Node, str], near: int, *first: Option, extra: tuple[str, ...] = ()
                 ) -> tuple[Option, ...]:
        """Options in verse order, so that the right one has no fixed place."""
        ranked = sorted((self._option(node, near, note) for node, note in found.items()),
                        key=lambda x: x[0])
        given = {o.node for o in first}
        return (*first, *(o for _, o in ranked if o.node not in given),
                *(Option(k, _FIXED_OPTIONS[k]) for k in (*extra, NONE)))

    def _candidate_groups(self, mention: dc.Mention, wide: bool,
                          shown: dict[str, tuple[str, ...]],
                          skip: Callable[[dc.Mention], bool] = lambda m: False) -> dict[Node, str]:
        """Settled groups with a phrase near `mention`, each with the features no phrase of it
        shares. Wide: also the whole quote, and any figure met in the canto up to the end of the
        passage; nothing if every one was `shown` before and has not grown since."""
        frame = self.frame
        own = frame.root(mention)
        first, end = self._passage_lines(mention.line, mention.line)
        near = range(min(first, mention.line - 2 * CONTEXT) if wide else mention.line - CONTEXT,
                     self.last + 1)
        differs: dict[Node, set[str]] = {}
        for c in self.canto.candidates(mention, lines=mention.line if wide else CONTEXT):
            root = frame.root(c.mention)
            if root == own or skip(c.mention) or not frame.is_settled(root):
                continue
            if c.mention in frame.impersonal or set(frame.mentions(root)) & self.clauses:
                continue
            if c.mention.line not in near and not self._is_figure(root):
                continue
            wrong = {k for k, same in c.agreement.items() if same is False}
            differs[root] = differs[root] & wrong if root in differs else wrong
        for m in frame.slots if wide else ():       # a figure that only later verses bring in
            root = frame.root(m)
            if (mention.line <= m.line <= end and root != own and root not in differs and not skip(m)
                    and frame.is_settled(root)
                    and not set(frame.mentions(root)) & (self.clauses | frame.impersonal)):
                differs[root] = set()
        if wide and all(self._was_shown(root, shown) for root in differs):
            return {}
        return {root: f" [differs in {', '.join(sorted(x))}]" if x else ""
                for root, x in differs.items()}

    def _was_shown(self, node: Node, shown: dict[str, tuple[str, ...]]) -> bool:
        """Whether an earlier list had this group with all it holds now."""
        now = {str(m) for m in self.frame.mentions(node)}
        root = self.frame.root(node)
        return any(k not in _FIXED_OPTIONS and now <= set(members)
                   and root in (self.frame.root(_node(k)), self.frame.root(_node(k.removeprefix("one:"))))
                   for k, members in shown.items())

    def _is_figure(self, node: Node) -> bool:
        """Named, taken up by a pronoun, or a party of a quote."""
        members = self.frame.members(node)
        return self.frame.root(node) in self.frame.names or any(
            isinstance(m, str) or m in self.frame.slots for m in members)

    # --- Reference -------------------------------------------------------------------

    def _slot_question(self, mention: dc.Mention, wide: bool, shown={}) -> Question | None:
        frame = self.frame
        item = frame.slots[mention]
        person, number, gender = self._features(item)
        qid = item.enclosing_quote_id
        kind, first = "Reference", []
        if number == "pl." and person in ("1", "2"):
            kind = "We" if person == "1" else "You"
            if qid and person == "2" and frame.is_settled(f"addressee:{qid}") \
                    and frame.is_plural(f"addressee:{qid}"):
                frame.join(mention, f"addressee:{qid}", "you of the quote")
                return None
            first = self._plural_options(person, qid, mention.line)
        found = self._candidate_groups(mention, wide, shown)
        if wide and not found:
            return None
        if kind != "Reference":     # a noun never agrees in person with we or you
            found = dict.fromkeys(found, "")
        lines = self._passage_lines(mention.line, mention.line)
        options = self._options(found, mention.line, *first,
                                extra=() if kind != "Reference" else (ANYONE,) if number == "pl."
                                else (ANYONE, CLAUSE))
        if kind == "Reference" and number == "sg." and getattr(item, "lemma", "") in _SINGLING:
            options = self._singled(options)
        return self._question(
            self._id("slot", mention) + (":wide" if wide else ""), kind, mention, lines,
            (mention.line, mention.line), options,
            target=self._target(mention, item), line=mention.line, mark=mention.pos,
            syntax=self._syntax(mention, item, (person, number, gender)))

    def _singled(self, options: tuple[Option, ...]) -> tuple[Option, ...]:
        """*Quel dinanzi* is one of the two, not the two. A group gives one such member only,
        since the first and the other would be joined."""
        taken = {o.node for o in options} | set(self.frame.nodes())
        return tuple(
            Option(f"one:{o.node}", "one of " + o.text.partition(" [differs in ")[0], o.members)
            if o.node[0].isdigit() and self.frame.is_plural(_node(o.node)) and f"one:{o.node}" not in taken
            and not o.node.partition(":")[2] else o for o in options)

    def _plural_options(self, person: str, qid: str | None, near: int) -> list[Option]:
        frame = self.frame
        if qid is None:
            if person == "2":
                return []
            nodes = [TRAVELLERS, NARRATOR]
        elif person == "1":
            nodes = [f"both:{qid}", f"speaker:{qid}", TRAVELLERS]     # Virgilio speaks for Dante too
        else:
            nodes = [f"addressee:{qid}"]
            if frame.root(nodes[0]) != frame.root(NARRATOR):
                nodes.append(f"with:{qid}")
            nodes.append(TRAVELLERS)
        found = []
        for node in nodes:
            role, _, rest = node.partition(":")
            needs = {"both": ("speaker", "addressee"), "with": ("addressee",)}.get(role)
            if all(frame.is_settled(f"{r}:{rest}") for r in needs) if needs else (
                    node in (NARRATOR, TRAVELLERS) or frame.is_settled(node)):
                frame.add(node)
                found.append(Option(node, frame.describe(node, near),
                                    tuple(str(m) for m in frame.mentions(node))))
        if qid:     # those one of whom speaks or is spoken to, however far back they were named
            role, words = ("speaker", "the speaker") if person == "1" else ("addressee", "the one spoken to")
            own = frame.root(f"{role}:{qid}")
            ones = [n for n in frame.nodes() if isinstance(n, str) and n.startswith("one:")]
            for n in sorted(ones, key=lambda n: (frame.root(n) != own, parse_mention(n[4:]))):
                o = self._option(parse_mention(n[4:]), near)[1]
                who = words if frame.root(n) == own else self._speaker_of(n)
                if who and o.node not in {x.node for x in found}:
                    found.append(Option(o.node, f"{o.text}, of whom {who} is one", o.members))
        return found

    def _speaker_of(self, node: Node) -> str:
        """The party of an earlier quote, who may be the one of this quote under another name."""
        spans = sorted((self.contexts[n.partition(":")[2]].span.start_line,
                        self.contexts[n.partition(":")[2]].span.end_line)
                       for n in self.frame.members(node) if isinstance(n, str) and n.startswith("speaker:"))
        return "the speaker of lines {}–{}".format(*spans[-1]) if spans else ""

    @staticmethod
    def _features(item: CaseSlotItem | ProDropItem) -> tuple[str, str, str]:
        if isinstance(item, ProDropItem):
            parts = item.features.split()
            return (next((p for p in parts if p.isdigit()), ""),
                    next((p for p in parts if p.endswith(".")), ""), "")
        return item.person, item.number, item.gender

    def _word(self, mention: dc.Mention) -> str:
        return self.canto.line(mention.line).tokens[mention.token - 1]

    def _target(self, mention: dc.Mention, item) -> str:
        word = self._word(mention)
        if mention.part == "subj":
            return f"the unexpressed subject of «{word}»"
        return f"the pronoun «{item.lemma}» in «{word}»" if mention.part else f"«{word}»"

    def _syntax(self, mention: dc.Mention, item, features: tuple[str, str, str]) -> str:
        person, number, gender = features
        words = [x for x in (_PERSON.get(person), _GENDER.get(gender), _NUMBER.get(number)) if x]
        out = [f"Form: {', '.join(words)}."] if words else []
        if mention.part != "subj":
            uses = [] if mention.part else self.adapter.skel_uses.get(mention.pos, [])
            for role, pred in uses[:2]:
                name = _ROLES.get(role) or (f"complement with «{role[4:]}»" if role.startswith("obl:")
                                            else "complement")
                out.append(f"It is the {name} of «{pred.word}» ({pred.coord[0]}).")
        else:
            args = [f"{_ROLES.get(a.role, a.role)} «{a.head.np_text or a.head.word}» ({a.head.line})"
                    for a in self.adapter.skel_item_by_pos[mention.pos].args if not a.is_implicit]
            if args:
                out.append(f"With the same verb: {'; '.join(args)}.")
        others = [self._target(m, self.frame.slots[m]) + f" ({m.line})"
                  for m in self.frame.mentions(mention) if m != mention and m in self.frame.slots]
        if others:
            out.append("By the syntax it is the same as " + ", ".join(others[:5]) + ".")
        return "\n".join(out)

    # --- Speech ----------------------------------------------------------------------

    def _speech_question(self, node: str, wide: bool, shown={}) -> Question | None:
        frame = self.frame
        role, _, qid = node.partition(":")
        span = self.contexts[qid].span
        first = self._first[qid]
        inside = frozenset(self.canto.quote_tokens(span))
        called = set(self.contexts[qid].frame.vocatives) if role == "addressee" else set()
        found = {r: "" for r in self._candidate_groups(
            dc.Mention(*first), wide, shown, lambda m: m.pos in inside and m.pos not in called)}
        found.pop(frame.root(node), None)
        if wide and not found:
            return None
        earlier = [q for q in self.contexts if self._first[q] < first
                   and first not in self.canto.quote_tokens(self.contexts[q].span)]
        for n in (NARRATOR, *(f"{r}:{q}" for q in earlier[-1:] for r in ("speaker", "addressee"))):
            if frame.is_settled(n) and frame.root(n) != frame.root(node):
                found.setdefault(frame.root(n), "")
        speaker = frame.root(f"speaker:{qid}")
        extra: list[Option] = []
        if role == "addressee" and frame.is_settled(speaker):
            found.pop(speaker, None)
        options = list(self._options(found, span.start_line))
        alone = any(x.quote_party == role and self._features(x)[1] == "sg." for m in frame.mentions(node)
                    if (x := frame.slots.get(m)))   # an *io* or *tu* in the quote: not a whole group
        for i in range(len(options) - 2, -1, -1):  # one member of a group, after the whole group
            o = options[i]
            if (o.node[0].isdigit() and frame.is_plural(_node(o.node))
                    and f"one:{o.node}" not in {x.node for x in options}):
                options[i:i + 1] = ([] if alone else [o]) + [
                    Option(f"one:{o.node}", "one of " + o.text, o.members)]
        if role == "addressee" and frame.is_settled(speaker):
            extra = [Option(f"speaker:{qid}", "the speaker, talking to themselves",
                            tuple(str(m) for m in frame.mentions(speaker)))]
        options[-1:-1] = extra
        words = [self.canto.line(l).tokens[t - 1] for l, t in self.canto.quote_tokens(span)[:4]]
        lines = (max(1, span.start_line - CONTEXT), min(self.last, span.end_line + MARGIN))
        return self._question(
            node + (":wide" if wide else ""), role.capitalize(), node, lines,
            (span.start_line, span.end_line), tuple(options), target=f"«{' '.join(words)}…»",
            line=span.start_line, end=span.end_line)

    # --- Identity --------------------------------------------------------------------

    def _identities(self) -> Iterator[Question]:
        frame = self.frame
        wanted: dict[Node, dc.Mention] = {}
        nodes = [m for m in sorted(frame.slots) if self._in_range(m.line, m.line)]
        nodes += [f"{r}:{q}" for q, c in self.contexts.items() for r in ("speaker", "addressee")
                  if self._in_range(c.span.start_line, c.span.end_line)]
        nodes += [m for m in frame.phrases if self._in_range(m.line, m.line) and self._is_someone(m)]
        for node in nodes:
            root = frame.root(node)
            mentions = frame.mentions(node)
            fixed = [n for n in frame.members(node) if isinstance(n, str)
                     and (n in (NARRATOR, TRAVELLERS) or n.startswith(("both:", "with:")))]
            if (root in wanted or root in frame.names or fixed or not frame.is_settled(root)
                    or set(mentions) & (self.clauses | self.anyone | frame.impersonal)
                    or set(mentions) & frame.similes and not any(map(frame.is_noun, mentions))):
                continue
            own = [m for m in mentions if m in frame.slots or m in frame.phrases]
            wanted[root] = own[0] if own else node
        for node in wanted.values():
            if frame.root(node) in frame.names:
                continue
            yield self._identity_question(node)

    def _is_someone(self, m: dc.Mention) -> bool:
        """A definite person whom no pronoun takes up: *al mio segnor*, *quel che s'appiattò*."""
        frame, row = self.frame, self.adapter.morph_idx[m.pos]
        if m.part or not frame.is_noun(m) or m in frame.descriptions or frame.in_simile(m.pos):
            return False
        kids = {self.adapter.morph_idx[k.line, k.token].lemma for k in self.adapter.kids_idx.get(m.pos, ())}
        return "RELCL_HEAD" in row.note or noun_kinds().get(row.lemma) == "person" and bool(kids & _DEFINITE)

    def _identity_question(self, node: Node) -> Question:
        frame = self.frame
        rows = []
        for m in frame.mentions(node):
            if frame.phrases.get(m, ("",))[0] == "relative":
                continue
            text = f"«{frame.text(m)}»" if m in frame.phrases else f"the subject of «{self._word(m)}»"
            rows.append(f"- {text} ({m.line})")
        rows += [f"- {frame.describe(n, 1)}" for n in frame.members(node)
                 if isinstance(n, str) and n.startswith("one:")]
        rows += [f"- {'speaker of' if n.startswith('speaker') else 'spoken to in'} the quote that "
                 f"starts in line {self._line(n)}" for n in frame.members(node)
                 if isinstance(n, str) and n.startswith(("speaker:", "addressee:"))]
        names = sorted({m.canonical: m.start_line for m in reversed(self.adapter.entities)
                        if m.category in ("PERSON", "DEITY", "CREATURE", "GROUP")}.items(),
                       key=lambda x: (x[1], x[0]))
        lines = (1, self.last)
        at = self._line(node)
        return self._question(f"who:{node}", "Identity", node, lines, (at, at), (),
                              target="\n".join(rows[:12]), line=at,
                              names=", ".join(f"{n} ({line})" for n, line in names))

    def _line(self, node: Node) -> int:
        """The line of a mention, or where the quote of a role starts."""
        return node.line if isinstance(node, dc.Mention) else self._first[node.partition(":")[2]][0]

    # --- Prompt text -----------------------------------------------------------------

    def _passage_lines(self, first: int, last: int) -> tuple[int, int]:
        """Nine verses before, the sentence, and a quote whole with three verses around it."""
        start, end = first - CONTEXT, max(last + MARGIN, self.canto.enclosing_unit_range(first, last)[1])
        for span, depth in dc_quotes.walk_quotes(self.canto.quotes()):
            if depth == 0 and span.start_line <= last and span.end_line >= first:
                start, end = min(start, span.start_line - MARGIN), max(end, span.end_line + MARGIN)
        return max(1, start), min(self.last, end)

    def _question(self, qid: str, kind: str, node: Node, lines, at, options, *, target: str,
                  mark: tuple[int, int] | None = None, **values: Any) -> Question:
        verse = []
        for line in self.canto.lines()[lines[0] - 1:lines[1]]:
            text = line.text
            if mark and mark[0] == line.no:
                _, a, b = line.token_spans[mark[1] - 1]
                text = f"{text[:a]}[[{text[a:b]}]]{text[b:]}"
            verse.append(f"{line.no} {text}")
        title = f"{self.adapter.canticle.capitalize()}, canto {self.adapter.number}"
        passage = f"{title}, lines {lines[0]}–{lines[1]}:\n\n" + "\n".join(verse)
        reading = [body for (s, e), body in sorted(self.readings.items()) if s <= at[0] <= e]
        for g in self.adapter.glossary.foreign(*lines):
            if g.use == "own":
                passage += f"\n\nLine {g.line} is not in Italian: «{g.text}» means \"{g.gloss_en}\"."
        if reading:
            passage += "\n\nA prose reading of the scene, which may contain mistakes:\n\n" + reading[0]
        facts = "" if kind == "Identity" else self._facts(lines, at, node)
        return Question(qid, kind, node, lines, at, tuple(options),
                        {"target": target, "facts": facts, **{k: str(v) for k, v in values.items()}},
                        passage)

    def _facts(self, lines: tuple[int, int], at: tuple[int, int], node: Node) -> str:
        """What is settled in the verses shown: parties of quotes, and pronouns just before."""
        frame = self.frame
        rows = []
        for qid, qc in self.contexts.items():
            if qc.span.start_line > lines[1] or qc.span.end_line < lines[0]:
                continue
            for role, verb in (("speaker", "spoken by"), ("addressee", "spoken to")):
                if frame.is_settled(f"{role}:{qid}"):
                    who = frame.describe(f"{role}:{qid}", at[0])
                    if role == "speaker":
                        who = re.sub(r"^the speaker of lines [^,]+, (?=one of)", "", who)
                    rows.append(f"- the quote of lines {qc.span.start_line}–{qc.span.end_line} is {verb} {who}")
        groups: dict[Node, list[dc.Mention]] = {}
        for m in sorted(frame.slots):
            root = frame.root(m)
            if (at[0] - CONTEXT <= m.line <= at[0] and frame.is_settled(m) and m not in self.clauses
                    and m not in frame.impersonal and m not in frame.openers
                    and frame.slots[m].quote_party is None and root != frame.root(NARRATOR)):
                groups.setdefault(root, []).append(m)
        for root, mentions in groups.items():
            words = ", ".join(self._target(m, frame.slots[m]) + f" ({m.line})" for m in mentions)
            if frame.shown(root, at[0]) not in mentions:
                rows.append(f"- {words}: {frame.describe(root, at[0])}")
        return "Already settled:\n" + "\n".join(rows) + "\n\n" if rows else ""


# --- Reading replies --------------------------------------------------------------------

_LINE_RE = re.compile(r"^\W*line\W*\s*(\d+)", re.I | re.M)
_ANSWER_RE = re.compile(r"^\W*answer\W*?[:：]\W*(.+?)\W*$", re.I | re.M)


def parse_reply(text: str, question: Question) -> tuple[Reply | None, str]:
    answers, lines = _ANSWER_RE.findall(text), _LINE_RE.findall(text)
    if not answers or not lines:
        return None, 'Give one line "Answer: ..." and one line "Line: ...".'
    line = int(lines[-1])
    if not question.lines[0] <= line <= question.lines[1]:
        return None, f"Line {line} is not among the verses {question.lines[0]}–{question.lines[1]}."
    if question.kind == "Identity":
        return Reply(answers[-1].strip(), line), ""
    found = re.match(r"([A-Za-z]{1,2})(?![A-Za-zÀ-ÿ])", answers[-1])
    letters = {letter(i): o.node for i, o in enumerate(question.options)}
    if not found or found[1].upper() not in letters:
        return None, f"The answer must be one letter from A to {letter(len(question.options) - 1)}."
    return Reply(letters[found[1].upper()], line), ""


# --- Files -----------------------------------------------------------------------------

def answers_path(root: Path, canticle: str, canto: int) -> Path:
    return Path(root) / canticle / f"{canto:02}.jsonl"


def load_answers(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    if not rows or rows[0].get("schema") != SCHEMA:
        raise ValueError(f"{path} is not an {SCHEMA} file")
    return {r["id"]: r for r in rows[1:]}


def record(question: Question, reply: Reply) -> dict:
    return {"id": question.id, "kind": question.kind, "at": list(question.at),
            "options": [{"node": o.node, "text": o.text, "members": list(o.members)}
                        for o in question.options],
            "answer": reply.choice, "line": reply.line, "digest": question.digest}


# --- Harness ---------------------------------------------------------------------------

@dataclass
class _State:
    questions: Questions
    path: Path
    records: list[dict] = field(default_factory=list)
    hashes: dict = field(default_factory=dict)      # of the corpus as it was read at the start


class QuestionAdapter:
    """`LayerAdapter` over a stream of questions that grows from the answers."""

    name = "questions"

    def __init__(self, root: Path, *, lines: tuple[int, int] | None = None,
                 readings: Callable[[str, int], dict[tuple[int, int], str]] | None = None,
                 session: "Session | None" = None, screen: TextIO | None = None):
        self.root, self.lines, self.readings, self.session = Path(root), lines, readings, session
        self.screen = screen            # where each question and its answer are announced

    def system_prompt(self) -> str:
        return PROMPTS["System"]

    def prompt_digest(self) -> str:
        return PROMPTS.digest()

    def load_canto(self, canticle: str, canto: int, *, force: bool = False) -> CantoContext:
        _, scenes = load_scenes(canticle, canto)
        questions = Questions(
            CantoAdapter(canticle, canto, scenes), lines=self.lines,
            readings=self.readings(canticle, canto) if self.readings else None)
        path = answers_path(self.root, canticle, canto)
        stored = {} if force else load_answers(path)
        state = _State(questions, path, hashes=questions.canto.hashes())
        ctx = CantoContext(canticle, canto, list(range(questions.range[0], questions.range[1] + 1)),
                           [], state=state)
        if self.session:
            self.session.clear()

        def units() -> Iterator[UnitSpec]:
            for q in questions.ask():
                unit = UnitSpec(canticle, canto, *q.at, payload=q, unit_id=f"{canticle}:{canto}:{q.id}")
                old = stored.get(q.id)
                if old and old["digest"] == q.digest:
                    reply = Reply(old["answer"], old["line"])
                    questions.answer(q, reply)
                    state.records.append(old)
                    ctx.settled_units.add(unit.unit_id)
                    if self.session:
                        self.session.add(q, reply)
                else:
                    self._announce(f"\n=== {canticle} {canto}:{q.at[0]} [{q.kind}{', asked again' if q.id.endswith(':wide') else ''}] "
                                   f"{questions.canto.line(q.at[0]).text}\n{q.heading()}\n")
                yield unit

        ctx.units = units()  # type: ignore[assignment]  # a stream: the next depends on the last
        return ctx

    def _announce(self, text: str) -> None:
        if self.screen:
            print(text, file=self.screen, flush=True)

    def build_user_prompt(self, unit: UnitSpec, current: Any | None, feedback: str | None) -> str:
        q: Question = unit.payload
        text = self.session.prompt(q) if self.session else q.prompt()
        return f"{text}\n\n{feedback}" if feedback else text

    def parse(self, text: str, unit: UnitSpec) -> tuple[Reply | None, str]:
        return parse_reply(text, unit.payload)

    def validate(self, value: Reply, unit: UnitSpec) -> tuple[list, list]:
        return [], []

    def summarize_value(self, value: Reply) -> str:
        return value.choice

    def save_unit(self, ctx: CantoContext, unit: UnitSpec, result: UnitRunResult) -> None:
        if result.value is None:
            return
        state: _State = ctx.state
        q: Question = unit.payload
        state.questions.answer(q, result.value)
        self._announce(f"=> {q.describe(result.value.choice)} (deciding line {result.value.line})")
        state.records.append(record(q, result.value))
        if self.session:
            self.session.add(q, result.value)
        state.path.parent.mkdir(parents=True, exist_ok=True)
        rows = [{"schema": SCHEMA, "canticle": ctx.canticle, "canto": ctx.canto,
                 "lines": list(state.questions.range), "corpus_hashes": state.hashes},
                *state.records]
        temp = state.path.with_suffix(".tmp")
        temp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        temp.replace(state.path)


class Session:
    """One conversation for a canto: earlier questions and accepted answers precede each call.

    Verses already shown are not repeated. Replies that were rejected stay out of the history."""

    def __init__(self, generate: Callable[[list[dict]], str] | None = None):
        self.generate = generate
        self.clear()

    def clear(self) -> None:
        self.history: list[dict] = []
        self.lines: set[int] = set()
        self.readings: set[str] = set()

    def prompt(self, q: Question) -> str:
        if q.passage.partition("A prose reading of the scene")[2] in self.readings \
                and set(range(q.lines[0], q.lines[1] + 1)) <= self.lines:
            return q.prompt(f"(Lines {q.lines[0]}–{q.lines[1]} are shown above.)")
        return q.prompt()

    def add(self, q: Question, reply: Reply) -> None:
        letters = {o.node: letter(i) for i, o in enumerate(q.options)}
        self.history += [
            {"role": "user", "content": self.prompt(q)},
            {"role": "assistant", "content": f"Answer: {letters.get(reply.choice, reply.choice)}\n"
                                             f"Line: {reply.line}"}]
        self.lines |= set(range(q.lines[0], q.lines[1] + 1))
        self.readings.add(q.passage.partition("A prose reading of the scene")[2])

    def __call__(self, messages: list[dict]) -> str:
        system, *rest = messages
        return self.generate([system, *self.history, *rest])

    def reset(self) -> None:
        """The conversation outlives the harness's reset between questions."""

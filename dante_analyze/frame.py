"""Stage 1 of the architecture: what syntax and earlier answers settle about who is meant.

A `Frame` joins the mentions of a canto into **groups** that refer to the same thing. It starts
from the corpus (named entities, link rules, inquits, the narrator's *io*) and grows with each
answer. It is rebuilt on every run and never stored.

Besides `dc.Mention`, a group may hold a **role**, a string that stands for a figure no single
word names: `narrator`, `travellers`, `speaker:5:88`, `addressee:5:88`, `both:5:88` (speaker and
addressee), `one:80.5` (one member of the group of 80.5), `with:5:88` (the addressee and others).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable, Union

import dante_corpus as dc
from dante_corpus import quotes as dc_quotes

from .corpus_adapter import NON_PERSON_REF, CantoAdapter, CaseSlotItem, ProDropItem

Node = Union[dc.Mention, str]
Slot = Union[CaseSlotItem, ProDropItem]

NARRATOR, TRAVELLERS = "narrator", "travellers"

# With a relative clause these still point back; other pronouns (*color che*) introduce a figure.
_PERSONAL_LEMMAS = frozenset({"egli", "ello", "ella", "elli", "esso", "essa", "lui", "lei", "loro",
                              "lo", "la", "li", "le", "gli", "si", "sé"})
_MAX_WORDS = 9
_OPENING = 4                    # words within which a call opens a quote


@dataclass(frozen=True)
class Conflict:
    """Two groups with different names that a link or an answer wanted to join."""
    a: str
    b: str
    why: str


def slot_mention(item: Slot) -> dc.Mention:
    if isinstance(item, ProDropItem):
        return dc.Mention(*item.coord, "subj")
    line, token, idx = item.coord
    return dc.Mention(line, token, str(idx) if "+" in item.pos else "")


def parse_mention(text: str) -> dc.Mention:
    place, _, part = text.partition(":")
    line, token = place.split(".")
    return dc.Mention(int(line), int(token), part)


class Frame:
    def __init__(self, adapter: CantoAdapter):
        self.adapter = adapter
        self.canto = adapter.canto
        self.conflicts: list[Conflict] = []
        self.names: dict[Node, str] = {}        # root -> corpus canonical or identity answer
        self._parent: dict[Node, Node] = {}
        self._decided: set[Node] = set()        # roots an answer settled without a phrase

        last = self.canto.lines()[-1]
        everything = self.canto.candidates(
            dc.Mention(last.no, len(last.tokens), "~"), lines=last.no)
        self.phrases = {c.mention: (c.kind, c.text) for c in everything}
        self.slots: dict[dc.Mention, Slot] = {
            slot_mention(x): x
            for x in (*adapter.case_item_by_coord.values(), *adapter.pro_drop_by_coord.values())}
        self.impersonal = {m for m, x in self.slots.items() if x.pre_ref == NON_PERSON_REF}
        heads = set(adapter.relative_antecedent.values())
        self.openers = {
            m for m, x in self.slots.items()
            if isinstance(x, CaseSlotItem) and not m.part and x.person not in ("1", "2")
            and (x.lemma == "chi" or x.lemma not in _PERSONAL_LEMMAS and m.pos in heads)}

        self.similes = {m for m in self.openers if self.in_simile(m.pos)}

        self.name(NARRATOR, "Dante")
        for pos, entity in adapter.entity_head_ref.items():
            mention = dc.Mention(*pos)
            if mention in self.phrases:
                self.name(mention, entity.canonical)
        self.descriptions = set()               # predicate nouns: they describe, not point out
        for link in self.canto.links():
            self.join(link.source, link.target, link.rule)
            if link.rule == "predicate noun":
                self.descriptions.add(link.source)
        for m, x in self.slots.items():
            if x.pre_ref == "Dante" and x.enclosing_quote_id is None:
                self.join(m, NARRATOR, "narrator")
            elif x.quote_party:
                self.join(m, f"{x.quote_party}:{x.enclosing_quote_id}", "party of the quote")
        self._join_quotes()

    def in_simile(self, pos: tuple[int, int]) -> bool:
        """*come colui che*, *qual è quei che*: someone a figure is compared with."""
        dep, morph = self.adapter.dep_idx, self.adapter.morph_idx
        if any(k.deprel == "case" and morph[k.line, k.token].lemma in ("come", "quasi")
               for k in self.adapter.kids_idx.get(pos, ())):
            return True
        head = dep[pos].head_line, dep[pos].head_token
        return (dep[pos].deprel == "nsubj" and head in morph and morph[head].lemma == "quale"
                and dep[head].deprel != "ccomp")        # *Pensa qual fu colui che*: a question

    # --- Groups ----------------------------------------------------------------------

    def root(self, node: Node) -> Node:
        while (parent := self._parent.get(node, node)) != node:
            node = parent
        return node

    def add(self, node: Node) -> Node:
        """The root of a node, which gets a group of its own if it has none."""
        root = self.root(node)
        self._parent.setdefault(root, root)
        return root

    def name(self, node: Node, name: str, *, merge: bool = True) -> bool:
        """Name a group. Groups of one name are one group, unless the name only describes
        (*i peccatori carnali* are all the lustful, or those in one flock)."""
        root = self.add(node)
        if self.names.get(root, name) != name:
            self.conflicts.append(Conflict(self.names[root], name, "name"))
            return False
        self.names[root] = name
        if not merge:
            return True
        twin = next((r for r, n in self.names.items() if n == name and r != root), None)
        return twin is None or self.join(twin, root, "same name")

    def join(self, a: Node, b: Node, why: str) -> bool:
        """Make two groups one. Refused if the corpus or an answer names them differently."""
        a, b = self.add(a), self.add(b)
        if a == b:
            return True
        if a in self.names and b in self.names and self.names[a] != self.names[b]:
            self.conflicts.append(Conflict(self.names[a], self.names[b], why))
            return False
        self._parent[a] = b
        if a in self.names:
            self.names[b] = self.names.pop(a)
        if a in self._decided:
            self._decided.discard(a)
            self._decided.add(b)
        return True

    def decide(self, node: Node) -> None:
        """An answer found no phrase for this group, so it is a figure of its own."""
        self._decided.add(self.add(node))

    def groups(self) -> dict[Node, list[Node]]:
        found: dict[Node, list[Node]] = defaultdict(list)
        for node in self._parent:
            found[self.root(node)].append(node)
        return found

    def nodes(self) -> list[Node]:
        return list(self._parent)

    def members(self, node: Node) -> list[Node]:
        root = self.root(node)
        return [n for n in self._parent if self.root(n) == root] or [node]

    def mentions(self, node: Node) -> list[dc.Mention]:
        return sorted(n for n in self.members(node) if isinstance(n, dc.Mention))

    def is_settled(self, node: Node) -> bool:
        """Whether the group has something to be called by: a name, a noun phrase, a pronoun
        that introduces its own figure, a fixed role, or an answer."""
        root = self.root(node)
        if root in self.names or root in self._decided:
            return True
        return any(
            n.startswith(("both:", "one:", "with:")) or n == TRAVELLERS if isinstance(n, str)
            else n in self.openers or self.is_noun(n) and n not in self.descriptions
            for n in self.members(root))

    def is_noun(self, mention: dc.Mention) -> bool:
        return self.phrases.get(mention, ("",))[0] == "noun"

    # --- Quotes ----------------------------------------------------------------------

    def _join_quotes(self) -> None:
        """Speaker and addressee where the reporting clause or a call states them."""
        contexts = self.adapter.quote_contexts
        for qc in contexts:
            qid = qc.span.quote_id
            for role in ("speaker", "addressee"):
                self.add(f"{role}:{qid}")
            frame = qc.frame
            for subject, addressees in (
                    *((x.speaker, x.addressees) for x in frame.elliptical_speakers),
                    *((s if s != (0, 0) else (*x.predicate, "subj"), x.addressees)
                      for x in frame.verbal_inquits for s in x.subjects)):
                self._join_role(f"speaker:{qid}", dc.Mention(*subject))
                for pos in addressees:
                    self._join_role(f"addressee:{qid}", self._addressee_mention(pos))
        for qc in contexts:
            for other in self._same_speech(qc):
                for role in ("speaker", "addressee"):
                    self.join(f"{role}:{qc.span.quote_id}", f"{role}:{other}", "resumed quote")
        for qc in contexts:
            self._join_vocative(qc)

    def _join_role(self, role: str, mention: dc.Mention) -> None:
        if mention in self.slots or mention in self.phrases:
            self.join(mention, role, "inquit")

    def _addressee_mention(self, pos: tuple[int, int]) -> dc.Mention:
        """The pronoun fused into the word at `pos` (*Rispuosemi*), or the word itself."""
        for item in self.adapter.case_items_at_pos.get(pos, ()):
            if "+" in item.pos and item.case in ("dative", "accusative"):
                return slot_mention(item)
        return dc.Mention(*pos)

    def _same_speech(self, qc) -> Iterable[str]:
        """Sibling quotes that syntax ties to one without an inquit of its own."""
        if qc.frame.verbal_inquits or qc.frame.elliptical_speakers:
            return
        if qc.resumes_quote_id:
            yield qc.resumes_quote_id
            return
        dep = self.adapter.dep_idx
        for pos in dc_quotes.quote_tokens(self.canto, qc.span, own=True):
            head = dep[pos].head_line, dep[pos].head_token
            target = self.canto.enclosing_quote(head) if head in dep else None
            other = target and self.adapter.quote_by_id[target.quote_id]
            if other and other is not qc and other.parent_quote_id == qc.parent_quote_id:
                yield target.quote_id
                return

    def _join_vocative(self, qc) -> None:
        """The one figure a quote calls upon, when the reporting clause names no addressee."""
        role = f"addressee:{qc.span.quote_id}"
        party = {m for m, x in self.slots.items() if x.quote_party}
        if self.is_settled(role) or set(self.mentions(role)) - party - self.descriptions:
            return
        places = {m.canonical for m in self.adapter.entities if m.category == "PLACE"}
        called = {self.root(m) for p in qc.frame.vocatives
                  if self.is_noun(m := dc.Mention(*p))
                  and self.adapter.morph_idx[p].pos in ("noun", "proper noun")}
        if len(called) == 1 and self.names.get(next(iter(called))) not in places:
            self.join(next(iter(called)), role, "vocative")

    def join_parties(self) -> None:
        """Once the parties of the quotes are known: *Chi fosti* is the one spoken to, and so are the
        words that open a quote and call upon as many as it is spoken to (*O anime che giunte*).
        Joined earlier, they would answer for a party who is still to be found."""
        for m, x in self.slots.items():
            if isinstance(x, CaseSlotItem) and x.lemma == "chi" and x.enclosing_quote_id:
                role = {"1": "speaker", "2": "addressee"}.get(self._copula_person(m.pos))
                if role and self.is_settled(party := f"{role}:{x.enclosing_quote_id}"):
                    self._join_unnamed(m, party, "who are you")
        for qc in self.adapter.quote_contexts:
            role = f"addressee:{qc.span.quote_id}"
            opening = self.canto.quote_tokens(qc.span)[:_OPENING]
            for m in (dc.Mention(*p) for p in qc.frame.vocatives if p in opening):
                if (self.is_noun(m) and self.is_settled(role)
                        and self.adapter.morph_idx[m.pos].pos in ("noun", "proper noun")
                        and self.is_plural(m) == self.is_plural(role)):
                    self._join_unnamed(m, role, "vocative")

    def _copula_person(self, pos: tuple[int, int]) -> str:
        """The person of the *essere* that *chi* is the subject or the predicate of."""
        dep, morph = self.adapter.dep_idx, self.adapter.morph_idx
        near = [(k.line, k.token) for k in self.adapter.kids_idx.get(pos, ()) if k.deprel == "cop"]
        if dep[pos].deprel == "nsubj":
            near.append((dep[pos].head_line, dep[pos].head_token))
        return next((morph[p].person for p in near if p in morph and morph[p].lemma == "essere"), "")

    def _join_unnamed(self, mention: dc.Mention, party: str, why: str) -> None:
        names = {self.names.get(self.root(n)) for n in (mention, party)} - {None}
        if len(names) < 2:
            self.join(mention, party, why)

    # --- What a group is called --------------------------------------------------------

    def is_plural(self, node: Node) -> bool:
        """Whether the group is shown as more than one: by its noun phrases if it has any."""
        found = self.mentions(node)
        nouns = [m for m in found if self.is_noun(m)]
        numbers = [self.adapter.morph_idx[m.pos].number for m in nouns or found if not m.part]
        numbers += [] if nouns else [
            "pl." for m in found if isinstance(x := self.slots.get(m), ProDropItem) and "pl." in x.features]
        return "pl." in numbers

    def text(self, mention: dc.Mention) -> str:
        words = self.phrases.get(mention, ("", ""))[1].split()
        if not words:
            words = [self.canto.line(mention.line).tokens[mention.token - 1]]
        return " ".join(words[:_MAX_WORDS]) + ("…" if len(words) > _MAX_WORDS else "")

    def shown(self, node: Node, near: int) -> dc.Mention | None:
        """The mention a group is shown by: its noun phrase nearest before line `near`, else a
        pronoun that introduces it, else its first pronoun."""
        found = self.mentions(node)
        for kind in (lambda m: self.is_noun(m) and m not in self.descriptions,
                     lambda m: m in self.openers,
                     lambda m: m.part != "subj" and m in self.phrases,
                     lambda m: True):
            if some := [m for m in found if kind(m)]:
                return min(some, key=lambda m: (m.line > near, abs(near - m.line), m))
        return None

    def describe(self, node: Node, near: int, *, seen: frozenset = frozenset()) -> str:
        """`«famoso saggio» (89) = Virgilio`"""
        root = self.root(node)
        members = self.members(root)
        if NARRATOR in members:
            return "Dante, who tells the story"
        if TRAVELLERS in members:
            return "Dante and his guide, the two travellers"
        mention = self.shown(root, near)
        noun = mention is not None and self.is_noun(mention)
        name = f" = {self.names[root]}" if root in self.names else ""
        if noun or mention in self.openers:
            return f"«{self.text(mention)}» ({mention.line}){name}"
        for n in members:
            if isinstance(n, str) and root not in seen:
                role, _, rest = n.partition(":")
                again = seen | {root}
                if role == "one":
                    text = "one of " + self.describe(parse_mention(rest), near, seen=again) + name
                    spans = [self.adapter.quote_by_id[x.partition(":")[2]].span for x in members
                             if isinstance(x, str) and x.startswith("speaker:")]
                    if not spans:
                        return text
                    span = min(spans, key=lambda s: (not s.start_line <= near <= s.end_line, s.start_line))
                    return f"the speaker of lines {span.start_line}–{span.end_line}, {text}"
                if role == "with":
                    return self.describe(f"addressee:{rest}", near, seen=again) + ", and those with them"
                if role == "both":
                    return (self.describe(f"speaker:{rest}", near, seen=again) + ", together with "
                            + self.describe(f"addressee:{rest}", near, seen=again))
        if mention is not None and not mention.part:
            return f"«{self.text(mention)}» ({mention.line}){name}"
        if mention is not None:
            word = self.canto.line(mention.line).tokens[mention.token - 1]
            return f"the subject of «{word}» ({mention.line}){name}"
        role, _, rest = str(root).partition(":")
        line = self.adapter.quote_by_id[rest].span.start_line
        return name[3:] or {"speaker": f"the speaker of the quote that starts in line {line}",
                            "addressee": f"the one spoken to in the quote that starts in line {line}",
                            }.get(role, str(root))

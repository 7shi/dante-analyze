"""One canto of `dante-corpus`, indexed by position, with what the assembly asks beyond coreference."""
from __future__ import annotations

from functools import cached_property

import dante_corpus as dc
from dante_corpus.coref.index import CantoIndex
from dante_corpus.coref.tables import noun_kinds

Pos = tuple[int, int]

# Words that show a thing to the listener, and verbs that tell them to look at it.
POINTING_LEMMAS = frozenset({"questo", "esto", "cotesto", "costui", "costei", "costoro", "ecco"})
LOOKING_LEMMAS = frozenset({"vedere", "guardare", "mirare"})
THAT_LEMMAS = frozenset({"quello", "quegli", "colui", "colei", "coloro"})
HERE_LEMMAS = frozenset({"qui", "quici", "qua", "quaentro"})
NAMING_LEMMAS = frozenset({"essere", "chiamare"})
_ACTING = frozenset({"PERSON", "DEITY", "GROUP", "CREATURE"})


class CantoAdapter(CantoIndex):
    def __init__(self, canticle: str, number: int):
        super().__init__(canticle, number)
        self.entity_head_at: dict[tuple[int, int], tuple[int, int]] = {
            (m.start_line, m.start_token): pos for pos, m in self.entity_head_ref.items()
        }

    @cached_property
    def category(self) -> dict[str, str]:
        """Canonical name -> category of the entity."""
        return {m.canonical: m.category for m in self.entities}

    def acts(self, figure: dc.Figure) -> bool:
        """Whether the figure is somebody, not a place or a thing."""
        if figure.id in ("narrator", "travellers") or figure.speaks or figure.addressed:
            return True
        if figure.name:
            return self.category.get(figure.name, "PERSON") in _ACTING
        return any(noun_kinds().get(self.morph_idx[m.pos].lemma.split("+")[0]) in ("person", "creature")
                   for m in figure.mentions)

    def is_pointed_at(self, pos: Pos) -> bool:
        """Whether the words at `pos` single out something in view: shown with *questo* / *cotesto* / *costui* / *ecco*, named
        by "that one is ...", or the object of a present-tense "see!" / "look!" ("Vedi la bestia per cu' io mi volsi").
        *Costui* for someone already spoken of does not point (*Par.* 6:79)."""
        pos = self.entity_head_at.get(pos, pos)
        lemma = self._lemma
        this_one = lemma(pos) in POINTING_LEMMAS or any(
            lemma((k.line, k.token)) in POINTING_LEMMAS for k in self.kids_idx.get(pos, ()))
        if this_one and not self._named_before(pos):
            return True
        for kid in self.kids_idx.get(pos, ()):
            word = lemma((kid.line, kid.token))
            if word == "quello" and kid.deprel.startswith("nsubj"):
                return True
            if kid.deprel == "acl:relcl" and self._tells_to_look((kid.line, kid.token)):     # *tutti li altri che tu vedi qui*
                return True
        dep = self.dep_idx[pos]
        head = (dep.head_line, dep.head_token)
        if head not in self.morph_idx:
            return False
        if lemma(head) == "ecco":
            return True
        return dep.deprel.split(":")[0] in ("obj", "obl") and self._tells_to_look(head)

    def _tells_to_look(self, pos: Pos) -> bool:
        verb = self.morph_idx[pos]
        return (self._lemma(pos) in LOOKING_LEMMAS and verb.person == "2" and verb.tense == "present"
                and verb.mood in ("indicative", "imperative"))

    def _lemma(self, pos: Pos) -> str:
        return self.morph_idx[pos].lemma.split("+")[0]

    def _named_before(self, pos: Pos) -> bool:
        """Whether the figure at `pos` was spoken of before: in the same quote, or in any if it is nowhere but in talk."""
        figure = next((f for f in self.canto.figures() if any(m.pos == pos for m in f.mentions)), None)
        if figure is None:
            return False
        quote = {m.pos: self.canto.enclosing_quote(m.pos) for m in figure.mentions}
        met = bool(figure.speaks) or None in quote.values()
        return any(p < pos and q is not None and (q == quote[pos] or not met) for p, q in quote.items())

    @cached_property
    def in_view(self) -> frozenset[Pos]:
        """The words by which a speaker names or places what the listener sees: both sides of *quell' altro ... è Opizzo da
        Esti*, *Colui che ... Rodolfo ... fu*, and the subjects of *Ugo ... è qui*, each with what *e* joins to it."""
        found: set[Pos] = set()
        for pos in self.dep_idx:
            if self.canto.enclosing_quote(pos) is None:
                continue
            kids = self.kids_idx.get(pos, ())
            subjects = [(k.line, k.token) for k in kids if k.deprel.startswith("nsubj")]
            lemmas = {(k.deprel.split(":")[0], self._lemma((k.line, k.token))) for k in kids}
            if any(("det", w) in lemmas for w in ("quale", "che")):         # *ma qual Gherardo è quel che ...*
                continue
            tenses = {self.morph_idx[p].tense for p in [pos, *((k.line, k.token) for k in kids if k.deprel in ("cop", "aux"))]}
            dep = self.dep_idx[pos]                                         # *Forse tu credi che qui sia ...*
            supposed = dep.deprel in ("ccomp", "advcl") and (
                self.canto.enclosing_quote((dep.head_line, dep.head_token)) == self.canto.enclosing_quote(pos))
            if any(("advmod", w) in lemmas for w in HERE_LEMMAS) and tenses <= {"present", ""} and not supposed:
                found.update(p for s in subjects for p in self._joined(s))
            named = [pos, *((k.line, k.token) for k in kids if k.deprel.split(":")[0] in ("obj", "xcomp", "nsubj"))]
            if any(map(self._is_that_one, [*subjects, *named])) and (
                    any(k.deprel == "cop" for k in kids) or self._lemma(pos) in NAMING_LEMMAS):
                names = [p for p in named if p in self.entity_head_ref]
                if names:
                    found.update([*names, *subjects])
        return frozenset(found)

    def _joined(self, pos: Pos) -> list[Pos]:
        return [pos, *(p for k in self.kids_idx.get(pos, ()) if k.deprel == "conj" for p in self._joined((k.line, k.token)))]

    def _is_that_one(self, pos: Pos) -> bool:
        words = [pos, *((k.line, k.token) for k in self.kids_idx.get(pos, ()) if k.deprel.startswith("det"))]
        return any(self._lemma(p) in THAT_LEMMAS for p in words) or self._lemma(pos) == "altro"

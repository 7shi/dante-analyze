"""One canto of `dante-corpus`, indexed by position, with what the assembly asks beyond coreference."""
from __future__ import annotations

from dante_corpus.coref.index import CantoIndex

# Words that show a thing to the listener, and verbs that tell them to look at it.
POINTING_LEMMAS = frozenset({"questo", "esto", "cotesto", "costui", "costei", "costoro", "ecco"})
LOOKING_LEMMAS = frozenset({"vedere", "guardare", "mirare"})


class CantoAdapter(CantoIndex):
    def __init__(self, canticle: str, number: int):
        super().__init__(canticle, number)
        self.entity_head_at: dict[tuple[int, int], tuple[int, int]] = {
            (m.start_line, m.start_token): pos for pos, m in self.entity_head_ref.items()
        }

    def _is_called_upon(self, pos: tuple[int, int]) -> bool:
        """A vocative, or a verbless clause of its own opened by an interjection
        ("Ahi serva Italia, ... non donna di provincie, ma bordello!")."""
        deprel = self.dep_idx[pos].deprel
        if deprel.split(":")[0] == "vocative":
            return True
        return deprel == "root" and any(
            self.morph_idx[(kid.line, kid.token)].pos == "interjection"
            for kid in self.kids_idx.get(pos, ())
        )

    def is_pointed_at(self, pos: tuple[int, int]) -> bool:
        """Whether the words at `pos` single out something in view: called upon, shown with
        *questo* / *cotesto* / *costui* / *ecco*, named by "that one is ...", or the object of a
        present-tense "see!" / "look!" ("Vedi la bestia per cu' io mi volsi")."""
        pos = self.entity_head_at.get(pos, pos)
        if self._is_called_upon(pos):
            return True

        def lemma(p: tuple[int, int]) -> str:
            return self.morph_idx[p].lemma.split("+")[0]

        if lemma(pos) in POINTING_LEMMAS:
            return True
        for kid in self.kids_idx.get(pos, ()):
            word = lemma((kid.line, kid.token))
            if word in POINTING_LEMMAS or (word == "quello" and kid.deprel.startswith("nsubj")):
                return True
        dep = self.dep_idx[pos]
        head = (dep.head_line, dep.head_token)
        if head not in self.morph_idx:
            return False
        if lemma(head) == "ecco":
            return True
        verb = self.morph_idx[head]
        return (
            dep.deprel.split(":")[0] in ("obj", "obl")
            and lemma(head) in LOOKING_LEMMAS
            and verb.person == "2"
            and verb.tense == "present"
            and verb.mood in ("indicative", "imperative")
        )

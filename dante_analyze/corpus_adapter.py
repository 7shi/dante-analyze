"""Deterministic bridge over `dante_corpus` for scene-scoped interpretation.

Converts a canto's reviewed six-layer annotations, quote spans, and glossary tables into
per-scene coordinate packets (`ScenePacket`), pre-resolves deterministic coreference slots
(narrator 1sg outside quotes, standalone pronouns heading an `EntityMention`, impersonal verbs),
and narrows
quote speaker/addressee attribution from `QuoteFrame` syntax before any LLM call.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import dante_corpus as dc
from dante_corpus import case as dc_case
from dante_corpus import dep as dc_dep
from dante_corpus import entity as dc_entity
from dante_corpus import glossary as dc_glossary
from dante_corpus import morph as dc_morph
from dante_corpus import quotes as dc_quotes
from dante_corpus import skel as dc_skel

from .labels import FIRST_PERSON_STRONG, FIRST_PERSON_WEAK, fold_key

# Propositional, negative, interrogative ("what?"), quantifier, and Latin relative pronoun
# lemmas that never name a person/creature/place referent.
NON_REF_PRONOUN_LEMMAS = frozenset({
    "ciò", "nulla", "niente", "nullo", "nessuno",
    "che", "quanto", "quantunque", "tanto",
    "qui", "quis",
})


# Pre-resolved "referent" of a verb that has no referential subject.
NON_PERSON_REF = "(non-person)"

# With a complement clause and no predicate nominal, these have only that clause as subject:
# "parea che l'aere ne tremesse", "convien che tu goda", "se non fosse che ...".
IMPERSONAL_LEMMAS = frozenset({
    "parere", "convenire", "avvenire", "addivenire", "contingere", "essere",
})


# Words that show a thing to the listener, and verbs that tell them to look at it.
POINTING_LEMMAS = frozenset({"questo", "esto", "cotesto", "costui", "costei", "costoro", "ecco"})
LOOKING_LEMMAS = frozenset({"vedere", "guardare", "mirare"})


def is_impersonal(lemma: str, features: str, arg_roles: Iterable[str], markers: Iterable[str]) -> bool:
    """Whether an implicit 3sg subject is a clause (or nothing at all) rather than a referent."""
    if features != "3 sg." or lemma not in IMPERSONAL_LEMMAS:
        return False
    roles = set(arg_roles)
    if "ccomp" in roles and "attr" not in roles:
        return True
    # The set phrase `quando che sia` ("some day").
    return lemma == "essere" and {"quando", "che"} <= set(markers) and "attr" not in roles


def _quote_party(quote_id: str | None, features: str) -> str | None:
    """`speaker` / `addressee` for a 1st / 2nd person singular inside a quote, else None."""
    if quote_id is None:
        return None
    return {"1 sg.": "speaker", "2 sg.": "addressee"}.get(features)


@dataclass(frozen=True)
class CaseSlotItem:
    coord: tuple[int, int, int]   # (line, token, slot_idx)
    word: str
    lemma: str
    pos: str
    case: str
    person: str
    number: str
    gender: str
    enclosing_quote_id: str | None
    pre_ref: str | None = None    # deterministic referent when code already fixes it

    @property
    def quote_party(self) -> str | None:
        """The `speech` field of the enclosing quote that names this slot's referent, if any."""
        return None if self.pre_ref else _quote_party(
            self.enclosing_quote_id, f"{self.person} {self.number}"
        )


@dataclass(frozen=True)
class ProDropItem:
    coord: tuple[int, int]        # (line, token) of predicate with implicit finite subject
    word: str
    lemma: str
    features: str                 # e.g. "1 sg.", "3 sg."
    enclosing_quote_id: str | None
    pre_ref: str | None = None

    @property
    def quote_party(self) -> str | None:
        return None if self.pre_ref else _quote_party(self.enclosing_quote_id, self.features)


@dataclass(frozen=True)
class RoleNPItem:
    coord: tuple[int, int, int, int]  # (line, start, end, head)
    text: str
    head_word: str
    head_lemma: str
    deprel: str
    mandatory: bool = False       # True on non-entity vocative NPs


@dataclass(frozen=True)
class QuoteContext:
    span: dc.QuoteSpan
    depth: int
    frame: dc.QuoteFrame
    parent_quote_id: str | None
    resumes_quote_id: str | None  # earlier sibling quote continued after an interrupting inquit
    cross_scene: bool


@dataclass(frozen=True)
class SkelTerm:
    """One cited token of a predicate argument, with the widest NP it heads."""
    line: int
    token: int
    word: str
    np_text: str | None = None    # widest NP span text when it says more than `word`


@dataclass(frozen=True)
class SkelArgItem:
    role: str
    head: SkelTerm                # `(0, 0)` for an implicit argument
    antecedent: SkelTerm | None = None      # noun a relative-pronoun argument stands for
    conjuncts: tuple[SkelTerm, ...] = ()    # other members of the coordination `head` heads

    @property
    def is_implicit(self) -> bool:
        return (self.head.line, self.head.token) == (0, 0)


@dataclass(frozen=True)
class ClauseLink:
    """How a predicate's clause attaches to its governor (`conj`, `advcl`, `acl:relcl`, ...)."""
    deprel: str
    governor: SkelTerm
    governor_skel: SkelItem | None


@dataclass(frozen=True)
class SkelItem:
    coord: tuple[int, int]        # (line, token)
    word: str
    lemma: str
    verb_classes: tuple[str, ...]
    voice: str
    mood: str
    tense: str
    negated: bool
    markers: tuple[str, ...]
    args: tuple[SkelArgItem, ...]
    enclosing_quote_id: str | None
    has_simile_cue: bool


@dataclass(frozen=True)
class ScenePacket:
    canticle: str
    canto: int
    scene: tuple[int, int]
    title: str
    unit_range: tuple[int, int]
    lines: tuple[dc.Line, ...]
    unit_lines: tuple[dc.Line, ...]
    bracketed: dict[int, str]
    scene_entities: tuple[dc.EntityMention, ...]      # start_line in [s, e]
    overlapping_entities: tuple[dc.EntityMention, ...]  # start_line < s <= end_line
    canto_entities: tuple[dc.EntityMention, ...]
    canto_entity_glosses: tuple[dc.EntityGloss, ...]
    scene_entity_glosses: tuple[dc.EntityGloss, ...]
    false_friends: tuple[dc.LemmaSense, ...]
    realm_terms: tuple[dc.LemmaSense, ...]
    foreign: tuple[dc.ForeignGloss, ...]
    case_items: tuple[CaseSlotItem, ...]
    pro_drop_items: tuple[ProDropItem, ...]
    role_np_items: tuple[RoleNPItem, ...]
    all_role_np_items: tuple[RoleNPItem, ...]
    starting_quotes: tuple[QuoteContext, ...]
    active_prior_quotes: tuple[QuoteContext, ...]
    skel_items: tuple[SkelItem, ...]
    addressed_places: frozenset[str] = frozenset()    # `PLACE` canonicals the scene calls upon


class CantoAdapter:
    """Pre-indexed `dante_corpus.Canto` wrapper for Stage A, Stage B, and Stage C."""

    def __init__(self, canticle: str, number: int, scenes: Iterable[tuple[int, int, str]] = ()):
        self.canticle = canticle
        self.number = number
        self.canto = dc.canto(canticle, number)
        self.scenes = tuple(scenes)

        self.morph = self.canto.morph()
        self.morph_idx = dc_skel.morph_index(self.morph)
        self.dep = self.canto.dep()
        self.dep_idx = dc_dep.index(self.dep)
        self.kids_idx = dc_skel.children_index(self.dep)
        self.case = self.canto.case()
        self.case_idx = dc_case.case_index(self.case)
        self.case_slots = self.canto.case_slots()
        self.np_rows = self.canto.np_rows()
        self.widest_np_by_head = dc_skel.np_head_index(self.canto.np())
        self.skel_tuples = self.canto.skel()
        self.skel_by_pos = {(sk.line, sk.token): sk for sk in self.skel_tuples}
        self.relative_antecedent: dict[tuple[int, int], tuple[int, int]] = {
            (sl.line, sl.token): sl.antecedent
            for sl in self.case_slots
            if sl.is_relative and sl.antecedent is not None
        }
        self.entities = self.canto.entities()
        self.glossary = self.canto.glossary()
        # Foreign words that are the speaker's own are read like Italian; a quotation is not.
        self.own_foreign = {(g.line, t) for g in self.glossary.foreign() if g.use == "own"
                            for t in range(g.start_token, g.end_token + 1)}
        self.entity_gloss_by_key = {g.key: g for g in self.glossary.entities()}

        # Index entity mentions and syntactic heads of entity spans.
        self.entity_head_ref: dict[tuple[int, int], dc.EntityMention] = dc_skel.entity_head_index(
            self.entities, self.dep
        )
        self.entity_head_at: dict[tuple[int, int], tuple[int, int]] = {
            (m.start_line, m.start_token): pos for pos, m in self.entity_head_ref.items()
        }
        self.addressed_places: tuple[tuple[int, str], ...] = tuple(
            (pos[0], m.canonical)
            for pos, m in self.entity_head_ref.items()
            if m.category == "PLACE" and self._is_called_upon(pos)
        )
        self.token_entities: dict[tuple[int, int], list[dc.EntityMention]] = {}
        self.exact_single_line_entities: dict[tuple[int, int, int], dc.EntityMention] = {}
        line_lengths = {ln.no: len(ln.tokens) for ln in self.canto.lines()}
        for m in self.entities:
            if m.start_line == m.end_line:
                self.exact_single_line_entities[(m.start_line, m.start_token, m.end_token)] = m
            for pos in dc_entity.mention_tokens(m, line_lengths):
                self.token_entities.setdefault(pos, []).append(m)

        # Index quotes, parent links, resumed-sibling links, and cross-scene flags.
        flat = list(dc_quotes.walk_quotes(self.canto.quotes()))
        parent_map: dict[str, str | None] = {}
        for sp, _ in flat:
            parent_map.setdefault(sp.quote_id, None)
            for ch in sp.children:
                parent_map[ch.quote_id] = sp.quote_id

        span_order = {sp.quote_id: idx for idx, (sp, _) in enumerate(flat)}

        self.quote_contexts: tuple[QuoteContext, ...] = tuple(
            self._build_quote_context(sp, depth, parent_map, span_order)
            for sp, depth in flat
        )
        self.quote_by_id = {qc.span.quote_id: qc for qc in self.quote_contexts}

        # Pre-index all referential case slots and finite pro-drop items across the canto.
        self.case_items_by_line: dict[int, list[CaseSlotItem]] = {}
        self.case_item_by_coord: dict[tuple[int, int, int], CaseSlotItem] = {}
        self.case_items_at_pos: dict[tuple[int, int], list[CaseSlotItem]] = {}
        for slot in self.case_slots:
            if not self._is_referential_case_slot(slot):
                continue
            pos = (slot.line, slot.token)
            enc = self.canto.enclosing_quote(pos)
            enc_id = enc.quote_id if enc is not None else None
            pre_ref: str | None = None
            if enc_id is None and slot.person == "1" and slot.number == "sg.":
                pre_ref = "Dante"
            elif "+" not in slot.pos and pos in self.entity_head_ref:
                pre_ref = self.entity_head_ref[pos].canonical
            item = CaseSlotItem(
                coord=(slot.line, slot.token, slot.slot_idx),
                word=slot.word,
                lemma=slot.lemma,
                pos=slot.pos,
                case=slot.case,
                person=slot.person,
                number=slot.number,
                gender=slot.gender,
                enclosing_quote_id=enc_id,
                pre_ref=pre_ref,
            )
            self.case_items_by_line.setdefault(slot.line, []).append(item)
            self.case_item_by_coord[item.coord] = item
            self.case_items_at_pos.setdefault(pos, []).append(item)

        self.pro_drop_by_line: dict[int, list[ProDropItem]] = {}
        self.pro_drop_by_coord: dict[tuple[int, int], ProDropItem] = {}
        for sk in self.skel_tuples:
            pos = (sk.line, sk.token)
            mr = self.morph_idx[pos]
            if self._is_unread(pos):
                continue
            kind = dc_skel.implicit_subject_kind(
                sk, self.dep_idx, self.kids_idx, self.morph_idx, self.case_idx
            )
            if kind != "finite_pro_drop":
                continue
            feats = dc_skel.pro_drop_features(sk, self.morph_idx, self.kids_idx)
            enc = self.canto.enclosing_quote(pos)
            enc_id = enc.quote_id if enc is not None else None
            pre_ref = "Dante" if (enc_id is None and feats == "1 sg.") else None
            v_lemma = self._verb_lemma(mr)
            if pre_ref is None:
                prop = dc_skel.proposition(
                    sk, self.dep_idx, self.kids_idx, self.morph_idx, self.case_idx
                )
                if is_impersonal(
                    v_lemma, feats, (a.role for a in sk.args), (m.lemma for m in prop.markers)
                ):
                    pre_ref = NON_PERSON_REF
            item = ProDropItem(
                coord=pos,
                word=sk.word,
                lemma=v_lemma,
                features=feats,
                enclosing_quote_id=enc_id,
                pre_ref=pre_ref,
            )
            self.pro_drop_by_line.setdefault(sk.line, []).append(item)
            self.pro_drop_by_coord[pos] = item

        # Canto-wide predicate items, plus the predicates that cite each token as an argument.
        self.skel_items: tuple[SkelItem, ...] = tuple(
            self._build_skel_item(sk) for sk in self.skel_tuples
        )
        self.skel_item_by_pos = {it.coord: it for it in self.skel_items}
        self.skel_uses: dict[tuple[int, int], list[tuple[str, SkelItem]]] = {}
        for it in self.skel_items:
            for arg in it.args:
                if arg.is_implicit:
                    continue
                for term in (arg.head, *arg.conjuncts):
                    self.skel_uses.setdefault((term.line, term.token), []).append((arg.role, it))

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

    def _is_referential_case_slot(self, slot: dc.CaseSlot) -> bool:
        if slot.is_relative or slot.is_pleonastic or slot.is_adverbial:
            return False
        if slot.lemma in NON_REF_PRONOUN_LEMMAS:
            return False
        return not self._is_unread((slot.line, slot.token))

    def _is_unread(self, pos: tuple[int, int]) -> bool:
        """A foreign word of a quotation or of no language: its *I* is nobody of the canto."""
        return dc_glossary.is_foreign(self.morph_idx[pos]) and pos not in self.own_foreign

    def _verb_lemma(self, mr: dc.MorphRow) -> str:
        for lm, pos in dc_glossary.content_lemmas(mr):
            if pos == "verb":
                return lm
        return mr.lemma.split("+")[0]

    def _build_quote_context(
        self,
        sp: dc.QuoteSpan,
        depth: int,
        parent_map: dict[str, str | None],
        span_order: dict[str, int],
    ) -> QuoteContext:
        frame = self.canto.quote_frame(sp)
        parent_id = parent_map.get(sp.quote_id)
        resumes: str | None = None
        if not frame.verbal_inquits and not frame.elliptical_speakers:
            own = self.canto.quote_tokens(sp, own=True)
            candidates: list[str] = []
            for pos in own:
                head = (self.dep_idx[pos].head_line, self.dep_idx[pos].head_token)
                target = self.canto.enclosing_quote(head) if head in self.dep_idx else None
                target_qid = target.quote_id if target is not None else None
                if (
                    target_qid
                    and target_qid != sp.quote_id
                    and parent_map.get(target_qid) == parent_id
                    and span_order[target_qid] < span_order[sp.quote_id]
                ):
                    candidates.append(target_qid)
            if candidates:
                resumes = max(set(candidates), key=lambda qid: span_order[qid])
        cross_scene = False
        if self.scenes:
            cross_scene = not any(
                s <= sp.start_line and sp.end_line <= e for s, e, _ in self.scenes
            )
        return QuoteContext(
            span=sp,
            depth=depth,
            frame=frame,
            parent_quote_id=parent_id,
            resumes_quote_id=resumes,
            cross_scene=cross_scene,
        )

    def role_nps_for_range(self, s: int, e: int, *, widest_only: bool = True) -> tuple[RoleNPItem, ...]:
        items: list[RoleNPItem] = []
        for ln in range(s, e + 1):
            for np in self.np_rows.get(ln, ()):
                if np.text.startswith("+"):
                    continue
                if np.start == np.end:
                    mr = self.morph_idx[(ln, np.start)]
                    if mr.pos in ("pronoun", "relative pronoun"):
                        continue
                if (ln, np.start, np.end) in self.exact_single_line_entities:
                    continue
                head_pos = (ln, np.head)
                if widest_only:
                    widest = self.widest_np_by_head.get(head_pos)
                    if widest is not None and (widest.start, widest.end) != (np.start, np.end):
                        continue
                head_mr = self.morph_idx[head_pos]
                deprel = self.dep_idx[head_pos].deprel
                in_entity = head_pos in self.token_entities
                mandatory = (deprel == "vocative") and not in_entity
                items.append(
                    RoleNPItem(
                        coord=(ln, np.start, np.end, np.head),
                        text=np.text,
                        head_word=head_mr.word,
                        head_lemma=head_mr.lemma.split("+")[0],
                        deprel=deprel,
                        mandatory=mandatory,
                    )
                )
        return tuple(items)

    def term(self, pos: tuple[int, int]) -> SkelTerm:
        word = self.morph_idx[pos].word
        np = self.widest_np_by_head.get(pos)
        np_text = np.text if np is not None and np.text != word else None
        return SkelTerm(pos[0], pos[1], word, np_text)

    def _build_skel_arg(self, arg: dc_skel.SkelArg, pred: tuple[int, int]) -> SkelArgItem:
        pos = (arg.line, arg.token)
        if pos == (0, 0):
            return SkelArgItem(arg.role, SkelTerm(0, 0, "(implicit)"))
        if pos == pred:
            # A clitic fused into the predicate itself: the token's NP / `conj` are the verb's.
            return SkelArgItem(arg.role, SkelTerm(pos[0], pos[1], self.morph_idx[pos].word))
        ante = self.relative_antecedent.get(pos)
        return SkelArgItem(
            role=arg.role,
            head=self.term(pos),
            antecedent=self.term(ante) if ante is not None else None,
            conjuncts=tuple(
                self.term(p)
                for p in dc_skel.arg_conjuncts(arg, self.kids_idx, self.morph_idx, pred)
            ),
        )

    def _build_skel_item(self, sk: dc.SkelTuple) -> SkelItem:
        pos = (sk.line, sk.token)
        v_lemma = self._verb_lemma(self.morph_idx[pos])
        vcs = tuple(dict.fromkeys(
            vc
            for senses in self.glossary.token_senses(*pos)
            for sn in senses
            if (sn.lemma, sn.pos) == (v_lemma, "verb")
            for vc in sn.verb_classes
        ))
        prop = dc_skel.proposition(sk, self.dep_idx, self.kids_idx, self.morph_idx, self.case_idx)
        enc = self.canto.enclosing_quote(pos)
        marker_lemmas = tuple(m.lemma for m in prop.markers)
        has_simile = any(a.role in ("obl:come", "obl:quale") for a in sk.args) or any(
            m in ("come", "quale", "sì come") for m in marker_lemmas
        )
        return SkelItem(
            coord=pos,
            word=sk.word,
            lemma=v_lemma,
            verb_classes=vcs,
            voice=prop.voice,
            mood=prop.mood,
            tense=prop.tense,
            negated=(prop.polarity == "negative"),
            markers=marker_lemmas,
            args=tuple(self._build_skel_arg(a, pos) for a in sk.args),
            enclosing_quote_id=enc.quote_id if enc is not None else None,
            has_simile_cue=has_simile,
        )

    def skel_items_for_range(self, s: int, e: int) -> tuple[SkelItem, ...]:
        return tuple(it for it in self.skel_items if s <= it.coord[0] <= e)

    def clause_link(self, pos: tuple[int, int]) -> ClauseLink | None:
        """The clause governing the predicate at `pos`; `None` at a sentence root."""
        row = self.dep_idx.get(pos)
        seen = {pos}
        while row is not None and row.deprel.split(":")[0] in ("cop", "aux"):
            pos = (row.head_line, row.head_token)
            if pos in seen:
                return None
            seen.add(pos)
            row = self.dep_idx.get(pos)
        if row is None:
            return None
        gov = (row.head_line, row.head_token)
        if gov not in self.morph_idx:
            return None
        return ClauseLink(row.deprel, self.term(gov), self.skel_item_by_pos.get(gov))

    def relative_clauses(self, pos: tuple[int, int]) -> tuple[SkelItem, ...]:
        """Predicates of the relative clauses that modify the token at `pos`."""
        out: list[SkelItem] = []
        for row in self.kids_idx.get(pos, ()):
            if row.deprel != "acl:relcl":
                continue
            head = (row.line, row.token)
            # With a copula, the clause hangs on the predicate nominal and the skeleton on the verb.
            cops = [(k.line, k.token) for k in self.kids_idx.get(head, ()) if k.deprel == "cop"]
            sk = next((self.skel_item_by_pos[p] for p in (head, *cops) if p in self.skel_item_by_pos), None)
            if sk is not None:
                out.append(sk)
        return tuple(out)

    def adjective_gloss(self, pos: tuple[int, int]) -> str | None:
        """English gloss of an adjective that has a single sense; `None` for anything else."""
        senses = [sn for group in self.glossary.token_senses(*pos) for sn in group]
        if len(senses) == 1 and senses[0].pos == "adjective":
            return senses[0].gloss_en
        return None

    def argument_uses(self, item: CaseSlotItem) -> tuple[tuple[str, SkelItem], ...]:
        """`(role, predicate)` pairs citing the pronoun slot `item`."""
        pos = item.coord[:2]
        fused = "verb" in item.pos and "+" in item.pos
        # A fused clitic shares its verb's address; other predicates citing it cite the clause.
        return tuple(
            (role, sk) for role, sk in self.skel_uses.get(pos, ()) if not fused or sk.coord == pos
        )

    def scene_packet(self, s: int, e: int, title: str) -> ScenePacket:
        u_start, u_end = self.canto.enclosing_unit_range(s, e)
        scene_ents = tuple(m for m in self.entities if s <= m.start_line <= e)
        overlap_ents = tuple(m for m in self.entities if m.start_line < s <= m.end_line)
        case_items = tuple(
            item for ln in range(s, e + 1) for item in self.case_items_by_line.get(ln, ())
        )
        pro_drops = tuple(
            item for ln in range(s, e + 1) for item in self.pro_drop_by_line.get(ln, ())
        )
        starting_quotes = tuple(
            qc for qc in self.quote_contexts if s <= qc.span.start_line <= e
        )
        active_prior = tuple(
            qc for qc in self.quote_contexts if qc.span.start_line < s <= qc.span.end_line
        )
        return ScenePacket(
            canticle=self.canticle,
            canto=self.number,
            scene=(s, e),
            title=title,
            unit_range=(u_start, u_end),
            lines=self.canto.lines(s, e),
            unit_lines=self.canto.lines(u_start, u_end),
            bracketed=self.canto.bracketed(s, e),
            scene_entities=scene_ents,
            overlapping_entities=overlap_ents,
            canto_entities=self.entities,
            canto_entity_glosses=self.glossary.entities(),
            scene_entity_glosses=self.glossary.entities(s, e),
            false_friends=self.glossary.false_friends(s, e),
            realm_terms=self.glossary.realm_terms(s, e),
            foreign=self.glossary.foreign(s, e),
            case_items=case_items,
            pro_drop_items=pro_drops,
            role_np_items=self.role_nps_for_range(s, e, widest_only=True),
            all_role_np_items=self.role_nps_for_range(s, e, widest_only=False),
            starting_quotes=starting_quotes,
            active_prior_quotes=active_prior,
            skel_items=self.skel_items_for_range(s, e),
            addressed_places=frozenset(c for ln, c in self.addressed_places if s <= ln <= e),
        )

    # --- Token-to-referent lookup & syntactic quote attribution ------------------------

    def build_token_resolver(
        self,
        coref_entries: Iterable[dict] = (),
        include_pre_refs: bool = True,
    ):
        """Return a lookup `resolve_pos(pos, role='any') -> str | None` mapping `(line, token)`
        to a resolved referent ID from fixed `EntityMention`s, `coref` slots, and pre-refs.
        A relative pronoun resolves through its (possibly chained) syntactic antecedent."""
        case_map: dict[tuple[int, int, int], str] = {}
        pro_map: dict[tuple[int, int], str] = {}
        np_head_map: dict[tuple[int, int], str] = {}

        if include_pre_refs:
            for item in self.case_item_by_coord.values():
                if item.pre_ref:
                    case_map[item.coord] = item.pre_ref
            for item in self.pro_drop_by_coord.values():
                if item.pre_ref and item.pre_ref != NON_PERSON_REF:
                    pro_map[item.coord] = item.pre_ref

        for entry in coref_entries:
            ref = entry.get("ref")
            if not ref or ref.startswith("("):
                continue
            st = entry["slot_type"]
            c = tuple(entry["coord"])
            if st == "case":
                case_map[(c[0], c[1], c[2])] = ref
            elif st == "pro_drop":
                pro_map[(c[0], c[1])] = ref
            elif st == "role_np":
                np_head_map[(c[0], c[3])] = ref

        def resolve_pos(
            pos: tuple[int, int],
            *,
            for_predicate: tuple[int, int] | None = None,
            want_addressee: bool = False,
            _seen: frozenset[tuple[int, int]] = frozenset(),
        ) -> str | None:
            if pos == (0, 0):
                return pro_map.get(for_predicate) if for_predicate else None
            # Fused clitic addressee on the verb itself (e.g. 67.1 `Rispuosemi` -> `+mi`).
            if want_addressee and for_predicate == pos:
                slots = self.case_items_at_pos.get(pos, [])
                for sl in slots:
                    if sl.case in ("dative", "accusative") and sl.coord in case_map:
                        ref = case_map[sl.coord]
                        if not ref.startswith("("):
                            return ref
                return None
            # Direct entity head or containing entity mention.
            if pos in self.entity_head_ref:
                return self.entity_head_ref[pos].canonical
            # Before the containing-span fallback: a relative names its antecedent, not whatever
            # periphrasis its clause happens to sit in.
            ante = self.relative_antecedent.get(pos)
            if ante is not None and ante not in _seen and ante != pos:
                ref = resolve_pos(ante, _seen=_seen | {pos})
                if ref:
                    return ref
            if pos in np_head_map:
                return np_head_map[pos]
            # A non-head token of a proper name (`San [Pietro]`) still names it. Inside a periphrasis
            # it does not: `fiume` in `quella fonte che spandi ... largo fiume` is not Virgilio.
            names = [m for m in self.token_entities.get(pos, ()) if m.mention_type != "periphrasis"]
            if names:
                best = min(
                    names,
                    key=lambda m: (m.end_line - m.start_line, m.end_token - m.start_token),
                )
                return best.canonical
            slots = self.case_items_at_pos.get(pos, [])
            if len(slots) == 1 and slots[0].coord in case_map:
                ref = case_map[slots[0].coord]
                return None if ref.startswith("(") else ref
            if want_addressee:
                for sl in slots:
                    if sl.case in ("dative", "accusative", "ablative") and sl.coord in case_map:
                        ref = case_map[sl.coord]
                        if not ref.startswith("("):
                            return ref
            return None

        return resolve_pos, case_map, pro_map

    def narrow_quote(
        self,
        qc: QuoteContext,
        *,
        coref_entries: Iterable[dict] = (),
        resolved_quotes: dict[str, dict] | None = None,
        eligible_person_fn=None,
        present_cast: Iterable[str] = (),
        allow_inside_1p: bool = True,
    ) -> dict[str, str | None]:
        """Deterministically narrow `speaker` and `addressee` from `QuoteFrame` syntax.

        Returns `{"speaker": str|None, "speaker_source": "code"|None, "signal": str,
        "addressee": str|None, "addressee_source": "code"|None, "addressee_signal": str}`, where
        `addressee_signal` is `inquit` (stated by the reporting clause), `vocative`, `present`
        (only other figure on stage) or `none`.
        """
        resolved_quotes = resolved_quotes or {}
        is_person = eligible_person_fn or (lambda _r: True)
        resolve_pos, case_map, pro_map = self.build_token_resolver(coref_entries)

        speaker: str | None = None
        signal = "none"
        addressee: str | None = None
        addressee_signal = "none"

        # 0. Resumed continuation of an interrupted sibling quote (`1:93` -> `1:91`).
        if qc.resumes_quote_id and qc.resumes_quote_id in resolved_quotes:
            prev = resolved_quotes[qc.resumes_quote_id]
            sp_prev = prev.get("speaker")
            if sp_prev and not sp_prev.startswith("(") and is_person(sp_prev):
                speaker = sp_prev
                signal = prev.get("signal") or "inquit"
            ad_prev = prev.get("addressee")
            if ad_prev and not ad_prev.startswith("(") and is_person(ad_prev):
                addressee = ad_prev

        # 1. Elliptical speaker (`E io a lui:`).
        for es in qc.frame.elliptical_speakers:
            cand = resolve_pos(es.speaker)
            if speaker is None and cand and is_person(cand):
                speaker = cand
                signal = "inquit"
            if addressee is None:
                addr_cands = {
                    r for p in es.addressees
                    if (r := resolve_pos(p, want_addressee=True)) and is_person(r) and r != speaker
                }
                if len(addr_cands) == 1:
                    addressee = next(iter(addr_cands))

        # 2. Verbal inquits (`gridai a lui`, `Rispuosemi`, `rispuos' io lui`).
        for vi in qc.frame.verbal_inquits:
            if speaker is None:
                subj_cands = {
                    r for p in vi.subjects
                    if (r := resolve_pos(p, for_predicate=vi.predicate)) and is_person(r)
                }
                if len(subj_cands) == 1:
                    speaker = next(iter(subj_cands))
                    signal = "inquit"
            if addressee is None:
                addr_cands = {
                    r for p in vi.addressees
                    if (r := resolve_pos(p, for_predicate=vi.predicate, want_addressee=True))
                    and is_person(r) and r != speaker
                }
                if len(addr_cands) == 1:
                    addressee = next(iter(addr_cands))

        if addressee is not None:
            addressee_signal = "inquit"

        # 3. 1st-person singular pronouns / finite pro-drop inside `own` region (06-speech rule).
        if speaker is None and allow_inside_1p:
            strong_refs: set[str] = set()
            weak_refs: set[str] = set()
            for pos in qc.frame.first_person:
                for sl in self.case_items_at_pos.get(pos, ()):
                    if sl.person == "1" and sl.number == "sg." and sl.coord in case_map:
                        ref = case_map[sl.coord]
                        if not ref.startswith("(") and is_person(ref):
                            w_cf = sl.word.casefold()
                            if w_cf in FIRST_PERSON_STRONG or sl.case == "nominative":
                                strong_refs.add(ref)
                            elif w_cf in FIRST_PERSON_WEAK or sl.lemma in ("mi", "me"):
                                weak_refs.add(ref)
                if pos in pro_map:
                    pd = self.pro_drop_by_coord.get(pos)
                    ref = pro_map[pos]
                    if pd and pd.features == "1 sg." and not ref.startswith("(") and is_person(ref):
                        strong_refs.add(ref)
            if len(strong_refs) == 1:
                speaker = next(iter(strong_refs))
                signal = "strong"
            elif not strong_refs and len(weak_refs) == 1:
                speaker = next(iter(weak_refs))
                signal = "weak"

        # 4. Vocatives inside `own` region -> addressee.
        if addressee is None:
            voc_cands = {
                r for p in qc.frame.vocatives
                if (r := resolve_pos(p)) and is_person(r) and r != speaker
            }
            if len(voc_cands) == 1:
                addressee = next(iter(voc_cands))
                addressee_signal = "vocative"

        # 5. Unique other `present` figure on stage (12-addressee rule).
        if addressee is None and speaker is not None:
            others = [p for p in dict.fromkeys(present_cast) if p != speaker and is_person(p)]
            if len(others) == 1:
                addressee = others[0]
                addressee_signal = "present"

        return {
            "speaker": speaker,
            "speaker_source": "code" if speaker is not None else None,
            "signal": signal,
            "addressee": addressee,
            "addressee_source": "code" if addressee is not None else None,
            "addressee_signal": addressee_signal,
        }

    def place_gloss_en(self, ref_id: str | None, surface: str) -> str | None:
        """Deterministic English gloss from `dante_corpus` glossary when `ref_id` or `surface`
        matches a `PLACE` entity or `realm_term` lemma."""
        if ref_id and (ref_id, "PLACE") in self.entity_gloss_by_key:
            g = self.entity_gloss_by_key[(ref_id, "PLACE")]
            return g.en
        surf_fk = fold_key(surface) if surface and surface != "-" else ""
        if surf_fk:
            for (can, cat), g in self.entity_gloss_by_key.items():
                if cat == "PLACE" and fold_key(can) == surf_fk:
                    return g.en
            for rt in self.glossary.realm_terms():
                if fold_key(rt.lemma) == surf_fk:
                    return rt.gloss_en
        return None

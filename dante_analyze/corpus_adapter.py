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
from dante_corpus import entity as dc_entity

from dante_corpus.coref.index import (  # noqa: F401  (re-exported for the first design)
    NON_PERSON_REF, CantoIndex, CaseSlotItem, ProDropItem, QuoteContext, SkelArgItem, SkelItem, SkelTerm, is_impersonal,
)

from .labels import FIRST_PERSON_STRONG, FIRST_PERSON_WEAK, fold_key

# Words that show a thing to the listener, and verbs that tell them to look at it.
POINTING_LEMMAS = frozenset({"questo", "esto", "cotesto", "costui", "costei", "costoro", "ecco"})
LOOKING_LEMMAS = frozenset({"vedere", "guardare", "mirare"})


@dataclass(frozen=True)
class RoleNPItem:
    coord: tuple[int, int, int, int]  # (line, start, end, head)
    text: str
    head_word: str
    head_lemma: str
    deprel: str
    mandatory: bool = False       # True on non-entity vocative NPs


@dataclass(frozen=True)
class ClauseLink:
    """How a predicate's clause attaches to its governor (`conj`, `advcl`, `acl:relcl`, ...)."""
    deprel: str
    governor: SkelTerm
    governor_skel: SkelItem | None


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


class CantoAdapter(CantoIndex):
    """Pre-indexed `dante_corpus.Canto` wrapper for Stage A, Stage B, and Stage C."""

    def __init__(self, canticle: str, number: int, scenes: Iterable[tuple[int, int, str]] = ()):
        super().__init__(canticle, number)
        self.scenes = tuple(scenes)
        self.np_rows = self.canto.np_rows()
        self.entity_gloss_by_key = {g.key: g for g in self.glossary.entities()}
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

        self.case_items_by_line: dict[int, list[CaseSlotItem]] = {}
        for item in self.case_item_by_coord.values():
            self.case_items_by_line.setdefault(item.coord[0], []).append(item)
        self.pro_drop_by_line: dict[int, list[ProDropItem]] = {}
        for item in self.pro_drop_by_coord.values():
            self.pro_drop_by_line.setdefault(item.coord[0], []).append(item)

    def is_cross_scene(self, qc: QuoteContext) -> bool:
        """Whether a quote runs over the end of a v1 scene."""
        return bool(self.scenes) and not any(
            s <= qc.span.start_line and qc.span.end_line <= e for s, e, _ in self.scenes)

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

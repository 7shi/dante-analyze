"""Harness-backed Stage A adapters (`ReadingAdapter`, `CorefAdapter`, `RelationsAdapter`).

Built on `dante_corpus.harness` (`CorpusRunner`, `LayerAdapter`, `UnitSpec`, `CantoContext`,
`load_prompts`) per `../dante-corpus/docs/HARNESS.md`:
- Prompts live in `interpretations/PROMPT.md` and record SHA-256 `prompt_digest` in JSONL logs.
- Lazy `llm7shi` import via `CorpusRunner`; zero model/network calls on import or `--dry-run`.
- Non-raising `parse()` / `validate()` returning `dante_corpus.morph.Violation` items for `<verdict>`
  self-correction in `run_unit_loop`.
- Immediate per-scene durability in `save_unit()` (`interpretations/<canticle>/NN.jsonl`), resuming
  from the artifact alone (`relations: null` after `CorefAdapter`, `relations: [...]` after
  `RelationsAdapter`).
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Collection, Sequence

import dante_corpus as dc
from dante_corpus.harness import (
    CantoContext,
    CorpusRunner,
    RunConfig,
    RunReport,
    UnitRunResult,
    UnitSpec,
    load_prompts,
)
from dante_corpus.morph import Violation

from ._paths import INTERPRETATIONS_DIR, ROOT_DIR, SCENE_DIR
from .corpus import load_scenes
from .corpus_adapter import CantoAdapter, ScenePacket, SkelArgItem, SkelItem, SkelTerm
from .interpretation import (
    CATEGORY_ALLOWED_KINDS,
    FRAMES,
    KINDS,
    NO_ADDRESSEE,
    NON_PERSON_REF,
    PREDICATES,
    SPECIAL_REFS,
    UNATTRIBUTED,
    UNKNOWN,
    CantoInterpretation,
    default_entity_kind,
    interpretation_path,
    is_cast_eligible,
    is_cohort_candidate,
    is_relation_eligible,
    load_clean_v1_readings,
    load_interpretation,
    quote_party_ref,
    required_cast,
    scene_violations,
    scenes_file_hash,
    write_interpretation,
)
from .labels import fold_key, is_deictic, norm_label

PROMPTS_DIR = ROOT_DIR / "interpretations"
PROMPTS = load_prompts(PROMPTS_DIR)

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S | re.I)


def _extract_json_obj(text: str) -> dict[str, Any] | None:
    s = text.strip()
    m = _JSON_FENCE_RE.search(s)
    if m:
        s = m.group(1).strip()
    else:
        first = s.find("{")
        last = s.rfind("}")
        if first != -1 and last > first:
            s = s[first : last + 1]
    try:
        obj = json.loads(s)
    except (ValueError, RecursionError):
        return None
    return obj if isinstance(obj, dict) else None


# --- Shared canto working state ------------------------------------------------------

@dataclass
class _CantoState:
    canticle: str
    canto: int
    canto_title: str
    scenes: list[tuple[int, int, str]]
    adapter: CantoAdapter
    corpus_hashes: dict[str, str]
    scenes_hash: str
    root: Path
    readings_by_scene: dict[tuple[int, int], str] = field(default_factory=dict)
    records_by_scene: dict[tuple[int, int], dict[str, Any]] = field(default_factory=dict)
    warned: set[tuple[tuple[int, int], str, str]] = field(default_factory=set)

    def first_time(
        self, scene: tuple[int, int], warnings: Sequence[Violation]
    ) -> list[Violation]:
        """Drop warnings this scene has already been given: a soft warning asks for one more look,
        and an answer that stands by its reading is final."""
        new = [w for w in warnings if (scene, w.kind, w.detail) not in self.warned]
        self.warned.update((scene, w.kind, w.detail) for w in new)
        return new

    def prior_carry_before(
        self, target_s: int, target_e: int
    ) -> tuple[str | None, list[str], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        """Compute `(carried_setting, carried_present, prior_speech_by_qid, prior_referents)`
        from all settled scenes preceding `(target_s, target_e)` in verse order."""
        carried_setting: str | None = None
        carried_present: list[str] = []
        prior_speech: dict[str, dict[str, Any]] = {}
        prior_refs: dict[str, dict[str, Any]] = {}
        for s, e, _ in self.scenes:
            if (s, e) == (target_s, target_e):
                break
            rec = self.records_by_scene.get((s, e))
            if not rec:
                continue
            for sp in rec.get("speech") or []:
                if qid := sp.get("quote_id"):
                    prior_speech[qid] = sp
            prior_refs.update(rec.get("referents") or {})
            for st in rec.get("setting") or []:
                if st.get("mode") == "explicit" and st.get("surface") != "-":
                    carried_setting = st["surface"]
            carried_present = [
                c["ref"] for c in rec.get("cast") or [] if c.get("status") == "present"
            ]
        return carried_setting, carried_present, prior_speech, prior_refs

    def introduced_before(self, target_s: int, target_e: int) -> dict[str, tuple[int, str]]:
        """`{referent id: (line, words)}` of the first noun phrase bound to each referent in the
        settled scenes preceding the target (`words` empty when no noun phrase names it)."""
        out: dict[str, tuple[int, str]] = {}
        for s, e, _ in self.scenes:
            if (s, e) == (target_s, target_e):
                break
            rec = self.records_by_scene.get((s, e)) or {}
            for item in sorted(rec.get("coref") or [], key=lambda c: c["coord"][0]):
                if item["slot_type"] == "role_np":
                    out.setdefault(item["ref"], (item["coord"][0], item["surface"]))
            for fig in rec.get("cast") or []:
                out.setdefault(fig["ref"], (fig["basis"][0], ""))
            for ref in rec.get("referents") or {}:
                out.setdefault(ref, (s, ""))
        return out

    def present_before(self, target_s: int, target_e: int) -> set[str]:
        """Figures that were `present` in any settled scene preceding the target."""
        out: set[str] = set()
        for s, e, _ in self.scenes:
            if (s, e) == (target_s, target_e):
                break
            rec = self.records_by_scene.get((s, e)) or {}
            out.update(c["ref"] for c in rec.get("cast") or [] if c.get("status") == "present")
        return out

    def coref_before(self, target_s: int, target_e: int) -> list[dict[str, Any]]:
        """`coref` entries of every settled scene preceding the target, so an argument or
        antecedent on the far side of a mid-unit scene split still resolves."""
        out: list[dict[str, Any]] = []
        for s, e, _ in self.scenes:
            if (s, e) == (target_s, target_e):
                break
            out.extend((self.records_by_scene.get((s, e)) or {}).get("coref") or [])
        return out

    def flush_to_disk(self) -> Path:
        ordered = [
            self.records_by_scene[(s, e)]
            for s, e, _ in self.scenes
            if (s, e) in self.records_by_scene
        ]
        interp = CantoInterpretation(
            canticle=self.canticle,
            canto=self.canto,
            corpus_hashes=self.corpus_hashes,
            scenes_hash=self.scenes_hash,
            scenes=ordered,
        )
        return write_interpretation(interp, root=self.root)


def _render_verse_context(packet: ScenePacket) -> str:
    s, e = packet.scene
    u_start, u_end = packet.unit_range
    lines: list[str] = []
    for ln in range(u_start, u_end + 1):
        br = packet.bracketed.get(ln) or packet.unit_lines[ln - u_start].text
        tag = "" if s <= ln <= e else "  [syntactic context outside scene]"
        lines.append(f"{ln:3d}: {br}{tag}")
    return "\n".join(lines)


def _render_lexical_notes(packet: ScenePacket) -> str:
    notes: list[str] = []
    if packet.scene_entity_glosses:
        notes.append("Fixed entities in this scene (`dante-corpus`):")
        for g in packet.scene_entity_glosses:
            notes.append(f"  - {g.canonical} [{g.category}] ({g.en}): {g.gloss}")
    if packet.false_friends:
        notes.append("Old Tuscan lexical notes (avoid modern false friends):")
        for ff in packet.false_friends[:12]:
            warn = ", ".join(ff.false_friends)
            notes.append(f"  - {ff.lemma} ({ff.pos}): '{ff.gloss_en}' (NOT modern '{warn}')")
    if packet.foreign:
        notes.append("Non-Italian spans:")
        for fg in packet.foreign:
            notes.append(f"  - line {fg.line} ({fg.lang}) «{fg.text}»: '{fg.gloss_en}'")
    return "\n".join(notes)


# --- Pass 0 (optional): Fresh coordinate-aware reading (`ReadingAdapter`) ------------

class ReadingAdapter:
    """Generates clean deliberation prose (`reading`) per scene when `--fresh-reading` is set
    or when `03-reading/<canticle>/NN.txt` is absent."""

    name = "interpret_reading"

    def __init__(self, *, root: Path = INTERPRETATIONS_DIR, scene_dir: Path = SCENE_DIR):
        self.root = Path(root)
        self.scene_dir = Path(scene_dir)

    def system_prompt(self) -> str:
        return PROMPTS["Reading System Prompt"]

    def prompt_digest(self) -> str:
        return PROMPTS.digest()

    def summarize_value(self, value: str) -> str:
        return f"{len(value.split())} words"

    def load_canto(self, canticle: str, canto: int, *, force: bool = False) -> CantoContext:
        canto_title, scenes = load_scenes(canticle, canto)
        adapter = CantoAdapter(canticle, canto, scenes)
        s_hash = scenes_file_hash(canticle, canto, self.scene_dir)
        state = _CantoState(
            canticle=canticle,
            canto=canto,
            canto_title=canto_title,
            scenes=scenes,
            adapter=adapter,
            corpus_hashes=adapter.canto.hashes(),
            scenes_hash=s_hash,
            root=self.root,
        )
        path = interpretation_path(canticle, canto, self.root)
        if path.exists():
            existing = load_interpretation(canticle, canto, root=self.root)
            if existing.scenes_hash == s_hash:
                for rec in existing.scenes:
                    key = (rec["scene"][0], rec["scene"][1])
                    state.records_by_scene[key] = rec
                    if str(rec.get("reading", "")).strip():
                        state.readings_by_scene[key] = rec["reading"]

        units: list[UnitSpec] = []
        settled: set[str] = set()
        for idx, (s, e, stitle) in enumerate(scenes):
            pkt = adapter.scene_packet(s, e, stitle)
            u = UnitSpec(canticle, canto, s, e, payload=(state, pkt, idx))
            units.append(u)
            if not force and (s, e) in state.readings_by_scene:
                settled.add(u.unit_id)

        nos = [ln.no for ln in adapter.canto.lines()]
        return CantoContext(canticle, canto, nos, units, settled_units=settled, state=state)

    def build_user_prompt(self, unit: UnitSpec, current: Any | None, feedback: str | None) -> str:
        state, pkt, _idx = unit.payload
        s, e = pkt.scene
        prior = [
            f"Scene {ps}-{pe} ({ptitle}):\n{state.readings_by_scene[(ps, pe)]}"
            for ps, pe, ptitle in state.scenes
            if pe < s and (ps, pe) in state.readings_by_scene
        ][-3:]
        prior_block = (
            "\n\nEarlier scenes in this canto:\n\n" + "\n\n".join(prior) if prior else ""
        )
        notes = _render_lexical_notes(pkt)
        notes_block = f"\n\n{notes}" if notes else ""
        parts = [
            PROMPTS["Reading User Prompt"],
            f'\nCanto: {pkt.canticle} {pkt.canto} — "{state.canto_title}"',
            f'Target scene: lines {s}-{e} — "{pkt.title}"{prior_block}',
            f"\nConstituent-bracketed Italian text (lines {pkt.unit_range[0]}-{pkt.unit_range[1]}):\n```text\n{_render_verse_context(pkt)}\n```{notes_block}",
        ]
        if feedback:
            parts.append("\n" + feedback)
        return "\n".join(parts)

    def parse(self, text: str, unit: UnitSpec) -> tuple[str | None, str]:
        cleaned = text.strip()
        if not cleaned:
            return None, "Empty reading response."
        if cleaned.startswith("{") or cleaned.startswith("["):
            return None, "Expected plain-English prose paragraphs, not JSON."
        return cleaned, ""

    def validate(self, value: str, unit: UnitSpec) -> tuple[Sequence[Violation], Sequence[Violation]]:
        if len(value.split()) < 10:
            return [Violation(unit.line_start, "reading", "Reading is too short (<10 words).")], []
        return [], []

    def save_unit(self, ctx: CantoContext, unit: UnitSpec, result: UnitRunResult) -> None:
        if not result.passed or not result.value:
            return
        state, pkt, _idx = unit.payload
        s, e = pkt.scene
        state.readings_by_scene[(s, e)] = result.value
        if (s, e) in state.records_by_scene:
            state.records_by_scene[(s, e)]["reading"] = result.value
            state.flush_to_disk()


# --- Pass 1: Referents, Coref, Setting, Speech, Cast (`CorefAdapter`) ----------------

# --- Predicate-argument hints shared by both passes ----------------------------------

def _format_term(term: SkelTerm, resolved: str | None = None) -> str:
    np = f" {term.np_text!r}" if term.np_text else ""
    hint = f"->{resolved}" if resolved else ""
    return f"{term.line}.{term.token}({term.word}{np}{hint})"


def _format_arg(
    arg: SkelArgItem,
    pred: tuple[int, int],
    resolve: Callable[..., str | None],
) -> str:
    """`role=line.token(word 'widest NP'->Referent)`, with antecedent and conjuncts spelled out."""
    addressee = arg.role in ("iobj", "obl:a")
    pos = (arg.head.line, arg.head.token)
    ref = resolve(pos, for_predicate=pred, want_addressee=addressee)
    if arg.is_implicit:
        return f"{arg.role}=0.0(implicit{f'->{ref}' if ref else ''})"
    if arg.antecedent is not None:
        a = arg.antecedent
        hint = f"->{ref}" if ref else ""
        np = f" {a.np_text!r}" if a.np_text else ""
        out = f"{arg.role}={pos[0]}.{pos[1]}({arg.head.word}, relative to {a.line}.{a.token} {a.word}{np}{hint})"
    else:
        out = f"{arg.role}={_format_term(arg.head, ref)}"
    for c in arg.conjuncts:
        out += f" & {_format_term(c, resolve((c.line, c.token)))}"
    return out


def _format_skel_args(sk: SkelItem, resolve: Callable[..., str | None], *, skip_implicit: bool = False) -> str:
    return ", ".join(
        _format_arg(a, sk.coord, resolve) for a in sk.args if not (skip_implicit and a.is_implicit)
    )


def _pro_drop_syntax(
    adapter: CantoAdapter, pos: tuple[int, int], resolve: Callable[..., str | None]
) -> str:
    """Syntactic context of an implicit subject: its verb's arguments and governing clause."""
    parts: list[str] = []
    sk = adapter.skel_item_by_pos.get(pos)
    if sk is not None and (args := _format_skel_args(sk, resolve, skip_implicit=True)):
        parts.append(f"args: {args}")
    link = adapter.clause_link(pos)
    if link is not None:
        gov = link.governor
        gpos = (gov.line, gov.token)
        if link.governor_skel is None:
            parts.append(f"{link.deprel} of {_format_term(gov, resolve(gpos))}")
        else:
            subj = next((a for a in link.governor_skel.args if a.role == "subj"), None)
            if subj is None:
                subj_str = ""
            elif subj.is_implicit and gpos in adapter.pro_drop_by_coord:
                ref = resolve((0, 0), for_predicate=gpos)
                subj_str = f" [subj=implicit, pro_drop {gov.line}.{gov.token}{f'->{ref}' if ref else ''}]"
            else:
                subj_str = f" [{_format_arg(subj, gpos, resolve)}]"
            parts.append(f"{link.deprel} of predicate {gov.line}.{gov.token} {gov.word!r}{subj_str}")
    return "; ".join(parts)


def _case_syntax(
    adapter: CantoAdapter, item: Any, resolve: Callable[..., str | None]
) -> str:
    """The predicates citing a pronoun slot, with their other arguments."""
    pos = item.coord[:2]
    parts: list[str] = []
    for role, sk in adapter.argument_uses(item):
        others = ", ".join(
            _format_arg(a, sk.coord, resolve)
            for a in sk.args
            if (a.head.line, a.head.token) != pos
        )
        parts.append(
            f"{role} of {sk.coord[0]}.{sk.coord[1]} {sk.word!r}" + (f" [{others}]" if others else "")
        )
    for sk in adapter.relative_clauses(pos):
        args = ", ".join(_format_relative_arg(adapter, a, sk, pos, resolve) for a in sk.args)
        neg = ", NEGATED" if sk.negated else ""
        parts.append(
            f"relative clause: {sk.coord[0]}.{sk.coord[1]} {sk.word!r}{neg}" + (f" [{args}]" if args else "")
        )
    return "; ".join(parts)


def _format_relative_arg(
    adapter: CantoAdapter,
    arg: SkelArgItem,
    sk: SkelItem,
    slot: tuple[int, int],
    resolve: Callable[..., str | None],
) -> str:
    """An argument inside the relative clause of the pronoun at `slot`: the relative pronoun is
    the slot itself, and an adjective said of it carries its meaning."""
    if arg.antecedent is not None and (arg.antecedent.line, arg.antecedent.token) == slot:
        return f"{arg.role}={arg.head.word} (= this slot)"
    text = _format_arg(arg, sk.coord, resolve)
    if arg.role == "attr" and (gloss := adapter.adjective_gloss((arg.head.line, arg.head.token))):
        text += f" '{gloss}'"
    return text


def _figure_anchors(
    record: dict[str, Any], packet: ScenePacket
) -> dict[str, list[tuple[int, int]]]:
    """Token positions in the scene that refer to each figure (sets count for their members)."""
    s, _ = packet.scene
    referents = record["referents"]
    anchors: dict[str, list[tuple[int, int]]] = {}

    def anchor(ref: str, pos: tuple[int, int]) -> None:
        for who in (ref, *((referents.get(ref) or {}).get("members") or [])):
            anchors.setdefault(who, []).append(pos)

    for m in packet.scene_entities:
        anchor(m.canonical, (m.start_line, m.start_token))
    for m in packet.overlapping_entities:
        anchor(m.canonical, (s, 1))
    for item in record["coref"]:
        c = item["coord"]
        anchor(item["ref"], (c[0], c[3] if item["slot_type"] == "role_np" else c[1]))
    return anchors


def _is_narrated(positions: list[tuple[int, int]], adapter: CantoAdapter) -> bool:
    """Whether any of a figure's anchors stands in the narration, outside every quote."""
    return any(adapter.canto.enclosing_quote(p) is None for p in positions)


def _settle_departed_beasts(
    cast_map: dict[str, dict[str, Any]],
    referents: dict[str, dict[str, Any]],
    coref: list[dict[str, Any]],
    packet: ScenePacket,
    adapter: CantoAdapter,
    seen_present: Collection[str],
    parties: Collection[str],
) -> None:
    """Take off stage each `CREATURE` of an earlier scene that this one does not show.

    Spoken of without being pointed at, it is `mentioned`; without any trace it leaves `cast`. A
    creature that is new here, or that speaks or is spoken to, keeps the model's status: speech
    is often what introduces one ("Quest' è Megera").
    """
    s, e = packet.scene
    anchors = _figure_anchors({"referents": referents, "coref": coref}, packet)
    for who, fig in list(cast_map.items()):
        if (
            fig["status"] != "present"
            or referents[who].get("category") != "CREATURE"
            or who not in seen_present
            or who in parties
        ):
            continue
        found = anchors.get(who, [])
        if not found:
            del cast_map[who]
            if not any(who in (r.get("members") or []) for r in referents.values()):
                del referents[who]
        elif not _is_narrated(found, adapter) and not any(map(adapter.is_pointed_at, found)):
            at = [max(s, min(e, ln)) for ln, _ in found]
            cast_map[who] = {
                "ref": who, "status": "mentioned", "source": "code", "basis": [min(at), max(at)],
            }


def _presence_warnings(
    record: dict[str, Any],
    packet: ScenePacket,
    adapter: CantoAdapter,
    prior_speech_by_qid: dict[str, dict[str, Any]],
) -> list[Violation]:
    """Doubtful `cast` entries: `present` figures that nothing in this scene's narration puts on
    stage, and narrated figures the model left out, which code entered as `mentioned`.

    A figure that has spoken or been addressed may stand by silently, so speech parties of this
    or any earlier scene are exempt; what remains is typically a beast or a spoken-of figure
    carried forward from the scene where it appeared. A `CREATURE` the speech points at is on
    stage; one that merely lingers from an earlier scene is settled by `_settle_departed_beasts`.
    """
    s, e = packet.scene
    parties = {"Dante"}
    for sp in (*prior_speech_by_qid.values(), *record["speech"]):
        parties.update((sp.get("speaker"), sp.get("addressee")))

    anchors = _figure_anchors(record, packet)

    out: list[Violation] = []
    for fig in record["cast"]:
        who = fig["ref"]
        if fig["status"] == "mentioned" and fig["source"] == "code":
            if _is_narrated(anchors.get(who, []), adapter):
                out.append(
                    Violation(
                        fig["basis"][0],
                        "cast_filled",
                        f"scene {s}-{e}: the narration refers to {who!r}, which `cast` leaves out. "
                        "Add it as `present` if it is bodily on stage, else as `mentioned`",
                    )
                )
            continue
        if fig["status"] != "present" or fig["source"] != "llm" or who in parties:
            continue
        found = anchors.get(who, [])
        if not found:
            why = "nothing in this scene refers to it; omit it from `cast` if it is no longer on stage"
        elif not _is_narrated(found, adapter):
            if record["referents"][who].get("category") == "CREATURE" and any(
                map(adapter.is_pointed_at, found)
            ):
                continue
            why = "only direct speech refers to it here; use `mentioned` if it is merely spoken of"
        else:
            continue
        out.append(
            Violation(
                s,
                "cast_presence",
                f"scene {s}-{e}: {who!r} is `present`, but {why}. Keep `present` if it is bodily there",
            )
        )
    return out


# Kinds of declared referents that later scenes of the canto may name again.
REUSABLE_KINDS = frozenset({"individual", "class", "generic", "place"})


def _format_known_referents(
    packet: ScenePacket,
    carried_present: list[str],
    prior_referents: dict[str, dict[str, Any]],
    introduced: dict[str, tuple[int, str]] | None = None,
) -> tuple[dict[str, dict[str, Any]], str]:
    """The candidate list of a scene: the canto's named entities, then every figure, group and
    place that an earlier scene declared, with where it was `introduced`.

    Left out are referents bound to one scene (simile vehicles, deictic labels) and sets, which
    are declared together with their members.
    """
    pool: dict[str, dict[str, Any]] = {
        "Dante": {
            "canonical": "Dante",
            "category": "PERSON",
            "kind": "individual",
            "members": None,
            "source": "code",
        }
    }
    for m in packet.canto_entities:
        if m.canonical not in pool:
            pool[m.canonical] = {
                "canonical": m.canonical,
                "category": m.category,
                "kind": default_entity_kind(m.canonical, m.category),
                "members": None,
                "source": "code",
            }
    for ref_id in carried_present:
        if ref_id not in pool and ref_id in prior_referents:
            pool[ref_id] = dict(prior_referents[ref_id])
    for ref_id, entry in prior_referents.items():
        if ref_id not in pool and entry.get("kind") in REUSABLE_KINDS and not is_deictic(ref_id):
            pool[ref_id] = dict(entry)

    gloss_map = {g.canonical: g for g in packet.canto_entity_glosses}
    in_scene_ids = {m.canonical for m in packet.scene_entities}

    lines = []
    for ref_id, entry in pool.items():
        g = gloss_map.get(ref_id)
        desc = f" — {g.en}: {g.gloss}" if g else ""
        here = " [IN THIS SCENE]" if ref_id in in_scene_ids else ""
        cat = entry["category"] or entry["kind"]
        if entry["source"] == "llm" and ref_id in (introduced or {}):
            line, words = introduced[ref_id]
            desc = f" — introduced at line {line}" + (f": {words!r}" if words else "")
        lines.append(
            f"  - {json.dumps(ref_id, ensure_ascii=False)} ({cat}, kind={entry['kind']}){here}{desc}"
        )
    return pool, "\n".join(lines)


def _normalize_ref_id(
    raw_ref: Any,
    referents: dict[str, dict[str, Any]],
    known_pool: dict[str, dict[str, Any]],
) -> str:
    if not isinstance(raw_ref, str):
        return ""
    s = norm_label(raw_ref)
    if s in SPECIAL_REFS or s in (UNATTRIBUTED, NO_ADDRESSEE):
        return s
    if s.lower() in ("(inanimate)", "inanimate", "non-person", "(impersonal)", "impersonal"):
        return NON_PERSON_REF
    if s.lower() in ("unknown", "(unknown)"):
        return UNKNOWN
    if s in referents:
        return s
    if s in known_pool:
        referents[s] = dict(known_pool[s])
        return s
    fk = fold_key(s)
    for existing in referents:
        if fold_key(existing) == fk:
            return existing
    for existing, entry in known_pool.items():
        if fold_key(existing) == fk:
            referents[existing] = dict(entry)
            return existing
    return s


def _clamp_basis(raw_basis: Any, s: int, e: int) -> list[int]:
    if isinstance(raw_basis, (list, tuple)) and len(raw_basis) >= 2:
        try:
            a, b = int(raw_basis[0]), int(raw_basis[1])
            if a > b:
                a, b = b, a
            a = max(s, min(e, a))
            b = max(a, min(e, b))
            return [a, b]
        except (TypeError, ValueError):
            pass
    elif isinstance(raw_basis, int):
        a = max(s, min(e, raw_basis))
        return [a, a]
    return [s, e]


def _coerce_slot_map(raw: Any) -> dict[str, Any]:
    """Accept either a JSON object `{"7.2": "Selva oscura"}` or a list of objects
    `[{"coord"|"key"|"id"|"slot": "7.2", "ref"|"resolves"|"target": "Selva oscura"}]`."""
    if isinstance(raw, dict):
        return {str(k): v for k, v in raw.items()}
    out: dict[str, Any] = {}
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            k = item.get("key") or item.get("coord") or item.get("slot") or item.get("id")
            v = item.get("ref") or item.get("resolves") or item.get("target") or item.get("who")
            if isinstance(k, list):
                if len(k) == 3:
                    k = f"{k[0]}.{k[1]}.{k[2]}"
                elif len(k) == 2:
                    k = f"{k[0]}.{k[1]}"
                elif len(k) == 4:
                    k = f"{k[0]}.{k[1]}-{k[2]}.{k[3]}"
            if k is not None and v is not None:
                out[str(k)] = v
    return out


def _coerce_cast_entries(raw: Any) -> list[tuple[str, Any]]:
    """Accept `"cast"` either as a dict `{"Dante": {"status": "present", "basis": [1, 12]}}`
    or as a list `[{"ref"|"id"|"who"|"canonical"|"name": "Dante", "status": "present", ...}]`."""
    if isinstance(raw, dict):
        # Also tolerate `{"present": [...], "mentioned": [...]}` grouping!
        if set(raw.keys()) <= {"present", "mentioned"} and all(
            isinstance(v, list) for v in raw.values()
        ):
            grouped: list[tuple[str, Any]] = []
            for st_key in ("present", "mentioned"):
                for item in raw.get(st_key) or []:
                    if isinstance(item, str):
                        grouped.append((item, {"status": st_key}))
                    elif isinstance(item, dict):
                        who = (
                            item.get("ref")
                            or item.get("id")
                            or item.get("who")
                            or item.get("canonical")
                            or item.get("name")
                        )
                        if isinstance(who, str):
                            grouped.append((who, {**item, "status": item.get("status", st_key)}))
            return grouped
        return [(str(k), v) for k, v in raw.items()]
    out: list[tuple[str, Any]] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                out.append((item, "present"))
            elif isinstance(item, dict):
                who = (
                    item.get("ref")
                    or item.get("id")
                    or item.get("who")
                    or item.get("canonical")
                    or item.get("name")
                )
                if isinstance(who, str) and who.strip():
                    out.append((who, item))
    return out


def _coerce_speech_map(raw: Any) -> dict[str, dict[str, Any]]:
    """Accept `"speech"` either as `{"1:65": {...}}` or `[{"quote_id"|"id": "1:65", ...}]`."""
    if isinstance(raw, dict):
        return {str(k): v for k, v in raw.items() if isinstance(v, dict)}
    out: dict[str, dict[str, Any]] = {}
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            qid = item.get("quote_id") or item.get("id")
            if isinstance(qid, str) and qid.strip():
                out[qid.strip()] = item
    return out


def _assemble_turn2a(
    draft_obj: dict[str, Any],
    packet: ScenePacket,
    adapter: CantoAdapter,
    known_pool: dict[str, dict[str, Any]],
    reading: str,
    is_first_scene_of_canto: bool,
    carried_present: list[str],
    prior_speech_by_qid: dict[str, dict[str, Any]],
    prior_referents: dict[str, dict[str, Any]],
    *,
    seen_present: Collection[str] = (),
    initial_relations: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Deterministically normalize & enrich a Coref JSON draft; return `(record, problems)`."""
    s, e = packet.scene

    referents: dict[str, dict[str, Any]] = {}
    for m in (*packet.scene_entities, *packet.overlapping_entities):
        if m.canonical not in referents:
            referents[m.canonical] = {
                "canonical": m.canonical,
                "category": m.category,
                "kind": default_entity_kind(m.canonical, m.category),
                "members": None,
                "source": "code",
            }
    for item in packet.case_items:
        if item.pre_ref and item.pre_ref not in referents:
            _normalize_ref_id(item.pre_ref, referents, known_pool)
    for item in packet.pro_drop_items:
        if item.pre_ref and item.pre_ref not in (*referents, NON_PERSON_REF):
            _normalize_ref_id(item.pre_ref, referents, known_pool)

    enclosing_present: list[str] = []
    for qc in packet.active_prior_quotes:
        prev_sp = prior_speech_by_qid.get(qc.span.quote_id)
        if prev_sp:
            for party in (prev_sp.get("speaker"), prev_sp.get("addressee")):
                if party and party not in (UNATTRIBUTED, NO_ADDRESSEE):
                    if party not in referents:
                        if party in prior_referents:
                            referents[party] = dict(prior_referents[party])
                        else:
                            _normalize_ref_id(party, referents, known_pool)
                    if party in referents and is_cast_eligible(referents[party]):
                        if party not in enclosing_present:
                            enclosing_present.append(party)

    for nr in draft_obj.get("new_referents") or []:
        if not isinstance(nr, dict):
            continue
        raw_id = nr.get("id") or nr.get("canonical")
        if not isinstance(raw_id, str) or not raw_id.strip():
            continue
        ref_id = _normalize_ref_id(raw_id, referents, known_pool)
        if not ref_id or ref_id in SPECIAL_REFS or ref_id in (UNATTRIBUTED, NO_ADDRESSEE):
            continue
        kind = str(nr.get("kind") or "individual").strip()
        if kind not in KINDS:
            kind = "individual"
        raw_members = nr.get("members")
        members: list[str] | None = None
        if kind == "set" and isinstance(raw_members, list):
            members = [
                _normalize_ref_id(m, referents, known_pool)
                for m in raw_members
                if isinstance(m, str) and m.strip()
            ]
            for m in members:
                if m not in referents and m not in SPECIAL_REFS:
                    referents[m] = {
                        "canonical": m,
                        "category": None,
                        "kind": "individual",
                        "members": None,
                        "source": "llm",
                    }
        if ref_id in referents:
            cat = referents[ref_id].get("category")
            if kind in CATEGORY_ALLOWED_KINDS.get(cat, frozenset()):
                referents[ref_id]["kind"] = kind
                if kind == "set" and members:
                    referents[ref_id]["members"] = members
        else:
            referents[ref_id] = {
                "canonical": ref_id,
                "category": None,
                "kind": kind,
                "members": members if kind == "set" else None,
                "source": "llm",
            }

    def ensure_referent(raw_val: Any, default_kind: str | None = None) -> str:
        rid = _normalize_ref_id(raw_val, referents, known_pool)
        if (
            rid
            and rid not in SPECIAL_REFS
            and rid not in (UNATTRIBUTED, NO_ADDRESSEE)
            and rid not in referents
        ):
            if "," in rid:
                parts = [ensure_referent(p.strip()) for p in rid.split(",") if p.strip()]
                parts = [p for p in parts if p in referents and referents[p].get("kind") is not None]
                if len(parts) >= 2:
                    referents[rid] = {
                        "canonical": rid,
                        "category": None,
                        "kind": "set",
                        "members": parts,
                        "source": "llm",
                    }
                    return rid
            # Keep `kind=default_kind` (`None` when undeclared so validation prompts the model
            # to declare its kind explicitly instead of silently guessing `individual`!).
            referents[rid] = {
                "canonical": rid,
                "category": None,
                "kind": default_kind,
                "members": None,
                "source": "llm",
            }
        return rid

    # Coref. Slots that follow a quote's speaker or addressee wait until `speech` is settled.
    coref: list[dict[str, Any]] = []
    draft_case = _coerce_slot_map(draft_obj.get("case"))
    for item in packet.case_items:
        key = f"{item.coord[0]}.{item.coord[1]}.{item.coord[2]}"
        if item.pre_ref:
            coref.append({
                "slot_type": "case",
                "coord": list(item.coord),
                "ref": item.pre_ref,
                "source": "code",
            })
        elif item.quote_party is None and key in draft_case:
            ref = ensure_referent(draft_case[key], default_kind=None)
            if ref:
                coref.append({
                    "slot_type": "case",
                    "coord": list(item.coord),
                    "ref": ref,
                    "source": "llm",
                })

    draft_pro = _coerce_slot_map(draft_obj.get("pro_drop"))
    for item in packet.pro_drop_items:
        key = f"{item.coord[0]}.{item.coord[1]}"
        if item.pre_ref:
            coref.append({
                "slot_type": "pro_drop",
                "coord": list(item.coord),
                "ref": item.pre_ref,
                "source": "code",
            })
        elif item.quote_party is None and key in draft_pro:
            ref = ensure_referent(draft_pro[key], default_kind=None)
            if ref:
                coref.append({
                    "slot_type": "pro_drop",
                    "coord": list(item.coord),
                    "ref": ref,
                    "source": "llm",
                })

    valid_np_by_key = {
        f"{it.coord[0]}.{it.coord[1]}-{it.coord[2]}.{it.coord[3]}": it
        for it in packet.all_role_np_items
    }
    draft_np = _coerce_slot_map(draft_obj.get("role_np"))
    for key, raw_target in draft_np.items():
        np_it = valid_np_by_key.get(str(key))
        if np_it is None or not raw_target:
            continue
        ref = ensure_referent(raw_target, default_kind=None)
        if ref and ref not in SPECIAL_REFS and ref not in (UNATTRIBUTED, NO_ADDRESSEE):
            coref.append({
                "slot_type": "role_np",
                "coord": list(np_it.coord),
                "surface": np_it.text,
                "ref": ref,
                "source": "llm",
            })

    # Setting
    raw_settings = draft_obj.get("setting")
    if isinstance(raw_settings, dict):
        raw_settings = [raw_settings]
    settings: list[dict[str, Any]] = []
    if isinstance(raw_settings, list):
        for st in raw_settings:
            if not isinstance(st, dict):
                continue
            mode = str(st.get("mode") or "").strip().lower()
            surf = norm_label(str(st.get("surface") or ""))
            if mode == "carry" or surf == "-":
                settings.append({
                    "mode": "carry",
                    "ref": None,
                    "surface": "-",
                    "en": "-",
                    "basis": _clamp_basis(st.get("basis"), s, e),
                })
            else:
                raw_sref = st.get("ref")
                sref: str | None = None
                if isinstance(raw_sref, str) and raw_sref.strip() and raw_sref.lower() != "null":
                    cand_sref = ensure_referent(raw_sref, default_kind="place")
                    if cand_sref in referents:
                        sref = cand_sref
                det_en = adapter.place_gloss_en(sref, surf)
                en = det_en or norm_label(str(st.get("en") or "")) or surf
                settings.append({
                    "mode": "explicit",
                    "ref": sref,
                    "surface": surf,
                    "en": en,
                    "basis": _clamp_basis(st.get("basis"), s, e),
                })
    if any(st["mode"] == "explicit" for st in settings):
        settings = [st for st in settings if st["mode"] == "explicit"]
    if not settings and not (is_first_scene_of_canto and packet.canto == 1 and packet.canticle != "paradiso"):
        settings.append({"mode": "carry", "ref": None, "surface": "-", "en": "-", "basis": [s, e]})

    # Cast (accept both dict and list forms mechanically!)
    cast_map: dict[str, dict[str, Any]] = {}
    for raw_who, info in _coerce_cast_entries(draft_obj.get("cast")):
        who = _normalize_ref_id(raw_who, referents, known_pool)
        if who not in referents:
            continue
        members = (referents[who].get("members") or []) if referents[who].get("kind") == "set" else [who]
        status = "mentioned"
        basis = [s, e]
        if isinstance(info, str):
            status = info.strip().lower()
        elif isinstance(info, dict):
            status = str(info.get("status") or "mentioned").strip().lower()
            basis = _clamp_basis(info.get("basis"), s, e)
        if status not in ("present", "mentioned"):
            status = "mentioned"
        for m_id in members:
            if m_id in referents and is_cast_eligible(referents[m_id]):
                cast_map[m_id] = {
                    "ref": m_id,
                    "status": status,
                    "source": "llm",
                    "basis": basis,
                }

    for party in enclosing_present:
        if party not in cast_map or cast_map[party]["status"] != "present":
            cast_map[party] = {
                "ref": party,
                "status": "present",
                "source": "code",
                "basis": [s, e],
            }

    if settings and settings[0]["mode"] == "carry":
        for prev_p in carried_present:
            if prev_p == "Dante" and prev_p not in cast_map and prev_p in known_pool:
                _normalize_ref_id("Dante", referents, known_pool)
                cast_map["Dante"] = {
                    "ref": "Dante",
                    "status": "present",
                    "source": "code",
                    "basis": [s, e],
                }

    # Speech attribution (`QuoteFrame` syntax first -> LLM fallback)
    draft_speech = _coerce_speech_map(draft_obj.get("speech"))
    parties = {p for sp in prior_speech_by_qid.values() for p in (sp["speaker"], sp["addressee"])}
    parties.update(
        _normalize_ref_id(sp.get(k), referents, known_pool)
        for sp in draft_speech.values()
        for k in ("speaker", "addressee")
    )
    _settle_departed_beasts(cast_map, referents, coref, packet, adapter, seen_present, parties)
    present_now = [who for who, c in cast_map.items() if c["status"] == "present"]
    running_quotes = dict(prior_speech_by_qid)
    speech_records: list[dict[str, Any]] = []

    def is_person_ref(rid: str) -> bool:
        return rid in referents and is_cast_eligible(referents[rid])

    def fill_quote_slots(qid: str) -> None:
        """Fill the 1st/2nd person singular slots of quote `qid` from its parties, unless the
        model names someone else. A slot with neither stays missing for the validator."""
        for slot_type, items, draft in (
            ("case", packet.case_items, draft_case),
            ("pro_drop", packet.pro_drop_items, draft_pro),
        ):
            for item in items:
                if item.enclosing_quote_id != qid or item.quote_party is None:
                    continue
                key = ".".join(map(str, item.coord))
                party = quote_party_ref(item, running_quotes)
                ref = ensure_referent(draft[key], default_kind=None) if draft.get(key) else ""
                src = "llm"
                if not ref or ref == party:
                    ref, src = party, "speech"
                if ref:
                    coref.append(
                        {"slot_type": slot_type, "coord": list(item.coord), "ref": ref, "source": src}
                    )

    for qc in packet.active_prior_quotes:
        fill_quote_slots(qc.span.quote_id)

    for qc in packet.starting_quotes:
        qid = qc.span.quote_id
        nar = adapter.narrow_quote(
            qc,
            coref_entries=coref,
            resolved_quotes=running_quotes,
            eligible_person_fn=is_person_ref,
            present_cast=present_now,
            allow_inside_1p=False,  # those slots follow the speaker, so they are no evidence for it
        )
        llm_sp = draft_speech.get(qid) if isinstance(draft_speech.get(qid), dict) else {}

        spk = nar["speaker"]
        spk_src = nar["speaker_source"]
        sig = nar["signal"]
        if spk is None:
            cand_spk = ensure_referent(llm_sp.get("speaker", UNATTRIBUTED))
            if cand_spk and cand_spk != UNATTRIBUTED and is_person_ref(cand_spk):
                spk = cand_spk
                spk_src = "llm"
                sig = "llm"
            else:
                spk = UNATTRIBUTED
                spk_src = "none"
                sig = "none"

        addr = nar["addressee"]
        addr_src = nar["addressee_source"]
        if nar["addressee_signal"] in ("vocative", "present"):
            # Weaker than the model's own answer: a speech may call on someone it is not addressed
            # to, and every 2nd person slot of the quote follows this field.
            cand_addr = ensure_referent(llm_sp.get("addressee", NO_ADDRESSEE))
            if is_person_ref(cand_addr) and cand_addr not in (spk, addr):
                addr = cand_addr
                addr_src = "llm"
        if addr is None and is_person_ref(
            cand_addr := ensure_referent(llm_sp.get("addressee", NO_ADDRESSEE))
        ) and cand_addr != spk:
            addr = cand_addr
            addr_src = "llm"
        if addr is None and spk != UNATTRIBUTED:
            others = [
                p for p in dict.fromkeys([*present_now, *enclosing_present]) if p != spk and is_person_ref(p)
            ]
            if len(others) == 1:
                addr = others[0]
                addr_src = "code"
        if addr is None:
            addr = NO_ADDRESSEE
            addr_src = "none"

        default_basis = [max(s, min(e, qc.span.start_line)), max(s, min(e, qc.span.end_line))]
        basis = _clamp_basis(llm_sp.get("basis"), s, e) if llm_sp.get("basis") else default_basis
        sp_rec = {
            "quote_id": qid,
            "speaker": spk,
            "speaker_source": spk_src,
            "signal": sig,
            "addressee": addr,
            "addressee_source": addr_src,
            "basis": basis,
        }
        speech_records.append(sp_rec)
        running_quotes[qid] = sp_rec
        fill_quote_slots(qid)

        if spk != UNATTRIBUTED and is_person_ref(spk):
            if spk not in cast_map or cast_map[spk]["status"] != "present":
                cast_map[spk] = {"ref": spk, "status": "present", "source": "code", "basis": basis}
            if spk not in present_now:
                present_now.append(spk)
        if addr != NO_ADDRESSEE and is_person_ref(addr) and addr not in cast_map:
            cast_map[addr] = {"ref": addr, "status": "present", "source": "code", "basis": basis}

    has_narrator_dante = any(
        it.pre_ref == "Dante" for it in (*packet.case_items, *packet.pro_drop_items)
    )
    if has_narrator_dante and "Dante" in referents and "Dante" not in cast_map:
        cast_map["Dante"] = {"ref": "Dante", "status": "present", "source": "code", "basis": [s, e]}

    coref.sort(key=lambda c: (("case", "pro_drop", "role_np").index(c["slot_type"]), c["coord"]))

    # Figures the scene involves but the model left out of `cast`.
    partial = {"referents": referents, "coref": coref, "speech": speech_records}
    anchors = _figure_anchors(partial, packet)
    for who in sorted(required_cast(partial, packet, prior_speech_by_qid) - cast_map.keys()):
        at = [max(s, min(e, ln)) for ln, _ in anchors.get(who, [])] or [s, e]
        cast_map[who] = {
            "ref": who, "status": "mentioned", "source": "code", "basis": [min(at), max(at)],
        }

    cast_list = list(cast_map.values())
    cohort_list = [
        {"ref": fig["ref"], "source": "code", "basis": fig["basis"]}
        for fig in cast_list
        if fig["status"] == "present" and is_cohort_candidate(referents[fig["ref"]])
    ]

    record: dict[str, Any] = {
        "scene": [s, e],
        "title": packet.title,
        "reading": reading,
        "referents": referents,
        "coref": coref,
        "setting": settings,
        "cast": cast_list,
        "speech": speech_records,
        "cohort": cohort_list,
        "relations": initial_relations,
    }
    viols = scene_violations(
        record,
        packet,
        is_first_scene_of_canto=is_first_scene_of_canto,
        prior_speech_by_qid=prior_speech_by_qid,
        require_relations=(initial_relations is not None),
    )
    return record, [v.detail for v in viols]


class CorefAdapter:
    """Harness `LayerAdapter` for Stage A Pass 1 (referents, coref, setting, speech, cast)."""

    name = "interpret_coref"

    def __init__(
        self,
        *,
        root: Path = INTERPRETATIONS_DIR,
        scene_dir: Path = SCENE_DIR,
        seed_v1_reading: bool = True,
    ):
        self.root = Path(root)
        self.scene_dir = Path(scene_dir)
        self.seed_v1_reading = seed_v1_reading

    def system_prompt(self) -> str:
        return PROMPTS["Coref System Prompt"]

    def prompt_digest(self) -> str:
        return PROMPTS.digest()

    def summarize_value(self, value: dict[str, Any]) -> str:
        return (
            f"{len(value['referents'])} refs, {len(value['coref'])} coref, "
            f"{len(value['cast'])} cast"
        )

    def load_canto(self, canticle: str, canto: int, *, force: bool = False) -> CantoContext:
        canto_title, scenes = load_scenes(canticle, canto)
        adapter = CantoAdapter(canticle, canto, scenes)
        s_hash = scenes_file_hash(canticle, canto, self.scene_dir)
        state = _CantoState(
            canticle=canticle,
            canto=canto,
            canto_title=canto_title,
            scenes=scenes,
            adapter=adapter,
            corpus_hashes=adapter.canto.hashes(),
            scenes_hash=s_hash,
            root=self.root,
            readings_by_scene=(
                load_clean_v1_readings(canticle, canto) if self.seed_v1_reading else {}
            ),
        )

        path = interpretation_path(canticle, canto, self.root)
        if path.exists():
            existing = load_interpretation(canticle, canto, root=self.root)
            if existing.scenes_hash == s_hash:
                for rec in existing.scenes:
                    key = (rec["scene"][0], rec["scene"][1])
                    state.records_by_scene[key] = rec
                    if str(rec.get("reading", "")).strip():
                        state.readings_by_scene.setdefault(key, rec["reading"])

        units: list[UnitSpec] = []
        settled: set[str] = set()
        for idx, (s, e, stitle) in enumerate(scenes):
            if (s, e) not in state.readings_by_scene:
                raise ValueError(
                    f"{canticle} {canto:02d} scene {s}-{e}: missing deliberation reading "
                    "(run with 03-reading present or --fresh-reading first)"
                )
            pkt = adapter.scene_packet(s, e, stitle)
            u = UnitSpec(canticle, canto, s, e, payload=(state, pkt, idx))
            units.append(u)
            if not force and (s, e) in state.records_by_scene:
                rec = state.records_by_scene[(s, e)]
                _, _, prior_speech, _ = state.prior_carry_before(s, e)
                viols = scene_violations(
                    rec,
                    pkt,
                    is_first_scene_of_canto=(idx == 0),
                    prior_speech_by_qid=prior_speech,
                    require_relations=False,
                )
                if not viols:
                    settled.add(u.unit_id)

        nos = [ln.no for ln in adapter.canto.lines()]
        return CantoContext(canticle, canto, nos, units, settled_units=settled, state=state)

    def build_user_prompt(self, unit: UnitSpec, current: Any | None, feedback: str | None) -> str:
        state, pkt, _idx = unit.payload
        s, e = pkt.scene
        carried_setting, carried_present, prior_speech, prior_refs = state.prior_carry_before(s, e)
        _, known_pool_text = _format_known_referents(
            pkt, carried_present, prior_refs, state.introduced_before(s, e)
        )
        reading = state.readings_by_scene[(s, e)]
        slots = [("case", it) for it in pkt.case_items] + [("pro_drop", it) for it in pkt.pro_drop_items]
        resolve, _, _ = state.adapter.build_token_resolver([
            *state.coref_before(s, e),
            *(
                {"slot_type": st, "coord": it.coord, "ref": ref}
                for st, it in slots
                if (ref := quote_party_ref(it, prior_speech))
            ),
        ])

        def syntax_note(text: str) -> str:
            return f"\n      syntax: {text}" if text else ""

        fixed_notes: list[str] = []
        res_case_lines: list[str] = []
        for item in pkt.case_items:
            key = f"{item.coord[0]}.{item.coord[1]}.{item.coord[2]}"
            q_note = f", in quote {item.enclosing_quote_id}" if item.enclosing_quote_id else ""
            feats = " ".join(x for x in (item.person, item.number, item.gender) if x)
            if item.quote_party:
                continue
            if item.pre_ref:
                fixed_notes.append(f"case {key} ({item.word!r}) = {item.pre_ref!r}")
            else:
                res_case_lines.append(
                    f"  - {json.dumps(key)}: line {item.coord[0]} token {item.coord[1]} {item.word!r} "
                    f"(lemma={item.lemma!r}, case={item.case}"
                    + (f", {feats}" if feats else "")
                    + f"{q_note})"
                    + syntax_note(_case_syntax(state.adapter, item, resolve))
                )

        res_pro_lines: list[str] = []
        for item in pkt.pro_drop_items:
            key = f"{item.coord[0]}.{item.coord[1]}"
            q_note = f", in quote {item.enclosing_quote_id}" if item.enclosing_quote_id else ""
            if item.quote_party:
                continue
            if item.pre_ref:
                fixed_notes.append(f"pro_drop {key} ({item.word!r}) = {item.pre_ref!r}")
            else:
                res_pro_lines.append(
                    f"  - {json.dumps(key)}: line {item.coord[0]} token {item.coord[1]} verb {item.word!r} "
                    f"(lemma={item.lemma!r}, subject features={item.features!r}{q_note})"
                    + syntax_note(_pro_drop_syntax(state.adapter, item.coord, resolve))
                )

        party_slots: dict[tuple[str, str], list[str]] = {}
        for st, it in slots:
            if it.quote_party:
                party_slots.setdefault((it.enclosing_quote_id, it.quote_party), []).append(
                    f"{st} {'.'.join(map(str, it.coord))} {it.word!r}"
                )
        party_lines = [
            f"  - {party} of {json.dumps(qid)}"
            + (f" (={prior_speech[qid][party]!r})" if qid in prior_speech else "")
            + f": {', '.join(found)}"
            for (qid, party), found in party_slots.items()
        ]

        np_lines = [
            f"  - {json.dumps(f'{it.coord[0]}.{it.coord[1]}-{it.coord[2]}.{it.coord[3]}')}: "
            f"{it.text!r} (head={it.head_word!r}, role={it.deprel})"
            + (" [MANDATORY VOCATIVE]" if it.mandatory else "")
            for it in pkt.role_np_items
        ]

        quote_lines = [
            f"  - {json.dumps(qc.span.quote_id)}: lines {qc.span.start_line}-{qc.span.end_line} "
            + (f"(resumes {qc.resumes_quote_id})" if qc.resumes_quote_id else "(starts here)")
            for qc in pkt.starting_quotes
        ]

        active_prior = [
            f"{prior_speech[qc.span.quote_id]['quote_id']} "
            f"(speaker={prior_speech[qc.span.quote_id]['speaker']!r}, "
            f"addressee={prior_speech[qc.span.quote_id]['addressee']!r})"
            for qc in pkt.active_prior_quotes
            if qc.span.quote_id in prior_speech
        ]
        prior_q_line = (
            f"\nActive continuing speech from earlier scene (keep on-stage parties `present`): {', '.join(active_prior)}"
            if active_prior
            else ""
        )
        lex_notes = _render_lexical_notes(pkt)
        lex_block = f"\n{lex_notes}\n" if lex_notes else ""

        parts = [
            PROMPTS["Coref User Prompt"],
            f'\nCanto: {pkt.canticle} {pkt.canto} — "{state.canto_title}"',
            f'Scene: lines {s}-{e} — "{pkt.title}"',
            f"\nConstituent-bracketed Italian text (lines {pkt.unit_range[0]}-{pkt.unit_range[1]}):\n```text\n{_render_verse_context(pkt)}\n```{lex_block}",
            f"\nScene reading:\n{reading}",
            f"\nKnown candidate referents:\n{known_pool_text}",
            f"\nCarry from previous scene: setting={carried_setting!r}, was present={carried_present or ['(none)']} "
            f"(candidates only — re-decide each one for this scene){prior_q_line}",
            f"\nAlready resolved by code (do NOT repeat):\n  {'; '.join(fixed_notes) if fixed_notes else '(none)'}",
            "\nResidual `case` slots to resolve (every key required):\n"
            + ("\n".join(res_case_lines) if res_case_lines else "  (none — emit {})"),
            "\nResidual `pro_drop` slots to resolve (every key required):\n"
            + ("\n".join(res_pro_lines) if res_pro_lines else "  (none — emit {})"),
            "\nFirst/second person singular slots inside quotes, filled from `speech` "
            "(list one in `case` / `pro_drop` only if it refers to someone else):\n"
            + ("\n".join(party_lines) if party_lines else "  (none)"),
            "\nCandidate `role_np` spans (selective — animate/person/creature/group/place only; mandatory vocatives required):\n"
            + ("\n".join(np_lines) if np_lines else "  (none — emit {})"),
            "\nQuotes starting in this scene (`speech`):\n"
            + ("\n".join(quote_lines) if quote_lines else "  (none — emit {})"),
        ]
        if feedback:
            parts.append("\n" + feedback)
        return "\n".join(parts)

    def parse(self, text: str, unit: UnitSpec) -> tuple[dict[str, Any] | None, str]:
        obj = _extract_json_obj(text)
        if obj is None:
            return None, "Expected a single JSON object with keys new_referents, case, pro_drop, role_np, setting, speech, cast."
        state, pkt, idx = unit.payload
        s, e = pkt.scene
        carried_setting, carried_present, prior_speech, prior_refs = state.prior_carry_before(s, e)
        known_pool, _ = _format_known_referents(pkt, carried_present, prior_refs)
        # If relations can be deterministically settled to `[]` right away (<2 refs or 0 skels),
        # keep `initial_relations=None` unless trivial; `RelationsAdapter` handles deterministic settle.
        record, _ = _assemble_turn2a(
            obj,
            pkt,
            state.adapter,
            known_pool,
            state.readings_by_scene[(s, e)],
            idx == 0,
            carried_present,
            prior_speech,
            prior_refs,
            seen_present=state.present_before(s, e),
            initial_relations=None,
        )
        return record, ""

    def validate(
        self, value: dict[str, Any], unit: UnitSpec
    ) -> tuple[Sequence[Violation], Sequence[Violation]]:
        state, pkt, idx = unit.payload
        s, e = pkt.scene
        _, _, prior_speech, _ = state.prior_carry_before(s, e)
        hard = scene_violations(
            value,
            pkt,
            is_first_scene_of_canto=(idx == 0),
            prior_speech_by_qid=prior_speech,
            require_relations=False,
        )
        if hard:
            return hard, []
        soft = _presence_warnings(value, pkt, state.adapter, prior_speech)
        return [], state.first_time(pkt.scene, soft)

    def save_unit(self, ctx: CantoContext, unit: UnitSpec, result: UnitRunResult) -> None:
        if not result.passed or result.value is None:
            return
        state, pkt, _idx = unit.payload
        state.records_by_scene[pkt.scene] = result.value
        state.flush_to_disk()


# --- Pass 2: Skeleton-anchored binary relations (`RelationsAdapter`) -----------------

def _parse_and_filter_relations(
    draft_obj: dict[str, Any],
    packet: ScenePacket,
    referents: dict[str, dict[str, Any]],
    known_pool: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[Violation]]:
    s, e = packet.scene
    where = f"scene {s}-{e}"
    valid_skels = {sk.coord for sk in packet.skel_items}
    raw_rels = draft_obj.get("relations")
    if not isinstance(raw_rels, list):
        return [], [Violation(s, "relations", f"{where}: JSON must contain a `relations` list")]

    good: list[dict[str, Any]] = []
    problems: list[Violation] = []
    seen: set[tuple[int, int, str, str, str]] = set()

    for idx, r in enumerate(raw_rels):
        if not isinstance(r, dict):
            problems.append(Violation(s, "relations", f"{where}: relations[{idx}] is not an object"))
            continue
        raw_sk = r.get("skel")
        if not isinstance(raw_sk, (list, tuple)) or len(raw_sk) != 2:
            problems.append(Violation(s, "relations", f"{where}: relations[{idx}] invalid `skel` {raw_sk!r}"))
            continue
        try:
            sk_pos = (int(raw_sk[0]), int(raw_sk[1]))
        except (TypeError, ValueError):
            problems.append(Violation(s, "relations", f"{where}: relations[{idx}] non-integer `skel` {raw_sk!r}"))
            continue
        ln = max(s, min(e, sk_pos[0]))
        if sk_pos not in valid_skels:
            problems.append(
                Violation(
                    ln,
                    "skel",
                    f"{where}: relations[{idx}] `skel` {list(sk_pos)} is not in scene predicates {sorted(map(list, valid_skels))}",
                )
            )
            continue
        pred = str(r.get("predicate") or "").strip()
        if pred not in PREDICATES:
            problems.append(
                Violation(ln, "predicate", f"{where}: relations[{idx}] predicate {pred!r} not in closed vocabulary")
            )
            continue
        frame = str(r.get("frame") or "").strip()
        if frame not in FRAMES:
            problems.append(
                Violation(ln, "frame", f"{where}: relations[{idx}] frame {frame!r} not in {sorted(FRAMES)}")
            )
            continue
        # Look up strictly against the scene's closed referents (snap by fold_key only to existing scene refs).
        figures = [k for k, entry in referents.items() if is_relation_eligible(entry, packet.addressed_places)]
        raw_subj = norm_label(str(r.get("subj") or ""))
        raw_obj = norm_label(str(r.get("obj") or ""))
        subj = next((k for k in figures if k == raw_subj or fold_key(k) == fold_key(raw_subj)), "")
        obj = next((k for k in figures if k == raw_obj or fold_key(k) == fold_key(raw_obj)), "")
        if not subj:
            problems.append(
                Violation(ln, "subj", f"{where}: relations[{idx}] subj {r.get('subj')!r} not in closed scene referents {sorted(figures)}")
            )
            continue
        if not obj:
            problems.append(
                Violation(ln, "obj", f"{where}: relations[{idx}] obj {r.get('obj')!r} not in closed scene referents {sorted(figures)}")
            )
            continue
        if subj == obj:
            problems.append(
                Violation(ln, "self_edge", f"{where}: relations[{idx}] self-edge subj == obj == {subj!r} is forbidden")
            )
            continue
        # Only a simile spans more than its predicate; elsewhere models tend to cite the whole scene.
        if frame == "simile" and r.get("lines"):
            lines = _clamp_basis(r["lines"], s, e)
        else:
            lines = [sk_pos[0], sk_pos[0]]
        key = (sk_pos[0], sk_pos[1], pred, subj, obj)
        if key in seen:
            continue
        seen.add(key)
        good.append({
            "skel": [sk_pos[0], sk_pos[1]],
            "predicate": pred,
            "frame": frame,
            "subj": subj,
            "obj": obj,
            "lines": lines,
        })
    return good, problems


# A negated clause can still assert these: refusing, forbidding, or an unspecific tie.
_NEGATION_COMPATIBLE = frozenset({"opposes", "relates-to"})


def _negation_warnings(rels: list[dict[str, Any]], packet: ScenePacket) -> list[Violation]:
    """Relations anchored on a NEGATED predicate, which usually did not take place."""
    s, e = packet.scene
    negated = {sk.coord: sk.word for sk in packet.skel_items if sk.negated}
    return [
        Violation(
            r["skel"][0],
            "negated",
            f"scene {s}-{e}: {r['subj']!r} {r['predicate']} {r['obj']!r} rests on NEGATED predicate "
            f"{r['skel']} {negated[tuple(r['skel'])]!r}. Omit it if the negation denies the relation; "
            "keep it only if it holds despite the negation",
        )
        for r in rels
        if tuple(r["skel"]) in negated
        and r["frame"] != "simile"
        and r["predicate"] not in _NEGATION_COMPATIBLE
    ]


def _unknown_party_warnings(
    rels: list[dict[str, Any]],
    packet: ScenePacket,
    adapter: CantoAdapter,
    referents: dict[str, dict[str, Any]],
    coref: list[dict[str, Any]],
) -> list[Violation]:
    """Relations that name a figure where the predicate has an argument coref left `(unknown)`.

    "Non lascia altrui passar" blocks people in general: relating the wolf to Dante there
    contradicts the reading of the pronoun. A figure that another argument of the same predicate
    refers to is fine, and so is a simile, whose parties stand outside the predicate.
    """
    s, e = packet.scene
    resolve, _, _ = adapter.build_token_resolver(coref)
    unknown = {
        (c["slot_type"], tuple(c["coord"][:2])) for c in coref if c["ref"] == "(unknown)"
    }
    skels = {sk.coord: sk for sk in packet.skel_items}
    out: list[Violation] = []
    for r in rels:
        if r["frame"] == "simile":
            continue
        sk = skels[tuple(r["skel"])]
        reached: set[str] = set()
        open_words: list[str] = []
        for arg in sk.args:
            pos = (arg.head.line, arg.head.token)
            want = arg.role in ("iobj", "obl:a")
            refs = [
                resolve(pos, for_predicate=sk.coord, want_addressee=want),
                *(resolve((c.line, c.token)) for c in arg.conjuncts),
            ]
            for ref in filter(None, refs):
                reached.update((ref, *((referents.get(ref) or {}).get("members") or [])))
            if refs[0] is not None:
                continue
            if arg.is_implicit:
                if ("pro_drop", sk.coord) in unknown:
                    open_words.append(f"the implicit subject of {sk.word!r}")
            else:
                term = arg.antecedent or arg.head
                if ("case", (term.line, term.token)) in unknown:
                    open_words.append(f"{arg.role} {term.word!r}")
        strangers = [who for who in (r["subj"], r["obj"]) if who not in reached]
        if open_words and strangers:
            out.append(
                Violation(
                    r["skel"][0],
                    "unknown_party",
                    f"scene {s}-{e}: {r['subj']!r} {r['predicate']} {r['obj']!r} on {r['skel']} {sk.word!r}: "
                    f"no argument of the predicate refers to {' or '.join(map(repr, strangers))}, and "
                    f"{' and '.join(open_words)} was read as an unidentified person. Omit the relation "
                    "unless the verse itself makes that figure a party",
                )
            )
    return out


class RelationsAdapter:
    """Harness `LayerAdapter` for Stage A Pass 2 (skeleton-anchored binary relations)."""

    name = "interpret_relations"

    def __init__(
        self,
        *,
        root: Path = INTERPRETATIONS_DIR,
        scene_dir: Path = SCENE_DIR,
        read_only: bool = False,
    ):
        self.root = Path(root)
        self.scene_dir = Path(scene_dir)
        self.read_only = read_only  # keep `load_canto` from persisting auto-settled scenes

    def system_prompt(self) -> str:
        return PROMPTS["Relations System Prompt"]

    def prompt_digest(self) -> str:
        return PROMPTS.digest()

    def summarize_value(self, value: list[dict[str, Any]]) -> str:
        return f"{len(value)} relation(s)"

    def load_canto(self, canticle: str, canto: int, *, force: bool = False) -> CantoContext:
        canto_title, scenes = load_scenes(canticle, canto)
        adapter = CantoAdapter(canticle, canto, scenes)
        s_hash = scenes_file_hash(canticle, canto, self.scene_dir)
        path = interpretation_path(canticle, canto, self.root)
        records_map: dict[tuple[int, int], dict[str, Any]] = {}
        if path.exists():
            existing = load_interpretation(canticle, canto, root=self.root)
            if existing.scenes_hash != s_hash:
                raise ValueError(
                    f"{canticle} {canto:02d}: scenes_hash mismatch; re-run CorefAdapter first"
                )
            records_map = existing.scene_map()

        state = _CantoState(
            canticle=canticle,
            canto=canto,
            canto_title=canto_title,
            scenes=scenes,
            adapter=adapter,
            corpus_hashes=adapter.canto.hashes(),
            scenes_hash=s_hash,
            root=self.root,
            records_by_scene=records_map,
        )

        units: list[UnitSpec] = []
        settled: set[str] = set()
        auto_flushed = False
        for idx, (s, e, stitle) in enumerate(scenes):
            pkt = adapter.scene_packet(s, e, stitle)
            u = UnitSpec(canticle, canto, s, e, payload=(state, pkt, idx))
            units.append(u)
            rec = state.records_by_scene.get((s, e))
            if rec is None:
                continue

            # Deterministic zero-edge case (<2 eligible referents or 0 skel tuples).
            n_figures = sum(
                is_relation_eligible(r, pkt.addressed_places)
                for r in (rec.get("referents") or {}).values()
            )
            if n_figures < 2 or not pkt.skel_items:
                if rec.get("relations") != []:
                    rec["relations"] = []
                    auto_flushed = True
                settled.add(u.unit_id)
                continue

            if not force and isinstance(rec.get("relations"), list):
                _, _, prior_speech, _ = state.prior_carry_before(s, e)
                if not scene_violations(
                    rec,
                    pkt,
                    is_first_scene_of_canto=(idx == 0),
                    prior_speech_by_qid=prior_speech,
                    require_relations=True,
                ):
                    settled.add(u.unit_id)

        if auto_flushed and not self.read_only and path.exists():
            state.flush_to_disk()

        nos = [ln.no for ln in adapter.canto.lines()]
        return CantoContext(canticle, canto, nos, units, settled_units=settled, state=state)

    def build_user_prompt(self, unit: UnitSpec, current: Any | None, feedback: str | None) -> str:
        state, pkt, _idx = unit.payload
        s, e = pkt.scene
        rec = state.records_by_scene[(s, e)]
        referents = rec["referents"]
        resolve_pos, _, _ = state.adapter.build_token_resolver([*state.coref_before(s, e), *rec["coref"]])

        def resolve_figure(pos: tuple[int, int], **kw: Any) -> str | None:
            ref = resolve_pos(pos, **kw)
            if ref in referents and is_relation_eligible(referents[ref], pkt.addressed_places):
                return ref
            return None

        ref_lines = [
            f"  - {json.dumps(rid, ensure_ascii=False)} (kind={entry['kind']}"
            + (f", category={entry['category']}" if entry.get("category") else "")
            + (", addressed in this scene" if rid in pkt.addressed_places else "")
            + ")"
            for rid, entry in referents.items()
            if is_relation_eligible(entry, pkt.addressed_places)
        ]

        skel_lines: list[str] = []
        for sk in pkt.skel_items:
            vc_str = f", classes={','.join(sk.verb_classes)}" if sk.verb_classes else ""
            q_str = f", in_quote={sk.enclosing_quote_id}" if sk.enclosing_quote_id else ""
            sim_str = " [SIMILE CUE]" if sk.has_simile_cue else ""
            neg_str = ", NEGATED" if sk.negated else ""
            skel_lines.append(
                f"  - [{sk.coord[0]}, {sk.coord[1]}] {sk.word!r} (lemma={sk.lemma!r}{vc_str}, "
                f"{sk.tense} {sk.mood}{neg_str}{q_str}){sim_str}: {_format_skel_args(sk, resolve_figure) or '(no args)'}"
            )

        parts = [
            PROMPTS["Relations User Prompt"],
            f'\nCanto: {pkt.canticle} {pkt.canto} — "{state.canto_title}"',
            f'Scene: lines {s}-{e} — "{pkt.title}"',
            f"\nConstituent-bracketed Italian text (lines {pkt.unit_range[0]}-{pkt.unit_range[1]}):\n```text\n{_render_verse_context(pkt)}\n```",
            f"\nScene reading:\n{rec['reading']}",
            "\nClosed scene referents:\n" + "\n".join(ref_lines),
            "\nScene predicate skeleton tuples (`skel` `[line, token]`):\n" + "\n".join(skel_lines),
        ]
        if feedback:
            parts.append("\n" + feedback)
        return "\n".join(parts)

    def parse(self, text: str, unit: UnitSpec) -> tuple[tuple[list[dict[str, Any]], list[Violation]] | None, str]:
        obj = _extract_json_obj(text)
        if obj is None:
            # Also tolerate a bare JSON array `[...]` of relation objects.
            s = text.strip()
            m = _JSON_FENCE_RE.search(s)
            if m:
                s = m.group(1).strip()
            try:
                arr = json.loads(s)
                if isinstance(arr, list):
                    obj = {"relations": arr}
            except (ValueError, RecursionError):
                pass
        if obj is None:
            return None, 'Expected a single JSON object: {"relations": [...]}.'
        state, pkt, _idx = unit.payload
        rec = state.records_by_scene[pkt.scene]
        rels, viols = _parse_and_filter_relations(obj, pkt, rec["referents"], rec["referents"])
        return (rels, viols), ""

    def validate(
        self,
        value: tuple[list[dict[str, Any]], list[Violation]],
        unit: UnitSpec,
    ) -> tuple[Sequence[Violation], Sequence[Violation]]:
        rels, rel_viols = value
        if rel_viols:
            return rel_viols, []
        state, pkt, idx = unit.payload
        s, e = pkt.scene
        candidate = copy.deepcopy(state.records_by_scene[(s, e)])
        candidate["relations"] = rels
        _, _, prior_speech, _ = state.prior_carry_before(s, e)
        hard = scene_violations(
            candidate,
            pkt,
            is_first_scene_of_canto=(idx == 0),
            prior_speech_by_qid=prior_speech,
            require_relations=True,
        )
        if hard:
            return hard, []
        soft = [
            *_negation_warnings(rels, pkt),
            *_unknown_party_warnings(
                rels,
                pkt,
                state.adapter,
                candidate["referents"],
                [*state.coref_before(s, e), *candidate["coref"]],
            ),
        ]
        return [], state.first_time(pkt.scene, soft)

    def summarize_value(self, value: tuple[list[dict[str, Any]], list[Violation]]) -> str:  # type: ignore[override]
        return f"{len(value[0])} relation(s)"

    def save_unit(self, ctx: CantoContext, unit: UnitSpec, result: UnitRunResult) -> None:
        if not result.passed or result.value is None:
            return
        rels, _ = result.value
        state, pkt, _idx = unit.payload
        state.records_by_scene[pkt.scene]["relations"] = rels
        state.flush_to_disk()


# --- High-level Stage A orchestration over `CorpusRunner` ----------------------------

def run_stage_a(
    targets: Sequence[tuple[str, int]],
    config: RunConfig,
    *,
    stage: str = "all",
    fresh_reading: bool = False,
    root: Path = INTERPRETATIONS_DIR,
    scene_dir: Path = SCENE_DIR,
    generate: Callable[[list[dict]], str] | None = None,
    stream=None,
) -> list[RunReport]:
    """Run requested Stage A harness pass(es) (`reading`, `coref`, `relations`, or `all`)."""
    runner = CorpusRunner()
    reports: list[RunReport] = []
    cfg = copy.replace(config, prompt_digest=PROMPTS.digest())

    if stage == "reading" or (stage == "all" and fresh_reading):
        r_rep = runner.run(
            targets,
            adapter=ReadingAdapter(root=root, scene_dir=scene_dir),
            config=cfg,
            generate=generate,
            stream=stream,
        )
        reports.append(r_rep)
        if not cfg.dry_run and not r_rep.gate_passed:
            return reports

    if stage in ("coref", "all"):
        c_rep = runner.run(
            targets,
            adapter=CorefAdapter(
                root=root,
                scene_dir=scene_dir,
                seed_v1_reading=not fresh_reading,
            ),
            config=cfg,
            generate=generate,
            stream=stream,
        )
        reports.append(c_rep)
        if not cfg.dry_run and not c_rep.gate_passed:
            return reports

    if stage in ("relations", "all"):
        if not cfg.dry_run:
            for canticle, canto in targets:
                p = interpretation_path(canticle, canto, root)
                if not p.exists():
                    raise ValueError(
                        f"missing {p}: run `--stage coref` (or `--stage all`) before `--stage relations`"
                    )
        rel_rep = runner.run(
            targets,
            adapter=RelationsAdapter(root=root, scene_dir=scene_dir, read_only=cfg.dry_run),
            config=cfg,
            generate=generate,
            stream=stream,
        )
        reports.append(rel_rep)

    return reports

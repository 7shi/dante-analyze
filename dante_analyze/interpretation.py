"""Coordinate-anchored canto interpretation schema, validator, and sparse-patch session.

Stores one JSONL file per canto (`interpretations/<canticle>/NN.jsonl`):
- Line 1: canto header with `schema = "interpretation-v1"`, `corpus_hashes`, and `scenes_hash`.
- Subsequent lines: one record per `01-scenes` scene `[s, e]` in verse order.
"""
from __future__ import annotations

import copy
import difflib
import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from dante_corpus.morph import Violation

from ._paths import INTERPRETATIONS_DIR, READING_DIR, SCENE_DIR
from .checkpoint import out_path, scene_bodies
from .corpus import load_scenes
from .corpus_adapter import NON_PERSON_REF, CantoAdapter, ScenePacket
from .labels import fold_key, is_deictic, norm_label

SCHEMA_VERSION = "interpretation-v1"

UNKNOWN = "(unknown)"
SPECIAL_REFS = frozenset({UNKNOWN, NON_PERSON_REF})

UNATTRIBUTED = "(unattributed)"
NO_ADDRESSEE = "(none)"

KINDS = (
    "individual",
    "class",
    "generic",
    "hypothetical-simile",
    "set",
    "place",
    "non-person",
)

CATEGORY_DEFAULT_KIND: dict[str, str] = {
    "PERSON": "individual",
    "DEITY": "individual",
    "CREATURE": "individual",
    "GROUP": "class",
    "PLACE": "place",
    "ASTRONOMY": "non-person",
    "WORK": "non-person",
    "OTHER": "non-person",
}

CATEGORY_ALLOWED_KINDS: dict[str | None, frozenset[str]] = {
    "PERSON": frozenset({"individual", "hypothetical-simile"}),
    "DEITY": frozenset({"individual", "class"}),
    "CREATURE": frozenset({"individual", "class"}),
    "GROUP": frozenset({"class", "generic"}),
    "PLACE": frozenset({"place"}),
    "ASTRONOMY": frozenset({"non-person", "individual"}),
    "WORK": frozenset({"non-person"}),
    "OTHER": frozenset({"non-person", "individual", "class"}),
    None: frozenset(KINDS),
}

# Collective deities whose default kind is `class` rather than `individual`.
_PLURAL_DEITIES = frozenset({
    "Dèi pagani", "Muse", "Furie", "Arpie", "Parche", "Grazie", "Ninfe", "Sirene",
    "Angeli", "Cherubini", "Serafini", "Troni", "Dominazioni", "Virtù", "Potestà",
    "Principati", "Arcangeli",
})

# Closed binary relation predicate vocabulary (promoted from 07-relations/measure.py).
CLOSED_VOCAB: dict[str, set[str]] = {
    # communication
    "speaks-to":   {"speaks", "talks"},
    "addresses":   {"addresses", "greets"},
    "asks":        {"asks", "questions", "inquires", "wonders"},
    "answers":     {"answers", "responds", "replies", "retorts"},
    "tells":       {"tells", "informs", "relates", "reports", "asserts", "claims", "declares"},
    "commands":    {"commands", "orders", "instructs", "directs", "urges", "bids", "exhorts"},
    "warns":       {"warns", "cautions"},
    "rebukes":     {"rebukes", "reproaches", "condemns", "criticizes", "scolds", "blames"},
    "praises":     {"praises", "blesses", "honors", "thanks"},
    "prophesies":  {"prophesies", "foretells", "predicts"},
    "calls":       {"calls", "summons", "invokes", "shouts", "cries", "exclaims"},
    "pleads-with": {"pleads", "begs", "implores", "entreats", "prays"},
    "names":       {"names", "calls"},
    # perception / encounter
    "sees":        {"sees", "beholds", "watches", "notices", "perceives", "spots", "spies"},
    "hears":       {"hears", "listens"},
    "meets":       {"meets", "encounters", "finds", "approaches", "joins", "greets"},
    "recognizes":  {"recognizes", "knows"},
    # guidance / movement
    "guides":      {"guides", "leads", "directs"},
    "follows":     {"follows", "accompanies"},
    "brings":      {"brings", "takes", "carries", "draws"},
    "sends":       {"sends", "dispatches"},
    "gives":       {"gives", "offers", "grants", "hands", "presents"},
    "shows":       {"shows", "reveals", "points", "displays"},
    "touches":     {"touches", "embraces", "grasps", "seizes", "grabs", "holds"},
    # conflict / power
    "strikes":     {"strikes", "hits", "beats", "attacks", "wounds"},
    "defeats":     {"defeats", "overcomes", "conquers", "vanquishes", "destroys", "kills",
                    "slays", "devours", "consumes"},
    "chases":      {"chases", "hunts", "pursues", "drives", "blocks", "hinders"},
    "punishes":    {"punishes", "torments", "tortures", "afflicts"},
    "protects":    {"protects", "defends", "saves", "rescues", "shields"},
    # relation / likeness
    "compares":    {"compares", "likens", "resembles"},
    "opposes":     {"opposes", "resists", "defies", "rebels"},
}
RELATES_TO = "relates-to"
PREDICATES = frozenset(CLOSED_VOCAB) | {RELATES_TO}
FRAMES = frozenset({"literal", "simile", "prophecy", "reported"})

READER_FORMS = frozenset({fold_key(w) for w in ("lettor", "lettore", "lettori")})


def default_entity_kind(canonical: str, category: str) -> str:
    if category == "DEITY" and canonical in _PLURAL_DEITIES:
        return "class"
    return CATEGORY_DEFAULT_KIND[category]


def is_cast_eligible(ref_entry: dict[str, Any]) -> bool:
    """Whether a scene referent entry is eligible to appear in `cast` (and speak/be addressed)."""
    cat = ref_entry.get("category")
    kind = ref_entry.get("kind")
    canonical = ref_entry.get("canonical", "")
    if kind in ("set", "place", "non-person", "hypothetical-simile"):
        return False
    if cat in ("PLACE", "WORK", "OTHER"):
        return False
    if cat == "ASTRONOMY":
        return kind == "individual"
    if cat == "PERSON":
        return kind == "individual"
    if cat in ("DEITY", "CREATURE", "GROUP"):
        return kind in ("individual", "class", "generic")
    # Non-entity referent (`cat is None`).
    if is_deictic(canonical):
        return False
    return kind in ("individual", "class", "generic")


def is_kg_node_eligible(ref_entry: dict[str, Any], *, used_in_relations: bool = False) -> bool:
    """Whether a referent belongs in `08-kg/<canticle>/nodes.jsonl`."""
    cat = ref_entry.get("category")
    kind = ref_entry.get("kind")
    canonical = ref_entry.get("canonical", "")
    if cat == "PLACE":
        return used_in_relations
    if cat in ("ASTRONOMY", "WORK", "OTHER"):
        return used_in_relations
    if cat in ("PERSON", "DEITY", "CREATURE", "GROUP"):
        return True
    if kind == "place":
        return used_in_relations
    if is_deictic(canonical) and not used_in_relations:
        return False
    return True


def is_relation_eligible(
    ref_entry: dict[str, Any], addressed_places: Iterable[str] = ()
) -> bool:
    """Whether a referent may be a party of a `relations` edge.

    A place is one only in a scene that calls upon it ("Godi, Fiorenza"; see
    `ScenePacket.addressed_places`). Otherwise `setting` / `refer` already record it.
    """
    if ref_entry.get("canonical") in addressed_places:
        return True
    return ref_entry.get("kind") != "place" and ref_entry.get("category") != "PLACE"


def is_cohort_candidate(ref_entry: dict[str, Any]) -> bool:
    """Whether a `present` cast referent is a candidate resident soul-class for `cohort`."""
    cat = ref_entry.get("category")
    kind = ref_entry.get("kind")
    canonical = ref_entry.get("canonical", "")
    if kind not in ("class", "generic"):
        return False
    if cat in ("CREATURE", "DEITY", "PLACE", "ASTRONOMY", "WORK", "OTHER", "PERSON"):
        return False
    if fold_key(canonical) in READER_FORMS:
        return False
    return True


# --- 03-reading prose migration helper -----------------------------------------------

_TAG_HEADER_RE = re.compile(r"^\*\*\s*Tag\s+Resolutions?\b.*$", re.I)
_TAG_BULLET_RE = re.compile(r"^(?:[*-]\s*)?[\[{]\d+[\]}]\s*:")


def strip_reading_tags(raw_body: str) -> str:
    """Strip trailing `**Tag Resolutions:**` and `* [n]: ...` tag bullets from `03-reading` prose."""
    out: list[str] = []
    for line in raw_body.splitlines():
        stripped = line.strip()
        if _TAG_HEADER_RE.match(stripped):
            break
        if _TAG_BULLET_RE.match(stripped):
            continue
        out.append(line.rstrip())
    return "\n".join(out).strip()


def load_clean_v1_readings(canticle: str, canto: int) -> dict[tuple[int, int], str]:
    """Read `03-reading/<canticle>/NN.txt` (when present) and strip all `[n]` tag bullets."""
    path = out_path(READING_DIR, canticle, canto)
    if not path.exists():
        return {}
    return {k: strip_reading_tags(body) for k, body in scene_bodies(path).items()}


# --- File paths & hashes -------------------------------------------------------------

def interpretation_path(canticle: str, canto: int, root: Path = INTERPRETATIONS_DIR) -> Path:
    return Path(root) / canticle / f"{canto:02d}.jsonl"


def scenes_file_hash(canticle: str, canto: int, scene_dir: Path = SCENE_DIR) -> str:
    path = Path(scene_dir) / canticle / f"{canto:02d}.json"
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- Data structures & JSONL serialization -------------------------------------------

@dataclass
class CantoInterpretation:
    canticle: str
    canto: int
    corpus_hashes: dict[str, str]
    scenes_hash: str
    scenes: list[dict[str, Any]]
    schema: str = SCHEMA_VERSION

    def header_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "canticle": self.canticle,
            "canto": self.canto,
            "corpus_hashes": dict(self.corpus_hashes),
            "scenes_hash": self.scenes_hash,
        }

    def scene_map(self) -> dict[tuple[int, int], dict[str, Any]]:
        return {(sc["scene"][0], sc["scene"][1]): sc for sc in self.scenes}

    def to_jsonl(self) -> str:
        lines = [json.dumps(self.header_dict(), ensure_ascii=False)]
        for sc in self.scenes:
            lines.append(json.dumps(sc, ensure_ascii=False))
        return "\n".join(lines) + "\n"


def load_interpretation(
    canticle: str,
    canto: int,
    *,
    root: Path = INTERPRETATIONS_DIR,
) -> CantoInterpretation:
    path = interpretation_path(canticle, canto, root)
    if not path.exists():
        raise FileNotFoundError(f"no interpretation file at {path}")
    raw_lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not raw_lines:
        raise ValueError(f"{path}: empty JSONL file")
    head = json.loads(raw_lines[0])
    if head.get("schema") != SCHEMA_VERSION:
        raise ValueError(f"{path}: unsupported schema {head.get('schema')!r}")
    if head.get("canticle") != canticle or head.get("canto") != canto:
        raise ValueError(f"{path}: header mismatch {head.get('canticle')} {head.get('canto')}")
    scenes = [json.loads(ln) for ln in raw_lines[1:]]
    return CantoInterpretation(
        canticle=canticle,
        canto=canto,
        corpus_hashes=dict(head.get("corpus_hashes", {})),
        scenes_hash=head.get("scenes_hash", ""),
        scenes=scenes,
        schema=head["schema"],
    )


def write_interpretation(
    interp: CantoInterpretation,
    *,
    root: Path = INTERPRETATIONS_DIR,
) -> Path:
    path = interpretation_path(interp.canticle, interp.canto, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = interp.to_jsonl().encode("utf-8")
    existing_mode = (path.stat().st_mode & 0o777) if path.exists() else None
    if existing_mode == 0o600:
        existing_mode = 0o644
    fd, tmp_name = tempfile.mkstemp(prefix=f".{interp.canto:02d}.", suffix=".jsonl", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_name, existing_mode if existing_mode is not None else 0o644)
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return path


# --- Hash-based staleness & invalidation check ---------------------------------------

LLM_AFFECTING_VIEWS = ("text", "morph", "case", "np", "skel", "entity", "quotes")


def staleness_report(
    interp: CantoInterpretation,
    adapter: CantoAdapter,
    *,
    scene_dir: Path = SCENE_DIR,
) -> dict[str, Any]:
    """Compare stored `corpus_hashes` and `scenes_hash` against current upstream state."""
    live_corpus = adapter.canto.hashes()
    live_scenes = scenes_file_hash(interp.canticle, interp.canto, scene_dir)
    changed_views = tuple(
        k for k, v in live_corpus.items() if interp.corpus_hashes.get(k) != v
    )
    scenes_changed = interp.scenes_hash != live_scenes
    llm_stale = scenes_changed or any(v in LLM_AFFECTING_VIEWS for v in changed_views)
    return {
        "changed_views": changed_views,
        "scenes_changed": scenes_changed,
        "llm_stale": llm_stale,
        "dep_only": set(changed_views) <= {"dep"} and not scenes_changed,
        "glossary_only": set(changed_views) <= {"glossary"} and not scenes_changed,
    }


# --- Structural validation -----------------------------------------------------------

def _expand_cast_ref(ref_id: str, referents: dict[str, dict[str, Any]]) -> list[str]:
    entry = referents.get(ref_id)
    if not entry:
        return []
    if entry.get("kind") == "set":
        out: list[str] = []
        for m in entry.get("members") or []:
            out.extend(_expand_cast_ref(m, referents))
        return out
    return [ref_id] if is_cast_eligible(entry) else []


def quote_party_ref(item: Any, speech_by_qid: dict[str, dict[str, Any]]) -> str | None:
    """The referent of a 1st/2nd person singular slot inside a quote, read off its `speech`."""
    if item.quote_party is None:
        return None
    ref = (speech_by_qid.get(item.enclosing_quote_id) or {}).get(item.quote_party)
    return None if ref in (None, UNATTRIBUTED, NO_ADDRESSEE) else ref


def required_cast(
    record: dict[str, Any],
    packet: ScenePacket,
    prior_speech_by_qid: dict[str, dict[str, Any]],
) -> set[str]:
    """Cast-eligible figures that the scene's entities, coref, speech and relations involve."""
    referents = record.get("referents") or {}
    refs = [m.canonical for m in (*packet.scene_entities, *packet.overlapping_entities)]
    refs += [item.get("ref") for item in record.get("coref") or []]
    speech = list(record.get("speech") or [])
    speech += [
        prior_speech_by_qid[qc.span.quote_id]
        for qc in packet.active_prior_quotes
        if qc.span.quote_id in prior_speech_by_qid
    ]
    refs += [sp.get(k) for sp in speech for k in ("speaker", "addressee")]
    refs += [rel.get(k) for rel in record.get("relations") or [] for k in ("subj", "obj")]
    return {who for ref in refs if ref for who in _expand_cast_ref(ref, referents)}


def scene_violations(
    record: dict[str, Any],
    packet: ScenePacket,
    *,
    is_first_scene_of_canto: bool = False,
    prior_speech_by_qid: dict[str, dict[str, Any]] | None = None,
    require_relations: bool = True,
) -> list[Violation]:
    """Validate one scene record against its `ScenePacket` as line-grounded `Violation`s."""
    prior_speech_by_qid = prior_speech_by_qid or {}
    s, e = packet.scene
    where = f"scene {s}-{e}"
    out: list[Violation] = []

    def err(line: int, kind: str, detail: str) -> None:
        clamped = max(s, min(e, int(line)))
        out.append(Violation(clamped, kind, f"{where}: {detail}"))

    if tuple(record.get("scene", ())) != (s, e):
        err(s, "scene", f"scene field {record.get('scene')!r} != {[s, e]}")
    if record.get("title") != packet.title:
        err(s, "scene", f"title {record.get('title')!r} != {packet.title!r}")
    if not str(record.get("reading", "")).strip():
        err(s, "reading", "empty reading prose")

    # 1. Referents table
    referents: dict[str, dict[str, Any]] = record.get("referents") or {}
    if not isinstance(referents, dict):
        err(s, "referents", "referents must be a dict")
        return out

    for ref_id, entry in referents.items():
        if ref_id in SPECIAL_REFS or ref_id in (UNATTRIBUTED, NO_ADDRESSEE):
            err(s, "referents", f"sentinel {ref_id!r} must not appear in referents")
            continue
        if entry.get("canonical") != ref_id:
            err(s, "referents", f"referent {ref_id!r} canonical mismatch {entry.get('canonical')!r}")
        if entry.get("source") == "llm" and "-" in ref_id:
            err(
                s,
                "referents",
                f"referent {ref_id!r} looks like a hyphenated slug — use space-separated Italian words "
                f"(e.g. {ref_id.replace('-', ' ')!r})",
            )
        cat = entry.get("category")
        kind = entry.get("kind")
        if kind is None:
            err(
                s,
                "referents",
                f"referent {ref_id!r} is not in Known candidate referents — declare it in `new_referents` "
                f"with an explicit `kind` ({list(KINDS)}), or use '{NON_PERSON_REF}' if inanimate",
            )
            continue
        if cat not in CATEGORY_ALLOWED_KINDS:
            err(s, "referents", f"referent {ref_id!r} has unknown category {cat!r}")
        elif kind not in CATEGORY_ALLOWED_KINDS[cat]:
            err(s, "referents", f"referent {ref_id!r} kind {kind!r} not allowed for category {cat!r}")
        if kind == "set":
            members = entry.get("members")
            if not isinstance(members, list) or len(members) < 2:
                err(s, "referents", f"set referent {ref_id!r} needs >=2 members")
            else:
                for m in members:
                    if m not in referents:
                        err(s, "referents", f"set referent {ref_id!r} member {m!r} missing from referents")

    for m in packet.scene_entities:
        if m.canonical not in referents:
            err(m.start_line, "referents", f"missing fixed upstream entity {m.canonical!r} ({m.category})")
        else:
            got_cat = referents[m.canonical].get("category")
            if got_cat != m.category:
                err(
                    m.start_line,
                    "referents",
                    f"entity {m.canonical!r} category {got_cat!r} != upstream {m.category!r}",
                )

    # 2. Coref slots (`case`, `pro_drop`, `role_np`)
    coref: list[dict[str, Any]] = record.get("coref") or []
    expected_case = {item.coord: item for item in packet.case_items}
    expected_pro = {item.coord: item for item in packet.pro_drop_items}
    valid_nps = {item.coord: item for item in packet.all_role_np_items}

    speech_by_qid = dict(prior_speech_by_qid)
    speech_by_qid.update({sp.get("quote_id"): sp for sp in record.get("speech") or []})

    def check_party(slot: Any, ref: Any, src: str) -> None:
        if src == "speech" and ref != (want := quote_party_ref(slot, speech_by_qid)):
            err(
                slot.coord[0],
                "coref",
                f"slot {list(slot.coord)} ({slot.word!r}) follows the {slot.quote_party} of quote "
                f"{slot.enclosing_quote_id} ({want!r}), got {ref!r}",
            )

    def party_hint(slot: Any) -> str:
        if slot.quote_party is None:
            return ""
        return (
            f": give the {slot.quote_party} of quote {slot.enclosing_quote_id!r} in `speech`, "
            "or this slot's own referent"
        )

    seen_case: set[tuple[int, int, int]] = set()
    seen_pro: set[tuple[int, int]] = set()
    seen_np: set[tuple[int, int, int, int]] = set()
    seen_np_heads: set[tuple[int, int]] = set()

    for idx, item in enumerate(coref):
        st = item.get("slot_type")
        raw_coord = item.get("coord")
        ref = item.get("ref")
        src = item.get("source", "llm")
        if not isinstance(raw_coord, (list, tuple)) or not raw_coord:
            err(s, "coref", f"coref[{idx}] invalid coord {raw_coord!r}")
            continue
        coord = tuple(int(x) for x in raw_coord)
        ln = coord[0]

        if st == "case":
            if len(coord) != 3 or coord not in expected_case:
                err(ln, "case", f"unknown case slot coord {list(coord)}")
                continue
            if coord in seen_case:
                err(ln, "case", f"duplicate case slot coord {list(coord)}")
            seen_case.add(coord)
            c_item = expected_case[coord]
            check_party(c_item, ref, src)
            if c_item.pre_ref and src != "patch" and ref != c_item.pre_ref:
                err(
                    ln,
                    "case",
                    f"case slot {list(coord)} ({c_item.word!r}) must resolve to {c_item.pre_ref!r}, got {ref!r}",
                )
            if ref not in SPECIAL_REFS and ref not in referents:
                err(ln, "case", f"case slot {list(coord)} ref {ref!r} not in referents")
            elif ref not in SPECIAL_REFS:
                if fold_key(ref) in {fold_key(c_item.word), fold_key(c_item.lemma)}:
                    err(
                        ln,
                        "case",
                        f"case slot {list(coord)} self-echoes pronoun {c_item.word!r} -> {ref!r}",
                    )

        elif st == "pro_drop":
            if len(coord) != 2 or coord not in expected_pro:
                err(ln, "pro_drop", f"unknown pro_drop coord {list(coord)}")
                continue
            if coord in seen_pro:
                err(ln, "pro_drop", f"duplicate pro_drop coord {list(coord)}")
            seen_pro.add(coord)
            p_item = expected_pro[coord]
            check_party(p_item, ref, src)
            if p_item.pre_ref and src != "patch" and ref != p_item.pre_ref:
                err(
                    ln,
                    "pro_drop",
                    f"pro_drop {list(coord)} ({p_item.word!r}) must resolve to {p_item.pre_ref!r}, got {ref!r}",
                )
            if ref not in SPECIAL_REFS and ref not in referents:
                err(ln, "pro_drop", f"pro_drop {list(coord)} ref {ref!r} not in referents")

        elif st == "role_np":
            if len(coord) != 4 or coord not in valid_nps:
                err(ln, "role_np", f"unknown role_np coord {list(coord)}")
                continue
            if coord in seen_np:
                err(ln, "role_np", f"duplicate role_np coord {list(coord)}")
            seen_np.add(coord)
            seen_np_heads.add((coord[0], coord[3]))
            np_item = valid_nps[coord]
            if item.get("surface") != np_item.text:
                err(ln, "role_np", f"role_np {list(coord)} surface {item.get('surface')!r} != {np_item.text!r}")
            if ref in SPECIAL_REFS or ref not in referents:
                err(ln, "role_np", f"role_np {list(coord)} ({np_item.text!r}) ref {ref!r} must be a scene referent")
        else:
            err(ln, "coref", f"coref[{idx}] unknown slot_type {st!r}")

    for c_coord in sorted(set(expected_case) - seen_case):
        c_it = expected_case[c_coord]
        key = f"{c_coord[0]}.{c_coord[1]}.{c_coord[2]}"
        err(c_coord[0], "case", f"missing case slot {key!r} ({c_it.word!r}){party_hint(c_it)}")
    for p_coord in sorted(set(expected_pro) - seen_pro):
        p_it = expected_pro[p_coord]
        key = f"{p_coord[0]}.{p_coord[1]}"
        err(p_coord[0], "pro_drop", f"missing pro_drop slot {key!r} (verb {p_it.word!r}){party_hint(p_it)}")
    for item in packet.role_np_items:
        if item.mandatory and (item.coord[0], item.coord[3]) not in seen_np_heads:
            key = f"{item.coord[0]}.{item.coord[1]}-{item.coord[2]}.{item.coord[3]}"
            err(item.coord[0], "role_np", f"missing mandatory vocative role_np {key!r} ({item.text!r})")

    # 3. Setting
    settings: list[dict[str, Any]] = record.get("setting") or []
    if not settings:
        err(s, "setting", "setting must have at least 1 entry")
    for idx, st in enumerate(settings):
        mode = st.get("mode")
        surf = st.get("surface")
        en = st.get("en")
        basis = st.get("basis")
        ref = st.get("ref")
        if mode not in ("explicit", "carry"):
            err(s, "setting", f"setting[{idx}] invalid mode {mode!r}")
        if mode == "carry":
            if surf != "-":
                err(s, "setting", f"setting[{idx}] carry must have surface '-', got {surf!r}")
            if idx == 0 and is_first_scene_of_canto and packet.canto == 1 and packet.canticle != "paradiso":
                err(s, "setting", "canto 1 opening scene cannot carry setting")
        elif mode == "explicit":
            if not surf or surf == "-":
                err(s, "setting", f"setting[{idx}] explicit setting needs Italian surface")
            if not en or not str(en).strip():
                err(s, "setting", f"setting[{idx}] explicit setting needs English gloss `en`")
        if ref is not None and ref not in referents:
            err(s, "setting", f"setting[{idx}] ref {ref!r} not in referents")
        if (
            not isinstance(basis, list)
            or len(basis) != 2
            or not (s <= int(basis[0]) <= int(basis[1]) <= e)
        ):
            err(s, "setting", f"setting[{idx}] basis {basis!r} outside scene {s}-{e}")

    # 4. Speech
    speech: list[dict[str, Any]] = record.get("speech") or []
    expected_qids = [qc.span.quote_id for qc in packet.starting_quotes]
    got_qids = [sp.get("quote_id") for sp in speech]
    if got_qids != expected_qids:
        err(s, "speech", f"speech quote_ids {got_qids} != expected {expected_qids}")
    for sp in speech:
        qid = sp.get("quote_id")
        spk = sp.get("speaker")
        addr = sp.get("addressee")
        basis = sp.get("basis")
        q_line = int(basis[0]) if isinstance(basis, list) and basis else s
        if spk != UNATTRIBUTED:
            if spk not in referents or not is_cast_eligible(referents[spk]):
                err(q_line, "speech", f"speech {qid} speaker {spk!r} is not a cast-eligible referent")
        if addr != NO_ADDRESSEE:
            if addr not in referents or not is_cast_eligible(referents[addr]):
                err(q_line, "speech", f"speech {qid} addressee {addr!r} is not a cast-eligible referent")
        if (
            not isinstance(basis, list)
            or len(basis) != 2
            or not (s <= int(basis[0]) <= e and int(basis[0]) <= int(basis[1]))
        ):
            err(q_line, "speech", f"speech {qid} basis {basis!r} must start in scene {s}-{e}")

    # 5. Relations
    raw_relations = record.get("relations")
    relations: list[dict[str, Any]] = []
    if raw_relations is None:
        if require_relations:
            err(s, "relations", "relations pass not completed (`relations` is null)")
    elif not isinstance(raw_relations, list):
        err(s, "relations", "`relations` must be a list")
    else:
        relations = raw_relations
        valid_skels = {item.coord for item in packet.skel_items}
        seen_rels: set[tuple[int, int, str, str, str]] = set()
        for idx, rel in enumerate(relations):
            raw_sk = rel.get("skel")
            if not isinstance(raw_sk, (list, tuple)) or len(raw_sk) != 2:
                err(s, "relations", f"relations[{idx}] invalid skel coord {raw_sk!r}")
                continue
            sk_pos = (int(raw_sk[0]), int(raw_sk[1]))
            if sk_pos not in valid_skels:
                err(sk_pos[0], "relations", f"relations[{idx}] skel {list(sk_pos)} not in scene skel tuples")
            pred = rel.get("predicate")
            frame = rel.get("frame")
            subj = rel.get("subj")
            obj = rel.get("obj")
            if pred not in PREDICATES:
                err(sk_pos[0], "relations", f"relations[{idx}] predicate {pred!r} not in CLOSED_VOCAB")
            if frame not in FRAMES:
                err(sk_pos[0], "relations", f"relations[{idx}] frame {frame!r} not in {sorted(FRAMES)}")
            if subj not in referents:
                err(sk_pos[0], "relations", f"relations[{idx}] subj {subj!r} not in referents")
            if obj not in referents:
                err(sk_pos[0], "relations", f"relations[{idx}] obj {obj!r} not in referents")
            for role, party in (("subj", subj), ("obj", obj)):
                if party in referents and not is_relation_eligible(
                    referents[party], packet.addressed_places
                ):
                    err(sk_pos[0], "relations", f"relations[{idx}] {role} {party!r} is a place, not a figure")
            if subj and obj and subj == obj:
                err(sk_pos[0], "relations", f"relations[{idx}] self-edge subj == obj == {subj!r}")
            lines = rel.get("lines")
            if lines is not None and (
                not isinstance(lines, list)
                or len(lines) != 2
                or not (s <= int(lines[0]) <= int(lines[1]) <= e)
            ):
                err(sk_pos[0], "relations", f"relations[{idx}] lines {lines!r} outside scene {s}-{e}")
            key = (sk_pos[0], sk_pos[1], str(pred), str(subj), str(obj))
            if key in seen_rels:
                err(sk_pos[0], "relations", f"duplicate relation {key}")
            seen_rels.add(key)

    # 6. Cast & Cohort
    cast: list[dict[str, Any]] = record.get("cast") or []
    seen_cast: dict[str, str] = {}
    for idx, fig in enumerate(cast):
        who = fig.get("ref")
        status = fig.get("status")
        basis = fig.get("basis")
        if who not in referents or not is_cast_eligible(referents[who]):
            err(s, "cast", f"cast[{idx}] {who!r} is not a cast-eligible scene referent")
        if who in seen_cast:
            err(s, "cast", f"duplicate cast figure {who!r}")
        seen_cast[who] = status
        if status not in ("present", "mentioned"):
            err(s, "cast", f"cast[{idx}] {who!r} invalid status {status!r}")
        if (
            not isinstance(basis, list)
            or len(basis) != 2
            or not (s <= int(basis[0]) <= int(basis[1]) <= e)
        ):
            err(s, "cast", f"cast[{idx}] {who!r} basis {basis!r} outside scene {s}-{e}")

    missing_cast = sorted(required_cast(record, packet, prior_speech_by_qid) - set(seen_cast))
    if missing_cast:
        sample = ", ".join(f'"{w}": {{"status": "present|mentioned", "basis": [{s}, {e}]}}' for w in missing_cast[:3])
        err(
            s,
            "cast",
            f"cast missing active scene figure(s) {missing_cast}: include each in the `cast` JSON object "
            f"(e.g. {sample})",
        )

    cohort: list[dict[str, Any]] = record.get("cohort") or []
    seen_cohort: set[str] = set()
    for idx, ch in enumerate(cohort):
        cref = ch.get("ref")
        basis = ch.get("basis")
        if cref in seen_cohort:
            err(s, "cohort", f"duplicate cohort {cref!r}")
        seen_cohort.add(cref)
        if seen_cast.get(cref) != "present":
            err(s, "cohort", f"cohort {cref!r} must be a `present` cast member")
        elif cref in referents and not is_cohort_candidate(referents[cref]):
            err(s, "cohort", f"cohort {cref!r} is not an eligible soul-class")
        if (
            not isinstance(basis, list)
            or len(basis) != 2
            or not (s <= int(basis[0]) <= int(basis[1]) <= e)
        ):
            err(s, "cohort", f"cohort[{idx}] {cref!r} basis {basis!r} outside scene {s}-{e}")

    return out


def validate_scene_interpretation(
    record: dict[str, Any],
    packet: ScenePacket,
    *,
    is_first_scene_of_canto: bool = False,
    prior_speech_by_qid: dict[str, dict[str, Any]] | None = None,
    require_relations: bool = True,
) -> list[str]:
    """Validate one scene record against its `ScenePacket`. Empty list = valid."""
    return [
        v.detail
        for v in scene_violations(
            record,
            packet,
            is_first_scene_of_canto=is_first_scene_of_canto,
            prior_speech_by_qid=prior_speech_by_qid,
            require_relations=require_relations,
        )
    ]


def validate_canto_interpretation(
    interp: CantoInterpretation,
    adapter: CantoAdapter | None = None,
    *,
    require_relations: bool = True,
) -> list[str]:
    """Validate an entire canto interpretation against `01-scenes` and `dante_corpus`."""
    _, scenes = load_scenes(interp.canticle, interp.canto)
    adapter = adapter or CantoAdapter(interp.canticle, interp.canto, scenes)
    problems: list[str] = []

    if len(interp.scenes) != len(scenes):
        problems.append(
            f"canto {interp.canto}: {len(interp.scenes)} scene record(s) vs {len(scenes)} in 01-scenes"
        )

    prior_speech: dict[str, dict[str, Any]] = {}
    by_range = interp.scene_map()
    for idx, (s, e, title) in enumerate(scenes):
        rec = by_range.get((s, e))
        if rec is None:
            problems.append(f"canto {interp.canto}: missing scene record {s}-{e}")
            continue
        packet = adapter.scene_packet(s, e, title)
        problems.extend(
            validate_scene_interpretation(
                rec,
                packet,
                is_first_scene_of_canto=(idx == 0),
                prior_speech_by_qid=prior_speech,
                require_relations=require_relations,
            )
        )
        for sp in rec.get("speech") or []:
            if qid := sp.get("quote_id"):
                prior_speech[qid] = sp
    return problems


# --- Transactional sparse-patch session (mirroring dante_corpus.editing.EditSession) --

@dataclass(frozen=True)
class PatchPlan:
    canticle: str
    canto: int
    changed_scenes: tuple[tuple[int, int], ...]
    violations: tuple[str, ...]
    diff: str
    _expected_bytes: bytes = field(repr=False)
    _new_bytes: bytes = field(repr=False)


class InterpretationSession:
    """Open one canto's `NN.jsonl` for targeted coordinate-level patches, preview unified diffs
    and structural validation results, and save atomically without regenerating untouched scenes."""

    def __init__(self, canticle: str, canto: int, *, root: Path = INTERPRETATIONS_DIR):
        self.canticle = canticle
        self.canto = canto
        self.root = Path(root)
        self.path = interpretation_path(canticle, canto, self.root)
        self._original_bytes = self.path.read_bytes()
        self._original = load_interpretation(canticle, canto, root=self.root)
        self.model = copy.deepcopy(self._original)
        _, scenes = load_scenes(canticle, canto)
        self.adapter = CantoAdapter(canticle, canto, scenes)

    def scene(self, s: int, e: int) -> dict[str, Any]:
        for sc in self.model.scenes:
            if tuple(sc["scene"]) == (s, e):
                return sc
        raise KeyError(f"no scene {s}-{e} in {self.canticle} {self.canto}")

    def add_referent(
        self,
        scene: tuple[int, int],
        canonical: str,
        kind: str,
        *,
        category: str | None = None,
        members: list[str] | None = None,
    ) -> None:
        sc = self.scene(*scene)
        sc["referents"][canonical] = {
            "canonical": canonical,
            "category": category,
            "kind": kind,
            "members": members,
            "source": "patch",
        }

    def patch_coref(
        self,
        scene: tuple[int, int],
        slot_type: str,
        coord: Iterable[int],
        ref: str | None,
        *,
        surface: str | None = None,
    ) -> None:
        """Update or insert a `coref` entry (`ref=None` deletes an optional `role_np`)."""
        sc = self.scene(*scene)
        target = [int(x) for x in coord]
        items: list[dict[str, Any]] = sc["coref"]
        for idx, it in enumerate(items):
            if it["slot_type"] == slot_type and [int(x) for x in it["coord"]] == target:
                if ref is None:
                    if slot_type != "role_np":
                        raise ValueError(f"cannot delete mandatory {slot_type} slot {target}")
                    items.pop(idx)
                    return
                it["ref"] = ref
                it["source"] = "patch"
                if surface is not None:
                    it["surface"] = surface
                return
        if ref is None:
            return
        entry: dict[str, Any] = {"slot_type": slot_type, "coord": target, "ref": ref, "source": "patch"}
        if slot_type == "role_np":
            if surface is None:
                pkt = self.adapter.scene_packet(scene[0], scene[1], sc["title"])
                match = next((x for x in pkt.role_np_items if list(x.coord) == target), None)
                if match is None:
                    raise ValueError(f"unknown role_np coord {target}")
                surface = match.text
            entry["surface"] = surface
        items.append(entry)

    def patch_speech(
        self,
        scene: tuple[int, int],
        quote_id: str,
        *,
        speaker: str | None = None,
        addressee: str | None = None,
        basis: list[int] | None = None,
    ) -> None:
        sc = self.scene(*scene)
        for sp in sc["speech"]:
            if sp["quote_id"] == quote_id:
                if speaker is not None:
                    sp["speaker"] = speaker
                    sp["speaker_source"] = "patch"
                if addressee is not None:
                    sp["addressee"] = addressee
                    sp["addressee_source"] = "patch"
                if basis is not None:
                    sp["basis"] = [int(basis[0]), int(basis[1])]
                self._follow_speech(sc, sp)
                return
        raise KeyError(f"no quote_id {quote_id!r} in scene {scene}")

    def _follow_speech(self, owner: dict[str, Any], sp: dict[str, Any]) -> None:
        """Move the slots filled from quote `sp` to its patched parties, in every scene it spans."""
        speech = {sp["quote_id"]: sp}
        for sc in self.model.scenes:
            for entry in sc["coref"]:
                if entry.get("source") != "speech":
                    continue
                items = (
                    self.adapter.case_item_by_coord
                    if entry["slot_type"] == "case"
                    else self.adapter.pro_drop_by_coord
                )
                slot = items[tuple(entry["coord"])]
                if slot.enclosing_quote_id != sp["quote_id"]:
                    continue
                ref = quote_party_ref(slot, speech) or UNKNOWN
                if ref == UNKNOWN:
                    entry["source"] = "patch"
                entry["ref"] = ref
                if ref in owner["referents"]:
                    sc["referents"].setdefault(ref, copy.deepcopy(owner["referents"][ref]))

    def patch_cast(
        self,
        scene: tuple[int, int],
        ref: str,
        status: str | None,
        *,
        basis: list[int] | None = None,
    ) -> None:
        """Set or remove (`status=None`) a `cast` entry."""
        sc = self.scene(*scene)
        cast: list[dict[str, Any]] = sc["cast"]
        for idx, fig in enumerate(cast):
            if fig["ref"] == ref:
                if status is None:
                    cast.pop(idx)
                    return
                fig["status"] = status
                fig["source"] = "patch"
                if basis is not None:
                    fig["basis"] = [int(basis[0]), int(basis[1])]
                return
        if status is not None:
            cast.append({
                "ref": ref,
                "status": status,
                "source": "patch",
                "basis": [int(basis[0]), int(basis[1])] if basis else [scene[0], scene[1]],
            })

    def patch_setting(self, scene: tuple[int, int], settings: list[dict[str, Any]]) -> None:
        self.scene(*scene)["setting"] = copy.deepcopy(settings)

    def patch_relations(self, scene: tuple[int, int], relations: list[dict[str, Any]]) -> None:
        self.scene(*scene)["relations"] = copy.deepcopy(relations)

    def preview(self) -> PatchPlan:
        violations = tuple(validate_canto_interpretation(self.model, self.adapter))
        orig_map = self._original.scene_map()
        changed = tuple(
            (sc["scene"][0], sc["scene"][1])
            for sc in self.model.scenes
            if orig_map.get((sc["scene"][0], sc["scene"][1])) != sc
        )
        old_text = self._original_bytes.decode("utf-8")
        new_text = self.model.to_jsonl()
        label = f"interpretations/{self.canticle}/{self.canto:02d}.jsonl"
        diff = "".join(
            difflib.unified_diff(
                old_text.splitlines(keepends=True),
                new_text.splitlines(keepends=True),
                fromfile=f"a/{label}",
                tofile=f"b/{label}",
            )
        )
        return PatchPlan(
            canticle=self.canticle,
            canto=self.canto,
            changed_scenes=changed,
            violations=violations,
            diff=diff,
            _expected_bytes=self._original_bytes,
            _new_bytes=new_text.encode("utf-8"),
        )

    def save(self, plan: PatchPlan) -> Path:
        current = self.preview()
        if current._new_bytes != plan._new_bytes or current.violations != plan.violations:
            raise RuntimeError("stale PatchPlan: preview again before saving")
        if plan.violations:
            raise ValueError(f"cannot save with {len(plan.violations)} violation(s): {plan.violations[0]}")
        disk_bytes = self.path.read_bytes()
        if disk_bytes != self._original_bytes:
            raise RuntimeError(f"concurrent modification detected on {self.path}")
        if plan._new_bytes != self._original_bytes:
            write_interpretation(self.model, root=self.root)
            self._original_bytes = self.path.read_bytes()
            self._original = load_interpretation(self.canticle, self.canto, root=self.root)
            self.model = copy.deepcopy(self._original)
        return self.path

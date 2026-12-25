"""Pure-code exporters for Stage B (`08-kg`) and Stage C (`14-lock`) from `interpretations/`.

Preserves the exact downstream file schemas documented in `08-kg/README.md` and `14-lock/README.md`,
while upgrading:
- token-accurate `asserter` recovery via `Canto.enclosing_quote((sk_line, sk_tok))`;
- `QuoteFrame` + sibling-continuation speech edges across all `QuoteSpan`s;
- `CREATURE` presence in `14-lock` `cast`;
- cross-scene active speech presence in `cast`;
- rich `14-lock` `refer` entries for every `surface != canonical` `EntityMention` and `role_np`.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from ._paths import INTERPRETATIONS_DIR, KG_DIR, LOCK_DIR, TOPOGRAPHY_DIR
from .checkpoint import load_topography
from .corpus import load_scenes
from .corpus_adapter import CantoAdapter
from .interpretation import (
    UNATTRIBUTED,
    CantoInterpretation,
    is_kg_node_eligible,
    load_interpretation,
)
from .labels import fold_key, norm_label

ASSERTING_FRAMES = frozenset({"reported", "prophecy", "simile"})


def available_interpreted_cantos(canticle: str, root: Path = INTERPRETATIONS_DIR) -> list[int]:
    d = Path(root) / canticle
    if not d.is_dir():
        return []
    return sorted(int(p.stem) for p in d.glob("[0-9][0-9].jsonl"))


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
        encoding="utf-8",
    )


# --- Stage B: Knowledge Graph (`08-kg/<canticle>/{nodes,edges,speech_edges}.jsonl`) ---

def build_canticle_kg(
    canticle: str,
    *,
    cantos_filter: Iterable[int] | None = None,
    interp_root: Path = INTERPRETATIONS_DIR,
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """Assemble `{nodes, edges, speech_edges}` in memory for one canticle + structural problems."""
    cantos = (
        sorted(cantos_filter)
        if cantos_filter is not None
        else available_interpreted_cantos(canticle, interp_root)
    )
    interps: list[tuple[int, CantoInterpretation, CantoAdapter]] = []
    problems: list[str] = []

    used_in_relations: set[str] = set()
    raw_entries_by_id: dict[str, list[dict[str, Any]]] = {}

    for canto in cantos:
        _, scenes = load_scenes(canticle, canto)
        interp = load_interpretation(canticle, canto, root=interp_root)
        adapter = CantoAdapter(canticle, canto, scenes)
        interps.append((canto, interp, adapter))
        for sc in interp.scenes:
            for rel in sc.get("relations") or []:
                used_in_relations.add(rel["subj"])
                used_in_relations.add(rel["obj"])
            for rid, entry in (sc.get("referents") or {}).items():
                raw_entries_by_id.setdefault(rid, []).append(entry)

    # Fold non-entity referents by `fold_key` across cantos while keeping fixed `dante-corpus`
    # canonicals exact. Reconcile any cross-canto `kind` disagreement by majority vote.
    entity_ids = {
        rid for rid, entries in raw_entries_by_id.items() if any(e.get("category") for e in entries)
    }
    fk_to_canon: dict[str, str] = {fold_key(rid): rid for rid in entity_ids}
    non_ent_groups: dict[str, Counter[str]] = {}
    for rid in raw_entries_by_id:
        if rid in entity_ids:
            continue
        fk = fold_key(rid)
        if fk not in fk_to_canon:
            non_ent_groups.setdefault(fk, Counter())[rid] += len(raw_entries_by_id[rid])
    for fk, counts in non_ent_groups.items():
        fk_to_canon[fk] = max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]

    def canon_id(rid: str) -> str:
        return rid if rid in entity_ids else fk_to_canon.get(fold_key(rid), rid)

    used_canon = {canon_id(r) for r in used_in_relations}

    nodes_map: dict[str, dict[str, Any]] = {}
    grouped_entries: dict[str, list[dict[str, Any]]] = {}
    for rid, entries in raw_entries_by_id.items():
        grouped_entries.setdefault(canon_id(rid), []).extend(entries)

    for cid in sorted(grouped_entries):
        entries = grouped_entries[cid]
        used = cid in used_canon
        if not any(is_kg_node_eligible(e, used_in_relations=used) for e in entries):
            continue
        kinds = Counter(e["kind"] for e in entries if e.get("kind") != "place")
        if not kinds and used:
            kinds = Counter({"non-person": 1})  # a place called upon as if it could hear
        if not kinds:
            continue
        if len(kinds) > 1:
            print(
                f"kg {canticle}: NOTE cross-scene kind disagreement on {cid!r}: {dict(kinds)}",
                file=sys.stderr,
            )
        chosen_kind = max(kinds.items(), key=lambda kv: (kv[1], kv[0]))[0]
        members: list[str] | None = None
        if chosen_kind == "set":
            for e in entries:
                if e.get("members"):
                    members = [canon_id(m) for m in e["members"]]
                    break
        nodes_map[cid] = {
            "id": cid,
            "type": chosen_kind,
            "members": members,
        }

    edges: list[dict[str, Any]] = []
    speech_edges: list[dict[str, Any]] = []

    for canto, interp, adapter in interps:
        speech_by_qid: dict[str, dict[str, Any]] = {}
        for sc in interp.scenes:
            for sp in sc.get("speech") or []:
                speech_by_qid[sp["quote_id"]] = sp

        # Speech edges in `walk_quotes` order.
        for qc in adapter.quote_contexts:
            qid = qc.span.quote_id
            sp_rec = speech_by_qid.get(qid)
            if sp_rec is None:
                problems.append(f"{canticle} {canto:02d}: missing speech record for quote {qid}")
                continue
            raw_spk = sp_rec["speaker"]
            spk = UNATTRIBUTED if raw_spk == UNATTRIBUTED else canon_id(raw_spk)
            speech_edges.append({
                "canto": canto,
                "quote_id": qid,
                "lines": [qc.span.start_line, qc.span.end_line],
                "speaker": spk,
                "signal": sp_rec.get("signal") or "none",
                "flags": ["cross-scene"] if adapter.is_cross_scene(qc) else [],
            })

        # Relation edges with token-accurate `asserter`.
        for sc in interp.scenes:
            s, e = sc["scene"]
            for rel in sc.get("relations") or []:
                sk_line, sk_tok = int(rel["skel"][0]), int(rel["skel"][1])
                if not (s <= sk_line <= e):
                    problems.append(
                        f"{canticle} {canto:02d} scene {s}-{e}: relation skel {sk_line}.{sk_tok} outside scene"
                    )
                    continue
                asserter: str | None = None
                if rel["frame"] in ASSERTING_FRAMES:
                    enc_q = adapter.canto.enclosing_quote((sk_line, sk_tok))
                    if enc_q is not None:
                        sp_rec = speech_by_qid.get(enc_q.quote_id)
                        if sp_rec and sp_rec["speaker"] != UNATTRIBUTED:
                            asserter = canon_id(sp_rec["speaker"])

                subj_id = canon_id(rel["subj"])
                obj_id = canon_id(rel["obj"])
                subj_node = subj_id if subj_id in nodes_map else None
                obj_node = obj_id if obj_id in nodes_map else None
                subj_surf = rel.get("subj_surface") or rel["subj"]
                obj_surf = rel.get("obj_surface") or rel["obj"]
                lines = rel.get("lines") or [sk_line, sk_line]
                tag_str = f"{sk_line}.{sk_tok}"

                edges.append({
                    "canto": canto,
                    "scene": [s, e],
                    "subj": {"tag": tag_str, "name": subj_surf, "node": subj_node},
                    "predicate": rel["predicate"],
                    "obj": {"tag": tag_str, "name": obj_surf, "node": obj_node},
                    "frame": rel["frame"],
                    "lines": [int(lines[0]), int(lines[1])],
                    "asserter": asserter,
                })

    payload = {
        "nodes": list(nodes_map.values()),
        "edges": edges,
        "speech_edges": speech_edges,
    }
    return payload, problems


def export_kg(
    canticles: Iterable[str],
    *,
    cantos_filter: Iterable[int] | None = None,
    interp_root: Path = INTERPRETATIONS_DIR,
    out_dir: Path = KG_DIR,
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Export `08-kg/<canticle>/{nodes,edges,speech_edges}.jsonl`."""
    results: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for canticle in canticles:
        payload, problems = build_canticle_kg(
            canticle, cantos_filter=cantos_filter, interp_root=interp_root
        )
        if problems:
            raise ValueError(
                f"kg {canticle}: {len(problems)} structural problem(s): {problems[0]}"
            )
        c_dir = Path(out_dir) / canticle
        _write_jsonl(c_dir / "nodes.jsonl", payload["nodes"])
        _write_jsonl(c_dir / "edges.jsonl", payload["edges"])
        _write_jsonl(c_dir / "speech_edges.jsonl", payload["speech_edges"])
        results[canticle] = payload
    return results


# --- Stage C: Translation Context Lock (`14-lock/<canticle>/NN.toml`) -----------------

def _region_of(topography: dict[str, Any], canto: int, s: int, e: int) -> str | None:
    hits = [
        rid
        for rid, region in topography.items()
        if any(rc == canto and ls <= s and e <= le for (rc, ls, le) in region["runs"])
    ]
    return hits[0] if len(hits) == 1 else None


def _toml_str(s: str) -> str:
    out = s.replace("\\", "\\\\").replace('"', '\\"')
    out = out.replace("\n", "\\n").replace("\t", "\\t").replace("\r", "\\r")
    return f'"{out}"'


def _toml_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_str(str(x)) for x in v) + "]"
    return _toml_str(str(v))


def _inline_table(d: dict[str, Any]) -> str:
    return "{ " + ", ".join(f"{k} = {_toml_value(v)}" for k, v in d.items()) + " }"


def _emit_array_of_tables(key: str, rows: list[dict[str, Any]]) -> list[str]:
    lines = [f"{key} = ["]
    lines += [f"  {_inline_table(r)}," for r in rows]
    lines.append("]")
    return lines


def render_lock_toml(canticle: str, canto: int, scenes: list[dict[str, Any]]) -> str:
    out = [f"canticle = {_toml_str(canticle)}", f"canto = {canto}", ""]
    for sc in scenes:
        out.append("[[scene]]")
        out.append(f"lines = {_toml_str(sc['lines'])}")
        out.append(f"title = {_toml_str(sc['title'])}")
        out.append(
            f"location = {_toml_str(sc['location'])}"
            if sc["location"] is not None
            else 'location = ""'
        )
        out.append(
            f"region = {_toml_str(sc['region'])}"
            if sc["region"] is not None
            else 'region = ""'
        )
        if sc["cohort"]:
            out.append(f"cohort = {_toml_value(sc['cohort'])}")
        out += _emit_array_of_tables("cast", sc["cast"]) if sc["cast"] else ["cast = []"]
        for key in ("speech", "refer", "relations", "simile"):
            if sc[key]:
                out += _emit_array_of_tables(key, sc[key])
        out.append(f"basis = {_toml_str(sc['basis'])}")
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def build_canto_lock(
    canticle: str,
    canto: int,
    *,
    interp_root: Path = INTERPRETATIONS_DIR,
    kg_edges: list[dict[str, Any]] | None = None,
    topography: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Build the list of `[[scene]]` dicts for one canto + structural problems."""
    _, scenes = load_scenes(canticle, canto)
    interp = load_interpretation(canticle, canto, root=interp_root)
    adapter = CantoAdapter(canticle, canto, scenes)
    topography = topography if topography is not None else load_topography(canticle)

    if kg_edges is None:
        kg_payload, kg_probs = build_canticle_kg(
            canticle, cantos_filter=[canto], interp_root=interp_root
        )
        if kg_probs:
            return [], kg_probs
        kg_edges = kg_payload["edges"]

    edges_by_scene: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for edge in kg_edges:
        if edge["canto"] == canto:
            edges_by_scene.setdefault((edge["scene"][0], edge["scene"][1]), []).append(edge)

    by_range = interp.scene_map()
    problems: list[str] = []
    records: list[dict[str, Any]] = []
    carried_location: str | None = None

    for s, e, title in scenes:
        sc = by_range.get((s, e))
        if sc is None:
            problems.append(f"canto {canto}: missing scene {s}-{e} in interpretation")
            continue
        packet = adapter.scene_packet(s, e, title)
        where = f"canto {canto} scene {s}-{e}"

        region = _region_of(topography, canto, s, e)
        if region is None:
            problems.append(f"{where}: in 0 or >1 topography regions")

        settings = sc.get("setting") or []
        if settings and settings[0]["mode"] == "explicit" and settings[0]["surface"] != "-":
            primary_loc = settings[0]["surface"]
        else:
            primary_loc = carried_location
        for st in settings:
            if st["mode"] == "explicit" and st["surface"] != "-":
                carried_location = st["surface"]

        cast = [{"who": fig["ref"], "status": fig["status"]} for fig in sc.get("cast") or []]
        cohort = [ch["ref"] for ch in sc.get("cohort") or []]

        speech: list[dict[str, Any]] = []
        for sp in sc.get("speech") or []:
            if sp["speaker"] == UNATTRIBUTED:
                continue
            qc = adapter.quote_by_id.get(sp["quote_id"])
            if qc is None:
                problems.append(f"{where}: unknown quote_id {sp['quote_id']!r}")
                continue
            if not (s <= qc.span.start_line <= e):
                problems.append(f"{where}: quote {sp['quote_id']} starts outside scene")
            speech.append({
                "quote_id": sp["quote_id"],
                "lines": f"{qc.span.start_line}-{qc.span.end_line}",
                "speaker": sp["speaker"],
                "addressee": sp["addressee"],
                "source": sp.get("addressee_source") or "none",
            })

        # Upgraded `refer`:
        # (1) every in-scene `dante_corpus` EntityMention with `surface != canonical`,
        # (2) widest resolved `role_np` per `(line, head, ref)` with `surface != ref`
        #     (excluding phrases already emitted on that line by `scene_entities`),
        # (3) any KG edge end with `name != node`.
        raw_refers: list[dict[str, Any]] = []
        entity_line_refs: set[tuple[int, str]] = set()
        for m in packet.scene_entities:
            phrase = norm_label(m.text)
            entity_line_refs.add((m.start_line, m.canonical))
            if phrase != m.canonical:
                raw_refers.append({
                    "phrase": phrase,
                    "line": m.start_line,
                    "resolves": m.canonical,
                })
        widest_role_nps: dict[tuple[int, int, str], tuple[int, dict[str, Any]]] = {}
        for item in sc.get("coref") or []:
            if item["slot_type"] == "role_np":
                ln, st_tok, en_tok, hd_tok = (int(x) for x in item["coord"])
                ref_target = item["ref"]
                phrase = norm_label(item["surface"])
                if phrase == ref_target or (ln, ref_target) in entity_line_refs:
                    continue
                width = en_tok - st_tok
                key_nh = (ln, hd_tok, ref_target)
                prev = widest_role_nps.get(key_nh)
                if prev is None or width > prev[0]:
                    widest_role_nps[key_nh] = (
                        width,
                        {"phrase": phrase, "line": ln, "resolves": ref_target},
                    )
        for _width, entry in widest_role_nps.values():
            raw_refers.append(entry)

        relations: list[dict[str, Any]] = []
        simile: list[dict[str, Any]] = []
        for edge in edges_by_scene.get((s, e), []):
            for end in (edge["subj"], edge["obj"]):
                if end["node"] and end["name"] and end["node"] != end["name"]:
                    raw_refers.append({
                        "phrase": end["name"],
                        "line": int(edge["lines"][0]),
                        "resolves": end["node"],
                    })
            lines_str = f"{edge['lines'][0]}-{edge['lines'][1]}"
            subj_party = edge["subj"]["node"] or edge["subj"]["name"]
            obj_party = edge["obj"]["node"] or edge["obj"]["name"]
            if edge["frame"] == "literal":
                rel_entry = {
                    "subj": subj_party,
                    "predicate": edge["predicate"],
                    "obj": obj_party,
                    "lines": lines_str,
                }
                if rel_entry not in relations:
                    relations.append(rel_entry)
            elif edge["frame"] == "simile":
                sim_entry = {"lines": lines_str, "vehicle": obj_party}
                if sim_entry not in simile:
                    simile.append(sim_entry)

        refer: list[dict[str, Any]] = []
        for entry in sorted(raw_refers, key=lambda r: r["line"]):
            if entry not in refer:
                refer.append(entry)

        records.append({
            "lines": f"{s}-{e}",
            "title": title,
            "location": primary_loc,
            "region": region,
            "cohort": cohort,
            "cast": cast,
            "speech": speech,
            "refer": refer,
            "relations": relations,
            "simile": simile,
            "basis": f"{s}-{e}",
        })

    return records, problems


def export_lock(
    canticles: Iterable[str],
    *,
    cantos_filter: Iterable[int] | None = None,
    interp_root: Path = INTERPRETATIONS_DIR,
    topo_dir: Path = TOPOGRAPHY_DIR,
    out_dir: Path = LOCK_DIR,
) -> dict[tuple[str, int], Path]:
    """Export `14-lock/<canticle>/NN.toml` for all interpreted cantos (or `cantos_filter`)."""
    written: dict[tuple[str, int], Path] = {}
    for canticle in canticles:
        cantos = (
            sorted(cantos_filter)
            if cantos_filter is not None
            else available_interpreted_cantos(canticle, interp_root)
        )
        if not cantos:
            continue
        kg_payload, kg_probs = build_canticle_kg(
            canticle, cantos_filter=cantos, interp_root=interp_root
        )
        if kg_probs:
            raise ValueError(f"lock {canticle}: KG structural error: {kg_probs[0]}")
        # Load topography from `topo_dir` (defaults to `10-topography/<canticle>.txt`).
        topography = load_topography(canticle) if Path(topo_dir) == TOPOGRAPHY_DIR else None
        for canto in cantos:
            records, probs = build_canto_lock(
                canticle,
                canto,
                interp_root=interp_root,
                kg_edges=kg_payload["edges"],
                topography=topography,
            )
            if probs:
                raise ValueError(
                    f"lock {canticle} {canto:02d}: {len(probs)} structural problem(s): {probs[0]}"
                )
            path = Path(out_dir) / canticle / f"{canto:02d}.toml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(render_lock_toml(canticle, canto, records), encoding="utf-8")
            written[(canticle, canto)] = path
    return written

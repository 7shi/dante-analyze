#!/usr/bin/env python
"""Harness-backed Stage A driver & staging exporter for coordinate-anchored canto interpretations.

Built on `dante_corpus.harness` (`CorpusRunner`, `add_harness_args`, `config_from_args`).

Examples:
  # Dry-run plan (no model call)
  uv run python interpretations/interpret.py inferno -c 1 --dry-run

  # Run Stage A (coref + relations) with an explicit model and JSONL log
  uv run python interpretations/interpret.py inferno -c 1 -m ollama:gemma4:31b-it-qat --log tmp/inf01.log

  # Offline validation + staging 08-kg & 14-lock export (no model call)
  uv run python interpretations/interpret.py inferno -c 1 --check --export-staging tmp/spike-inf01
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dante_corpus import api as dc_api
from dante_corpus.harness import add_harness_args, config_from_args

from dante_analyze import (
    INTERPRETATIONS_DIR,
    CantoAdapter,
    export_kg,
    export_lock,
    load_interpretation,
    load_scenes,
    staleness_report,
    validate_canto_interpretation,
)
from dante_analyze.stage_a import PROMPTS, run_stage_a


def _run_offline_check(targets: list[tuple[str, int]], root: Path) -> bool:
    failed = False
    for canticle, canto in targets:
        try:
            interp = load_interpretation(canticle, canto, root=root)
        except (FileNotFoundError, ValueError) as exc:
            print(f"FAIL {canticle} {canto:02d}: {exc}", file=sys.stderr)
            failed = True
            continue
        _, scenes = load_scenes(canticle, canto)
        adapter = CantoAdapter(canticle, canto, scenes)
        probs = validate_canto_interpretation(interp, adapter, require_relations=True)
        stale = staleness_report(interp, adapter)
        if probs:
            failed = True
            print(f"FAIL {canticle} {canto:02d}: {len(probs)} violation(s):", file=sys.stderr)
            for p in probs:
                print(f"  - {p}", file=sys.stderr)
        else:
            note = (
                f" (stale views: {stale['changed_views']})"
                if stale["changed_views"] or stale["scenes_changed"]
                else " (hashes fresh)"
            )
            print(
                f"OK {canticle} {canto:02d}: {len(interp.scenes)} scenes valid{note}",
                file=sys.stderr,
            )
    return not failed


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "canticles",
        nargs="+",
        choices=dc_api.VALID_CANTICLES,
        help="Canticle name(s): inferno / purgatorio / paradiso",
    )
    ap.add_argument("-c", "--cantos", help=dc_api.CANTO_SPEC_HELP)
    ap.add_argument(
        "--stage",
        choices=("all", "reading", "coref", "relations"),
        default="all",
        help="Stage A pass to run (default: all = coref + relations; adds reading when --fresh-reading)",
    )
    ap.add_argument(
        "--fresh-reading",
        action="store_true",
        help="Generate fresh coordinate-aware deliberation prose instead of seeding from 03-reading",
    )
    ap.add_argument(
        "--root",
        type=Path,
        default=INTERPRETATIONS_DIR,
        help=f"Interpretation store directory (default: {INTERPRETATIONS_DIR})",
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="Validate existing interpretations/<canticle>/NN.jsonl offline without calling a model",
    )
    ap.add_argument(
        "--export-staging",
        type=Path,
        help="Export staging 08-kg and 14-lock under <DIR>/{08-kg,14-lock} after run/check",
    )
    add_harness_args(ap, default_model=None)
    args = ap.parse_args()

    err = dc_api.check_canto_spec(args.canticles, args.cantos)
    if err:
        ap.error(err)

    targets = [
        (canticle, canto)
        for canticle in args.canticles
        for canto in dc_api.select_cantos(canticle, args.cantos)
    ]

    if args.check:
        ok = _run_offline_check(targets, args.root)
        if not ok:
            return 1
    else:
        if not args.dry_run and not args.model:
            ap.error("Specify -m / --model or -n / --dry-run (or --check)")
        if args.max_turns < 1:
            ap.error("--max-turns must be positive")
        cfg = config_from_args(args, reset_per_turn=True, prompt_digest=PROMPTS.digest())
        reports = run_stage_a(
            targets,
            cfg,
            stage=args.stage,
            fresh_reading=args.fresh_reading,
            root=args.root,
        )
        if not args.dry_run and (not reports or not all(r.gate_passed for r in reports)):
            return 1

    if args.export_staging and not args.dry_run:
        by_canticle: dict[str, list[int]] = {}
        for canticle, canto in targets:
            by_canticle.setdefault(canticle, []).append(canto)
        kg_out = args.export_staging / "08-kg"
        lock_out = args.export_staging / "14-lock"
        for canticle, cantos in by_canticle.items():
            kg_res = export_kg([canticle], cantos_filter=cantos, interp_root=args.root, out_dir=kg_out)
            lock_res = export_lock([canticle], cantos_filter=cantos, interp_root=args.root, out_dir=lock_out)
            payload = kg_res[canticle]
            print(
                f"Exported staging {canticle} {cantos} -> {args.export_staging}: "
                f"{len(payload['nodes'])} nodes, {len(payload['edges'])} edges, "
                f"{len(payload['speech_edges'])} speech_edges, {len(lock_res)} lock file(s)",
                file=sys.stderr,
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

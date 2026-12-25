"""Offline unit tests for `corpus_adapter`, `interpretation`, `stage_a` assembly, and `exporters`."""
from __future__ import annotations

import io
import json
import tempfile
import tomllib
import unittest
from pathlib import Path

from dante_corpus.harness import CorpusRunner, RunConfig, StubGenerate, is_log_complete
from dante_corpus.morph import Violation

from dante_analyze import (
    CantoAdapter,
    CantoInterpretation,
    CorefAdapter,
    InterpretationSession,
    RelationsAdapter,
    export_kg,
    export_lock,
    load_interpretation,
    load_scenes,
    run_stage_a,
    staleness_report,
    validate_canto_interpretation,
    write_interpretation,
)
from dante_analyze.corpus_adapter import is_impersonal
from dante_analyze.interpretation import (
    NON_PERSON_REF,
    load_clean_v1_readings,
    scenes_file_hash,
)
from dante_analyze.stage_a import (
    _assemble_turn2a,
    _case_syntax,
    _format_known_referents,
    _format_skel_args,
    _negation_warnings,
    _parse_and_filter_relations,
    _presence_warnings,
    _pro_drop_syntax,
    _unknown_party_warnings,
)


def _ref(name: str, kind: str = "individual", category: str | None = None) -> dict:
    return {"canonical": name, "category": category, "kind": kind, "members": None, "source": "llm"}


class TestRearchitectureCore(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.canto_title, cls.scenes = load_scenes("inferno", 1)
        cls.adapter = CantoAdapter("inferno", 1, cls.scenes)
        cls.readings = load_clean_v1_readings("inferno", 1)

    def test_mid_unit_split_bridged(self) -> None:
        pkt = self.adapter.scene_packet(37, 43, "The Morning Light")
        self.assertEqual(pkt.unit_range, (37, 45))
        # Every line of the enclosing unit 37..45 is present in `bracketed`.
        self.assertEqual(sorted(pkt.bracketed), list(range(37, 46)))
        # Only entities starting in 37..43 are owned by this scene.
        self.assertEqual([m.canonical for m in pkt.scene_entities], ["Dio", "Lonza"])

    def test_quote_resumption_and_narrator_pre_resolution(self) -> None:
        # 1:93 (`93-129`) resumes interrupted quote 1:91 (`91-91`).
        q93 = self.adapter.quote_by_id["1:93"]
        self.assertEqual(q93.resumes_quote_id, "1:91")
        self.assertTrue(self.adapter.is_cross_scene(q93))

        # 1:67 (`Rispuosemi: «Non omo...»`) pre-resolves addressee to Dante from fused `+mi`.
        q67 = self.adapter.quote_by_id["1:67"]
        nar67 = self.adapter.narrow_quote(q67)
        self.assertEqual(nar67["addressee"], "Dante")
        self.assertEqual(nar67["addressee_source"], "code")

        # 86.4 `colui` heading `colui da cu' io tolsi lo bello stilo` pre-resolves to Virgilio.
        item_86_4 = self.adapter.case_item_by_coord[(86, 4, 0)]
        self.assertEqual(item_86_4.pre_ref, "Virgilio")

    def test_reading_tag_stripping(self) -> None:
        self.assertEqual(len(self.readings), 20)
        for prose in self.readings.values():
            self.assertTrue(prose)
            self.assertNotIn("Tag Resolutions", prose)
            self.assertNotIn("* [1]:", prose)

    def test_turn2a_assembly_session_and_exporters(self) -> None:
        # Build a valid synthetic Canto 1 interpretation across all 20 scenes, patch it via
        # `InterpretationSession`, and verify `export_kg` + `export_lock` TOML round-trip.
        records = []
        prior_speech = {}
        prior_refs = {}
        carried_present = []

        for idx, (s, e, title) in enumerate(self.scenes):
            pkt = self.adapter.scene_packet(s, e, title)
            pool, _ = _format_known_referents(pkt, carried_present, prior_refs)
            draft = {
                "new_referents": [],
                "case": {
                    f"{it.coord[0]}.{it.coord[1]}.{it.coord[2]}": NON_PERSON_REF
                    for it in pkt.case_items
                    if not it.pre_ref
                },
                "pro_drop": {
                    f"{it.coord[0]}.{it.coord[1]}": (
                        "Virgilio" if (it.coord in ((67, 1), (92, 1))) else NON_PERSON_REF
                    )
                    for it in pkt.pro_drop_items
                    if not it.pre_ref
                },
                "role_np": {},
                "setting": (
                    [{"mode": "explicit", "surface": "selva oscura", "ref": "Selva oscura", "en": "", "basis": [1, 2]}]
                    if idx == 0
                    else [{"mode": "carry", "surface": "-", "ref": None, "en": "-", "basis": [s, e]}]
                ),
                "speech": {},
                "cast": {},
            }
            if (s, e) == (31, 36):
                draft["role_np"]["32.1-6.2"] = "Lonza"
                draft["cast"]["Lonza"] = {"status": "present", "basis": [32, 36]}
            if (s, e) == (61, 66):
                draft["case"]["65.6.0"] = "Virgilio"
                draft["role_np"]["63.1-6.1"] = "Virgilio"
                draft["cast"]["Virgilio"] = {"status": "present", "basis": [62, 66]}
            if (s, e) == (130, 135):
                # Mandatory vocative `130.5 Poeta` + `130.4 lui`.
                vocs = [it for it in pkt.role_np_items if it.mandatory]
                for v in vocs:
                    draft["role_np"][f"{v.coord[0]}.{v.coord[1]}-{v.coord[2]}.{v.coord[3]}"] = "Virgilio"
                draft["case"]["130.4.0"] = "Virgilio"

            # Populate cast for any fixed scene entities.
            for m in pkt.scene_entities:
                if m.category in ("PERSON", "DEITY", "CREATURE", "GROUP"):
                    st = "present" if m.canonical in ("Dante", "Virgilio") else "mentioned"
                    draft["cast"].setdefault(m.canonical, {"status": st, "basis": [m.start_line, min(e, m.end_line)]})

            rec, probs = _assemble_turn2a(
                draft,
                pkt,
                self.adapter,
                pool,
                self.readings[(s, e)],
                idx == 0,
                carried_present,
                prior_speech,
                prior_refs,
                initial_relations=[],
            )
            self.assertEqual(probs, [], f"unexpected problems in scene {s}-{e}: {probs}")

            if (s, e) == (31, 36):
                rels, rprobs = _parse_and_filter_relations(
                    {
                        "relations": [
                            {"skel": [35, 2], "predicate": "chases", "frame": "literal", "subj": "Lonza", "obj": "Dante"}
                        ]
                    },
                    pkt,
                    rec["referents"],
                    pool,
                )
                self.assertEqual(rprobs, [])
                rec["relations"] = rels

            if (s, e) == (67, 75):
                # Verify 1:67 resolved both speaker=Virgilio and addressee=Dante by `code`!
                sp67 = rec["speech"][0]
                self.assertEqual(sp67["speaker"], "Virgilio")
                self.assertEqual(sp67["speaker_source"], "code")
                self.assertEqual(sp67["addressee"], "Dante")
                self.assertEqual(sp67["addressee_source"], "code")
                # Reported relation inside 1:67 should recover asserter="Virgilio" at KG export.
                rels, rprobs = _parse_and_filter_relations(
                    {
                        "relations": [
                            {"skel": [73, 4], "predicate": "praises", "frame": "reported", "subj": "Virgilio", "obj": "Enea"}
                        ]
                    },
                    pkt,
                    rec["referents"],
                    pool,
                )
                self.assertEqual(rprobs, [])
                rec["relations"] = rels

            if (s, e) == (76, 78):
                # Cross-scene continuation of 1:67 must keep both Virgilio and Dante `present`!
                present_whos = {c["ref"] for c in rec["cast"] if c["status"] == "present"}
                self.assertIn("Virgilio", present_whos)
                self.assertIn("Dante", present_whos)

            records.append(rec)
            for sp in rec["speech"]:
                prior_speech[sp["quote_id"]] = sp
            prior_refs.update(rec["referents"])
            carried_present = [c["ref"] for c in rec["cast"] if c["status"] == "present"]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            interp_root = tmp_path / "interpretations"
            interp = CantoInterpretation(
                canticle="inferno",
                canto=1,
                corpus_hashes=self.adapter.canto.hashes(),
                scenes_hash=scenes_file_hash("inferno", 1),
                scenes=records,
            )
            write_interpretation(interp, root=interp_root)
            self.assertEqual(validate_canto_interpretation(interp, self.adapter), [])
            stale = staleness_report(interp, self.adapter)
            self.assertFalse(stale["llm_stale"])

            # Test `InterpretationSession` sparse patch + atomic save.
            sess = InterpretationSession("inferno", 1, root=interp_root)
            sess.add_referent((44, 48), "Leone", "individual")
            sess.patch_coref((44, 48), "role_np", [45, 7, 8, 8], "Leone")
            sess.patch_cast((44, 48), "Leone", "present", basis=[45, 48])
            plan = sess.preview()
            self.assertEqual(plan.violations, ())
            self.assertEqual(plan.changed_scenes, ((44, 48),))
            self.assertIn("Leone", plan.diff)
            sess.save(plan)

            reloaded = load_interpretation("inferno", 1, root=interp_root)
            self.assertEqual(validate_canto_interpretation(reloaded, self.adapter), [])

            # Export KG and Lock to staging dir and verify contracts.
            kg_out = tmp_path / "08-kg"
            lock_out = tmp_path / "14-lock"
            kg_res = export_kg(["inferno"], cantos_filter=[1], interp_root=interp_root, out_dir=kg_out)["inferno"]
            lock_paths = export_lock(["inferno"], cantos_filter=[1], interp_root=interp_root, out_dir=lock_out)

            # Check asserter recovery on 73.4 inside quote 1:67.
            e73 = next(e for e in kg_res["edges"] if e["subj"]["tag"] == "73.4")
            self.assertEqual(e73["asserter"], "Virgilio")

            # Check TOML parses cleanly and includes expanded `refer` and beasts in `cast`.
            lock_doc = tomllib.loads(lock_paths[("inferno", 1)].read_text(encoding="utf-8"))
            self.assertEqual(len(lock_doc["scene"]), 20)
            sc_13_18 = next(sc for sc in lock_doc["scene"] if sc["lines"] == "13-18")
            self.assertTrue(any(r["resolves"] == "Sole" for r in sc_13_18["refer"]))
            sc_44_48 = next(sc for sc in lock_doc["scene"] if sc["lines"] == "44-48")
            self.assertTrue(any(c["who"] == "Leone" and c["status"] == "present" for c in sc_44_48["cast"]))

    def test_harness_adapters_self_correction_and_resume(self) -> None:
        """Verify `CorefAdapter` and `RelationsAdapter` on `dante_corpus.harness.CorpusRunner`
        with `StubGenerate`: `<verdict>` self-correction, per-unit flush, JSONL log summary,
        and zero-call artifact resume."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            interp_root = tmp_path / "interpretations"
            log_path = tmp_path / "run.log"

            # Build scripted replies for all 20 scenes of Inferno 1:
            # First scene (1-12) first sends a broken reply (missing pro_drop) -> `<verdict>` -> valid reply!
            coref_replies: list[str] = ["not json at all"]
            rel_replies: list[str] = []

            for idx, (s, e, title) in enumerate(self.scenes):
                pkt = self.adapter.scene_packet(s, e, title)
                draft = {
                    "new_referents": [],
                    "case": {
                        f"{it.coord[0]}.{it.coord[1]}.{it.coord[2]}": NON_PERSON_REF
                        for it in pkt.case_items
                        if not it.pre_ref
                    },
                    "pro_drop": {
                        f"{it.coord[0]}.{it.coord[1]}": (
                            "Virgilio" if it.coord in ((67, 1), (92, 1)) else NON_PERSON_REF
                        )
                        for it in pkt.pro_drop_items
                        if not it.pre_ref
                    },
                    "role_np": {
                        f"{v.coord[0]}.{v.coord[1]}-{v.coord[2]}.{v.coord[3]}": "Virgilio"
                        for v in pkt.role_np_items
                        if v.mandatory
                    },
                    "setting": (
                        [{"mode": "explicit", "surface": "selva oscura", "ref": "Selva oscura", "en": "dark wood", "basis": [1, 2]}]
                        if idx == 0
                        else [{"mode": "carry", "surface": "-", "ref": None, "en": "-", "basis": [s, e]}]
                    ),
                    "speech": {},
                    "cast": {},
                }
                if (s, e) == (61, 66):
                    draft["case"]["65.6.0"] = "Virgilio"
                    draft["cast"]["Virgilio"] = {"status": "present", "basis": [62, 66]}
                for m in pkt.scene_entities:
                    if m.category in ("PERSON", "DEITY", "CREATURE", "GROUP"):
                        st = "present" if m.canonical in ("Dante", "Virgilio") else "mentioned"
                        draft["cast"].setdefault(
                            m.canonical, {"status": st, "basis": [m.start_line, min(e, m.end_line)]}
                        )
                coref_replies.append(json.dumps(draft, ensure_ascii=False))

            # Run CorefAdapter via CorpusRunner.
            cfg = RunConfig(
                model="stub:test",
                max_turns=2,
                log_path=log_path,
                use_statusline=False,
            )
            stub_coref = StubGenerate(coref_replies)
            rep_coref = CorpusRunner().run(
                [("inferno", 1)],
                adapter=CorefAdapter(root=interp_root),
                config=cfg,
                generate=stub_coref,
                stream=io.StringIO(),
            )
            self.assertTrue(rep_coref.gate_passed)
            self.assertEqual(len(stub_coref.calls), 21)  # 1 retry on scene 1-12 + 20 valid
            # Check `<verdict>` was passed on the second call for scene 1-12.
            self.assertIn("<verdict>", stub_coref.calls[1][-1]["content"])
            self.assertTrue(is_log_complete(log_path))

            # A dry run must not persist the scenes `load_canto` settles by itself.
            store = interp_root / "inferno" / "01.jsonl"
            before = store.read_bytes()
            run_stage_a(
                [("inferno", 1)],
                RunConfig(model="stub:test", dry_run=True, use_statusline=False),
                stage="relations",
                root=interp_root,
                stream=io.StringIO(),
            )
            self.assertEqual(store.read_bytes(), before)

            # Now inspect which scenes actually require RelationsAdapter calls (>=2 referents & >=1 skel).
            rel_adapter = RelationsAdapter(root=interp_root)
            ctx_rel = rel_adapter.load_canto("inferno", 1)
            pending_rel = [u for u in ctx_rel.units if u.unit_id not in ctx_rel.settled_units]
            # First pending scene first sends a forbidden self-edge (`Dante` -> `Dante`) to test `<verdict>`!
            first_u = pending_rel[0]
            first_pkt = first_u.payload[1]
            first_sk = list(first_pkt.skel_items[0].coord)
            rel_replies.append(
                json.dumps({
                    "relations": [
                        {"skel": first_sk, "predicate": "meets", "frame": "literal", "subj": "Dante", "obj": "Dante"}
                    ]
                })
            )
            for _ in pending_rel:
                rel_replies.append('{"relations": []}')

            stub_rel = StubGenerate(rel_replies)
            rep_rel = CorpusRunner().run(
                [("inferno", 1)],
                adapter=rel_adapter,
                config=cfg,
                generate=stub_rel,
                stream=io.StringIO(),
            )
            self.assertTrue(rep_rel.gate_passed)
            self.assertEqual(len(stub_rel.calls), len(pending_rel) + 1)

            # Full offline canto check passes with 0 violations.
            final_interp = load_interpretation("inferno", 1, root=interp_root)
            self.assertEqual(validate_canto_interpretation(final_interp, self.adapter), [])

            # Second `run_stage_a` call resumes from `NN.jsonl` and makes ZERO model calls!
            stub_resume = StubGenerate([])
            reps_resume = run_stage_a(
                [("inferno", 1)],
                cfg,
                stage="all",
                root=interp_root,
                generate=stub_resume,
                stream=io.StringIO(),
            )
            self.assertTrue(all(r.gate_passed for r in reps_resume))
            self.assertEqual(stub_resume.calls, [])

    def test_list_shaped_cast_and_slug_rejection(self) -> None:
        """Verify mechanical coercion of list-shaped `cast`/`case` and hard rejection of
        undeclared referents (`Montagna`) and hyphenated slug IDs (`molte-genti`)."""
        pkt = self.adapter.scene_packet(44, 48, "The Appearance of the Lion")
        pool, _ = _format_known_referents(pkt, ["Dante", "Lonza"], {})

        # 1. Undeclared referent `Montagna` must NOT silently become an `individual` person;
        #    it must trigger an actionable `new_referents` declaration violation.
        bad_undeclared = {
            "new_referents": [],
            "case": {"46.1.0": NON_PERSON_REF},
            "pro_drop": {"46.6": NON_PERSON_REF, "48.3": NON_PERSON_REF},
            "role_np": {"45.7-8.8": "Montagna"},
            "setting": [{"mode": "carry", "surface": "-"}],
            "cast": [{"id": "Dante", "status": "present", "basis": [44, 48]}],
        }
        _rec_bad, probs_bad = _assemble_turn2a(
            bad_undeclared, pkt, self.adapter, pool, self.readings[(44, 48)], False, ["Dante"], {}, {}
        )
        self.assertTrue(any("declare it in `new_referents`" in p for p in probs_bad), probs_bad)

        # 2. Hyphenated slug ID `leone-feroce` must be rejected.
        bad_slug = {
            "new_referents": [{"id": "leone-feroce", "kind": "individual"}],
            "case": {"46.1.0": "leone-feroce"},
            "pro_drop": {"46.6": "leone-feroce", "48.3": NON_PERSON_REF},
            "role_np": {"45.7-8.8": "leone-feroce"},
            "setting": [{"mode": "carry", "surface": "-"}],
            "cast": [
                {"id": "Dante", "status": "present", "basis": [44, 48]},
                {"id": "leone-feroce", "status": "present", "basis": [45, 48]},
            ],
        }
        _rec_slug, probs_slug = _assemble_turn2a(
            bad_slug, pkt, self.adapter, pool, self.readings[(44, 48)], False, ["Dante"], {}, {}
        )
        self.assertTrue(any("hyphenated slug" in p for p in probs_slug), probs_slug)

        # 3. List-shaped `cast` + list-shaped `case` + `[carry, explicit]` setting all normalize cleanly!
        good_list_shape = {
            "new_referents": [{"id": "Leone", "kind": "individual"}],
            "case": [{"coord": "46.1.0", "ref": "Leone"}],
            "pro_drop": {"46.6": "Leone", "48.3": NON_PERSON_REF},
            "role_np": {"45.7-8.8": "Leone"},
            "setting": [
                {"mode": "carry", "surface": "-", "basis": [44, 48]},
                {"mode": "explicit", "surface": "l'erta", "en": "the slope", "basis": [44, 44]},
            ],
            "cast": [
                {"id": "Dante", "status": "present", "basis": [44, 48]},
                {"who": "Leone", "status": "present", "basis": [45, 48]},
            ],
        }
        rec_ok, probs_ok = _assemble_turn2a(
            good_list_shape, pkt, self.adapter, pool, self.readings[(44, 48)], False, ["Dante"], {}, {}
        )
        self.assertEqual(probs_ok, [])
        self.assertEqual(len(rec_ok["setting"]), 1)
        self.assertEqual(rec_ok["setting"][0]["mode"], "explicit")
        self.assertEqual({c["ref"] for c in rec_ok["cast"]}, {"Dante", "Leone"})

    def test_relative_antecedent_resolution(self) -> None:
        veltro = [{"slot_type": "role_np", "coord": [101, 7, 8, 8], "ref": "Veltro"}]
        resolve, _, _ = self.adapter.build_token_resolver(veltro)
        self.assertEqual(self.adapter.relative_antecedent[(102, 2)], (101, 8))
        self.assertEqual(resolve((102, 2)), "Veltro")
        self.assertEqual(resolve((124, 4)), "Dio")  # che -> imperador, an entity head
        # Without a binding on the antecedent there is nothing to report.
        self.assertIsNone(self.adapter.build_token_resolver()[0]((102, 2)))
        # Other words inside a periphrasis do not name its referent; name parts still do.
        self.assertEqual(resolve((80, 1)), "Virgilio")
        self.assertIsNone(resolve((80, 7)))
        self.assertEqual(resolve((134, 9)), resolve((134, 8)))

    def test_antecedent_cycle_terminates(self) -> None:
        adapter = CantoAdapter("inferno", 1, self.scenes)
        adapter.relative_antecedent = {(6, 1): (15, 1), (15, 1): (6, 1)}
        self.assertIsNone(adapter.build_token_resolver()[0]((6, 1)))

    def test_skel_args_expand_conjuncts_and_noun_phrases(self) -> None:
        sk = self.adapter.skel_item_by_pos[(107, 3)]
        subj = next(a for a in sk.args if a.role == "subj")
        self.assertEqual(subj.head.np_text, "la vergine Cammilla")
        self.assertEqual([c.word for c in subj.conjuncts], ["Eurialo", "Turno", "Niso"])
        text = _format_skel_args(sk, self.adapter.build_token_resolver()[0])
        for name in ("->Camilla)", "->Eurialo)", "->Turno)", "->Niso)"):
            self.assertIn(name, text)

    def test_coref_syntax_hints(self) -> None:
        resolve, _, _ = self.adapter.build_token_resolver()
        hint = _pro_drop_syntax(self.adapter, (51, 4), resolve)
        self.assertIn("'molte genti'", hint)
        self.assertIn("acl:relcl of 49.3(lupa", hint)
        # 96.7 `uccide` hangs off 96.4 `'mpedisce`, whose subject is explicit.
        hint = _pro_drop_syntax(self.adapter, (96, 7), resolve)
        self.assertIn("advcl of predicate 96.4", hint)
        self.assertIn("subj=94.3(bestia", hint)
        # A coordinated predicate with an implicit subject points at that slot.
        self.assertIn("pro_drop 127.4", _pro_drop_syntax(self.adapter, (127, 7), resolve))
        item = self.adapter.case_item_by_coord[(102, 3, 0)]
        self.assertIn("obj of 102.4 'farà'", _case_syntax(self.adapter, item, resolve))

    def test_relations_reject_places_and_flag_negation(self) -> None:
        pkt = self.adapter.scene_packet(130, 135, "x")
        refs = {
            "Dante": _ref("Dante"),
            "Virgilio": _ref("Virgilio"),
            "Dio": _ref("Dio"),
            "Porta del Purgatorio": _ref("Porta del Purgatorio", "place"),
        }

        def rel(skel, pred, subj, obj):
            return {"skel": skel, "predicate": pred, "frame": "reported", "subj": subj, "obj": obj}

        rels, probs = _parse_and_filter_relations(
            {"relations": [rel([134, 4], "sees", "Dante", "Porta del Purgatorio")]}, pkt, refs, refs
        )
        self.assertEqual(rels, [])
        self.assertEqual([p.kind for p in probs], ["obj"])

        rels, probs = _parse_and_filter_relations(
            {
                "relations": [
                    rel([131, 7], "recognizes", "Virgilio", "Dio"),
                    rel([131, 7], "opposes", "Virgilio", "Dio"),
                    rel([133, 4], "guides", "Virgilio", "Dante"),
                ]
            },
            pkt,
            refs,
            refs,
        )
        self.assertEqual(probs, [])
        warned = _negation_warnings(rels, pkt)
        self.assertEqual(len(warned), 1)
        self.assertIn("recognizes", warned[0].detail)

    def test_relations_do_not_name_an_unknown_party(self) -> None:
        pkt = self.adapter.scene_packet(91, 99, "x")
        refs = {k: _ref(k) for k in ("Dante", "Virgilio", "Lupa")}

        def slot(kind, coord, ref):
            return {"slot_type": kind, "coord": coord, "ref": ref}

        def rel(skel, subj, obj, frame="reported"):
            return {"skel": skel, "predicate": "defeats", "frame": frame, "subj": subj, "obj": obj}

        def warned(rels, killed):
            coref = [
                slot("role_np", [94, 2, 3, 3], "Lupa"),
                slot("case", [94, 7, 0], "Dante"),
                slot("pro_drop", [96, 7], "Lupa"),
                slot("case", [96, 6, 0], killed),
            ]
            return [w.kind for w in _unknown_party_warnings(rels, pkt, self.adapter, refs, coref)]

        # "tanto lo 'mpedisce che l'uccide": the wolf kills whoever passes, not Dante.
        kills = [rel([96, 7], "Lupa", "Dante")]
        self.assertEqual(warned(kills, "(unknown)"), ["unknown_party"])
        self.assertEqual(warned(kills, "Dante"), [])
        self.assertEqual(warned([rel([96, 7], "Lupa", "Dante", "simile")], "(unknown)"), [])
        # A predicate without an unknown argument is not questioned.
        self.assertEqual(warned([rel([94, 8], "Dante", "Virgilio")], "(unknown)"), [])

    def test_relative_clause_hint(self) -> None:
        resolve, _, _ = self.adapter.build_token_resolver()

        def hint(coord):
            return _case_syntax(self.adapter, self.adapter.case_item_by_coord[coord], resolve)

        # "color cui tu fai cotanto mesti"
        self.assertIn(
            "relative clause: 135.5 'fai' [subj=135.4(tu), obj=cui (= this slot), "
            "attr=135.7(mesti) 'sad, sorrowful']",
            hint((135, 2, 0)),
        )
        # "altrui" has none.
        self.assertNotIn("relative clause", hint((95, 3, 0)))

    def test_places_are_figures_only_when_called_upon(self) -> None:
        def packet(canticle, canto, scene):
            return CantoAdapter(canticle, canto, load_scenes(canticle, canto)[1]).scene_packet(*scene, "x")

        self.assertEqual(self.adapter.addressed_places, ())
        pkt = packet("inferno", 26, (1, 12))
        self.assertEqual(pkt.addressed_places, {"Firenze"})
        self.assertEqual(packet("purgatorio", 6, (76, 84)).addressed_places, {"Italia"})

        refs = {
            "Dante": _ref("Dante"),
            "Firenze": _ref("Firenze", "place", "PLACE"),
            "Prato": _ref("Prato", "place", "PLACE"),
        }
        skel = next(sk.coord for sk in pkt.skel_items if sk.lemma == "godere")
        rels, probs = _parse_and_filter_relations(
            {
                "relations": [
                    {"skel": list(skel), "predicate": "rebukes", "frame": "literal", "subj": "Dante", "obj": o}
                    for o in ("Firenze", "Prato")
                ]
            },
            pkt,
            refs,
            refs,
        )
        self.assertEqual([r["obj"] for r in rels], ["Firenze"])
        self.assertEqual([p.kind for p in probs], ["obj"])

    def test_relation_lines_follow_the_predicate(self) -> None:
        pkt = self.adapter.scene_packet(130, 135, "x")
        refs = {"Dante": _ref("Dante"), "Virgilio": _ref("Virgilio")}
        base = {"skel": [133, 4], "subj": "Virgilio", "obj": "Dante", "lines": [130, 135]}
        rels, probs = _parse_and_filter_relations(
            {
                "relations": [
                    {**base, "predicate": "guides", "frame": "reported"},
                    {**base, "predicate": "compares", "frame": "simile"},
                ]
            },
            pkt,
            refs,
            refs,
        )
        self.assertEqual(probs, [])
        self.assertEqual([r["lines"] for r in rels], [[133, 133], [130, 135]])

    def test_impersonal_subjects_are_fixed_by_code(self) -> None:
        items = self.adapter.pro_drop_by_coord
        # "parea che l'aere ne tremesse", "quando che sia"
        self.assertEqual(items[(48, 3)].pre_ref, NON_PERSON_REF)
        self.assertEqual(items[(120, 3)].pre_ref, NON_PERSON_REF)
        # "chi per lungo silenzio parea fioco", "contra me venisse"
        self.assertIsNone(items[(63, 5)].pre_ref)
        self.assertIsNone(items[(46, 6)].pre_ref)

        self.assertFalse(is_impersonal("essere", "3 sg.", ("subj", "attr", "ccomp"), ()))
        self.assertFalse(is_impersonal("dire", "3 sg.", ("subj", "ccomp"), ()))
        self.assertFalse(is_impersonal("parere", "2 sg.", ("subj", "ccomp"), ()))

        _, rec, _ = self._assemble((44, 48), {})
        slot = next(c for c in rec["coref"] if c["coord"] == [48, 3])
        self.assertEqual((slot["ref"], slot["source"]), (NON_PERSON_REF, "code"))
        self.assertNotIn(NON_PERSON_REF, rec["referents"])

    def test_soft_warning_is_given_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = CorefAdapter(root=Path(tmp)).load_canto("inferno", 1).state
        warning = Violation(82, "cast_presence", "Lupa")
        self.assertEqual(state.first_time((82, 90), [warning]), [warning])
        self.assertEqual(state.first_time((82, 90), [warning]), [])
        self.assertEqual(state.first_time((91, 99), [warning]), [warning])

    def test_presence_warnings(self) -> None:
        def warned(scene, coref, speech=(), prior=None):
            rec = {
                "referents": {n: _ref(n) for n in ("Dante", "Virgilio", "Lonza", "Lupa")},
                "coref": coref,
                "speech": list(speech),
                "cast": [
                    {"ref": n, "status": "present", "source": "llm", "basis": list(scene)}
                    for n in ("Dante", "Virgilio", "Lonza", "Lupa")
                ],
            }
            pkt = self.adapter.scene_packet(*scene, "x")
            return {
                v.detail.split("'")[1]: v.detail
                for v in _presence_warnings(rec, pkt, self.adapter, prior or {})
            }

        spoke = {"1:67": {"speaker": "Virgilio", "addressee": "Dante"}}
        # Narrated on stage: Lupa is fine; Lonza has no trace here; a past speaker may stand by.
        got = warned((49, 60), [{"slot_type": "case", "coord": [52, 1, 0], "ref": "Lupa"}], prior=spoke)
        self.assertEqual(set(got), {"Lonza"})
        # Referred to only inside Virgil's speech.
        got = warned((100, 105), [{"slot_type": "case", "coord": [102, 3, 0], "ref": "Lupa"}], prior=spoke)
        self.assertIn("only direct speech", got["Lupa"])
        self.assertIn("nothing in this scene", got["Lonza"])

    def test_earlier_declared_referents_are_candidates(self) -> None:
        pkt = self.adapter.scene_packet(130, 135, "x")
        prior = {
            "spiriti dolenti": _ref("spiriti dolenti", "class"),
            "un colle": _ref("un colle", "place"),
            "quella valle": _ref("quella valle", "place"),
            "quei che acquista": _ref("quei che acquista", "hypothetical-simile"),
            "Eurialo e Niso": _ref("Eurialo e Niso", "set"),
        }
        pool, text = _format_known_referents(
            pkt, [], prior, {"spiriti dolenti": (116, "li antichi spiriti dolenti")}
        )
        self.assertEqual(set(prior) & set(pool), {"spiriti dolenti", "un colle"})
        self.assertIn("introduced at line 116: 'li antichi spiriti dolenti'", text)
        # Reusing one needs no new declaration; an article makes no new place.
        _, rec, probs = self._assemble(
            (130, 135),
            {"case": {"135.2.0": "spiriti dolenti"}, "role_np": {"130.5-5.5": "Virgilio", "135.2-7.2": "spiriti dolenti"},
             "speech": {"1:130": {"speaker": "Dante", "addressee": "Virgilio"}}},
            prior_refs=prior,
        )
        self.assertEqual(probs, [])
        self.assertEqual(rec["referents"]["spiriti dolenti"]["kind"], "class")
        _, rec, _ = self._assemble((22, 30), {"role_np": {"29.1-4.3": "colle"}}, prior_refs=prior)
        self.assertNotIn("colle", rec["referents"])

    def test_departed_beasts_leave_the_stage(self) -> None:
        said = {"1:93": {"quote_id": "1:93", "speaker": "Virgilio", "addressee": "Dante"}}
        lupa = {"cast": {"Lupa": {"status": "present"}}}

        def status(scene, draft, seen=("Lupa",)):
            _, rec, _ = self._assemble(scene, {**lupa, **draft}, said, seen=seen)
            return {c["ref"]: (c["status"], c["source"]) for c in rec["cast"]}.get("Lupa"), rec

        # Pointed at: "Vedi la bestia", "questa bestia".
        for scene, np in (((82, 90), "88.2-3.3"), ((91, 99), "94.2-3.3")):
            pkt = self.adapter.scene_packet(*scene, "x")
            key = next(
                (k for it in pkt.role_np_items
                 if (k := f"{it.coord[0]}.{it.coord[1]}-{it.coord[2]}.{it.coord[3]}").split("-")[0]
                 == np.split("-")[0]),
                None,
            )
            self.assertIsNotNone(key, np)
            got, rec = status(scene, {"role_np": {key: "Lupa"}})
            self.assertEqual(got, ("present", "llm"))
            self.assertNotIn(
                "'Lupa'", " ".join(v.detail for v in _presence_warnings(rec, pkt, self.adapter, said))
            )
        # Spoken of, absent, and new in this scene.
        self.assertEqual(status((100, 105), {"case": {"102.3.0": "Lupa"}})[0], ("mentioned", "code"))
        got, rec = status((112, 120), {})
        self.assertIsNone(got)
        self.assertNotIn("Lupa", rec["referents"])
        self.assertEqual(status((112, 120), {}, seen=())[0], ("present", "llm"))

    def test_pointing_in_speech(self) -> None:
        def pointed(canticle, canto, name):
            ad = CantoAdapter(canticle, canto, load_scenes(canticle, canto)[1])
            return [
                (pos[0], ad.is_pointed_at(pos))
                for pos, m in sorted(ad.entity_head_ref.items())
                if m.canonical == name and ad.canto.enclosing_quote(pos)
            ]

        self.assertEqual(pointed("inferno", 9, "Megera"), [(46, True)])
        self.assertEqual(pointed("inferno", 21, "Alichino"), [(118, True)])
        self.assertEqual(pointed("inferno", 33, "Malebranche"), [(142, False)])

    def _assemble(self, scene, draft, prior_speech=None, prior_refs=None, seen=()):
        pkt = self.adapter.scene_packet(*scene, "x")
        pool, _ = _format_known_referents(pkt, [], prior_refs or {})
        base = {
            "case": {
                ".".join(map(str, it.coord)): NON_PERSON_REF
                for it in pkt.case_items
                if not it.pre_ref and not it.quote_party
            },
            "pro_drop": {
                ".".join(map(str, it.coord)): NON_PERSON_REF
                for it in pkt.pro_drop_items
                if not it.pre_ref and not it.quote_party
            },
            "setting": [{"mode": "carry", "surface": "-"}],
        }
        for key, value in draft.items():
            base[key] = {**base.get(key, {}), **value}
        rec, probs = _assemble_turn2a(
            base, pkt, self.adapter, pool, "prose", False, [], prior_speech or {}, prior_refs or {},
            seen_present=seen,
        )
        return pkt, rec, probs

    def test_quote_slots_follow_speech(self) -> None:
        said = {"1:93": {"quote_id": "1:93", "speaker": "Virgilio", "addressee": "Dante"}}

        def refs(rec):
            return {tuple(c["coord"]): (c["ref"], c["source"]) for c in rec["coref"]}

        # A quote opened in an earlier scene: nothing to ask, both persons are known.
        _, rec, probs = self._assemble((112, 120), {}, said)
        self.assertEqual(probs, [])
        self.assertEqual(refs(rec)[(113, 3, 0)], ("Virgilio", "speech"))
        self.assertEqual(refs(rec)[(116, 1)], ("Dante", "speech"))
        # The model may still name someone else for a single slot.
        _, rec, probs = self._assemble((112, 120), {"case": {"113.2.0": "Dio"}}, said)
        self.assertEqual(probs, [])
        self.assertEqual(refs(rec)[(113, 2, 0)], ("Dio", "llm"))
        # Without a known party the slot is reported, not guessed.
        _, rec, probs = self._assemble((112, 120), {})
        self.assertTrue(any("give the speaker of quote '1:93'" in p for p in probs), probs)
        # Speech answered in this scene fills its own quote.
        _, rec, probs = self._assemble(
            (82, 90), {"speech": {"1:82": {"speaker": "Dante", "addressee": "Virgilio"}}}
        )
        self.assertEqual(refs(rec)[(86, 1, 0)], ("Virgilio", "speech"))
        self.assertEqual(refs(rec)[(88, 1)], ("Virgilio", "speech"))

    def test_omitted_cast_is_filled(self) -> None:
        # Narrated figure: entered as `mentioned`, with a warning to confirm it.
        pkt, rec, probs = self._assemble((31, 36), {"role_np": {"32.1-6.2": "Lonza"}})
        self.assertEqual(probs, [])
        fig = next(c for c in rec["cast"] if c["ref"] == "Lonza")
        self.assertEqual((fig["status"], fig["source"], fig["basis"]), ("mentioned", "code", [32, 32]))
        warned = _presence_warnings(rec, pkt, self.adapter, {})
        self.assertEqual([v.kind for v in warned], ["cast_filled"])
        # Figure of a speech: `mentioned` needs no confirmation.
        said = {"1:93": {"quote_id": "1:93", "speaker": "Virgilio", "addressee": "Dante"}}
        pkt, rec, probs = self._assemble((106, 111), {}, said)
        self.assertEqual(probs, [])
        self.assertLessEqual({"Camilla", "Eurialo", "Turno", "Niso"}, {c["ref"] for c in rec["cast"]})
        self.assertEqual(_presence_warnings(rec, pkt, self.adapter, said), [])

    def test_patched_speech_moves_its_slots(self) -> None:
        said = {
            "quote_id": "1:93", "speaker": "Dante", "speaker_source": "llm", "signal": "llm",
            "addressee": "Virgilio", "addressee_source": "llm", "basis": [93, 99],
        }
        refs = {"Dante": _ref("Dante"), "Virgilio": _ref("Virgilio")}
        first = {"scene": [91, 99], "title": "a", "referents": refs, "coref": [], "speech": [said]}
        _, later, probs = self._assemble((112, 120), {}, {"1:93": said})
        self.assertEqual(probs, [])
        with tempfile.TemporaryDirectory() as tmp:
            write_interpretation(
                CantoInterpretation("inferno", 1, {}, "x", [first, later]), root=Path(tmp)
            )
            sess = InterpretationSession("inferno", 1, root=Path(tmp))
            sess.patch_speech((91, 99), "1:93", speaker="Virgilio", addressee="Dante")
            got = {tuple(c["coord"]): c["ref"] for c in sess.scene(112, 120)["coref"]}
        self.assertEqual((got[(113, 3, 0)], got[(116, 1)]), ("Virgilio", "Dante"))


if __name__ == "__main__":
    unittest.main()

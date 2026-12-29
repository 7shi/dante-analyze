from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
ROOT_DIR = PACKAGE_DIR.parent

# Analysis outputs live at the project root, alongside the pass scripts.
SCENE_DIR = ROOT_DIR / "01-scenes"    # scene JSON: 01-scenes/<canticle>/NN.json (committed)
INTERPRETATIONS_DIR = ROOT_DIR / "interpretations"  # hand-edited tables
RELATIONS_DIR = ROOT_DIR / "07-relations"  # 07-relations/<canticle>/NN.txt (v1 output, frozen)
KG_DIR = ROOT_DIR / "08-kg"              # 08-kg/<canticle>/{nodes,edges,speech_edges}.jsonl (v1 output, frozen)
LOCATION_DIR = ROOT_DIR / "09-location"  # location.py writes 09-location/<canticle>/NN.txt
TOPOGRAPHY_DIR = ROOT_DIR / "10-topography"  # topography.py writes 10-topography/<canticle>.txt (per-canticle)
PRESENCE_DIR = ROOT_DIR / "11-presence"  # 11-presence/<canticle>/NN.txt (v1 output, frozen)
COHORT_DIR = ROOT_DIR / "13-cohort"        # 13-cohort/<canticle>/NN.txt (per-scene; v1 output, frozen);
                                           # rollup.py writes 13-cohort/<canticle>.txt (per-region)
LOCK_DIR = ROOT_DIR / "14-lock"            # 14-lock/<canticle>/NN.toml (per-canto; v1 output, frozen)
DIGEST_DIR = ROOT_DIR / "15-digest"        # 15-digest/<canticle>/NN.txt (per-scene en/ja; v1 output, frozen)

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
ROOT_DIR = PACKAGE_DIR.parent

# Analysis outputs live at the project root, alongside the pass scripts.
SCENE_DIR = ROOT_DIR / "01-scenes"    # scene JSON: 01-scenes/<canticle>/NN.json (committed)
INTERPRETATIONS_DIR = ROOT_DIR / "interpretations"  # hand-edited tables
KG_DIR = ROOT_DIR / "08-kg"              # 08-kg/<canticle>/{nodes,edges,speech_edges}.jsonl (v1 output, frozen)
LOCK_DIR = ROOT_DIR / "14-lock"            # 14-lock/<canticle>/NN.toml (per-canto; v1 output, frozen)
DIGEST_DIR = ROOT_DIR / "15-digest"        # 15-digest/<canticle>/NN.txt (per-scene en/ja; v1 output, frozen)

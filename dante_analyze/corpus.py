"""Inputs of the passes: the verses, from `dante-corpus`, and the scenes, from `01-scenes`."""
import json

import dante_corpus as dc

from ._paths import SCENE_DIR


def read_lines(canticle, canto):
    """The verses of a canto, in order."""
    return [line.text for line in dc.canto(canticle, canto).lines()]


def available_cantos(canticle):
    """Cantos that are divided into scenes, in order."""
    return sorted(int(p.stem) for p in (SCENE_DIR / canticle).glob("[0-9][0-9].json"))


def load_scenes(canticle, canto):
    """(canto_title, [(start, end, scene_name), …]) from scene JSON."""
    path = SCENE_DIR / canticle / f"{canto:02d}.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    scenes = sorted(
        (s["start_line"], s["end_line"], s["scene_name"])
        for s in payload["scenes"]
    )
    return payload["canto_title"], scenes

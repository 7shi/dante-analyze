"""The hand-edited table of `interpretations/tables/`: what verbs relate."""
from __future__ import annotations

import csv
from functools import cache

from ._paths import INTERPRETATIONS_DIR

TABLES_DIR = INTERPRETATIONS_DIR / "tables"

# The relation labels of v1 (those of the edges of the removed `08-kg`), without the residual `relates-to`.
LABELS = frozenset({
    "speaks-to", "addresses", "asks", "answers", "tells", "commands", "warns", "rebukes", "praises", "prophesies",
    "calls", "pleads-with", "names", "sees", "hears", "meets", "recognizes", "guides", "follows", "brings", "sends",
    "gives", "shows", "touches", "strikes", "defeats", "chases", "punishes", "protects", "compares", "opposes",
})


@cache
def verb_labels() -> dict[tuple[str, str], str]:
    """(verb lemma, obj | to | con | dietro) -> one of `LABELS`, for verbs that have one meaning."""
    return {(row["lemma"], row["role"]): row["label"] for row in _table("verbs")}


def _table(name: str) -> list[dict[str, str]]:
    with (TABLES_DIR / f"{name}.tsv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))

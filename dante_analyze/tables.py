"""The hand-edited table of `interpretations/tables/`: what verbs relate."""
from __future__ import annotations

import csv
from functools import cache

from ._paths import INTERPRETATIONS_DIR

TABLES_DIR = INTERPRETATIONS_DIR / "tables"


@cache
def verb_labels() -> dict[tuple[str, str], str]:
    """(verb lemma, obj | to | con) -> one of the 31 relation labels, for verbs that have one meaning."""
    return {(row["lemma"], row["role"]): row["label"] for row in _table("verbs")}


def _table(name: str) -> list[dict[str, str]]:
    with (TABLES_DIR / f"{name}.tsv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))

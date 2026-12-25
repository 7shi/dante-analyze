"""The hand-edited tables of `interpretations/tables/`: which nouns are persons, what verbs relate."""
from __future__ import annotations

import csv
from functools import cache

from ._paths import INTERPRETATIONS_DIR

TABLES_DIR = INTERPRETATIONS_DIR / "tables"


@cache
def noun_kinds() -> dict[str, str]:
    """Noun lemma -> person | creature | either. A noun that is not listed is a thing."""
    return {row["lemma"]: row["kind"] for row in _table("nouns")}


@cache
def verb_labels() -> dict[tuple[str, str], str]:
    """(verb lemma, obj | to | con) -> one of the 31 relation labels, for verbs that have one meaning."""
    return {(row["lemma"], row["role"]): row["label"] for row in _table("verbs")}


def _table(name: str) -> list[dict[str, str]]:
    with (TABLES_DIR / f"{name}.tsv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))

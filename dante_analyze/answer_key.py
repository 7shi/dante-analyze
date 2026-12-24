"""Hand-made answers for scoring (`ref/answers/`). For measurement only: no pass may read them.

    uv run python -m dante_analyze.answer_key        # experiment X3: score the link rules
"""
from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import dante_corpus as dc

from ._paths import ROOT_DIR

ANSWERS_DIR = ROOT_DIR / "ref" / "answers"
KINDS = ("pronoun", "subject", "phrase", "speaker", "addressee")
CONFIDENCES = ("high", "medium", "disputed")


@dataclass(frozen=True)
class Answer:
    """One row: what the mention or quote at `coord` refers to, and what else is accepted."""

    kind: str
    coord: str
    word: str
    answer: str
    also: tuple[str, ...]
    confidence: str
    reason: str

    def accepts(self, figure: str) -> bool:
        return figure == self.answer or figure in self.also


class AnswerKey:
    def __init__(self, canticle: str, number: int, *, directory: Path = ANSWERS_DIR):
        with (directory / f"{canticle}-{number:02}.tsv").open(encoding="utf-8", newline="") as stream:
            rows = [Answer(**{**row, "also": tuple(filter(None, row["also"].split(";")))})
                    for row in csv.DictReader(stream, delimiter="\t", quoting=csv.QUOTE_NONE)]
        self.canto = dc.canto(canticle, number)
        self.mentions = {r.coord: r for r in rows if r.kind in ("pronoun", "subject", "phrase")}
        self.speakers = {r.coord: r for r in rows if r.kind == "speaker"}
        self.addressees = {r.coord: r for r in rows if r.kind == "addressee"}
        self.rows = tuple(rows)
        self._antecedents = {(s.line, s.token): s.antecedent for s in self.canto.case_slots()
                             if s.is_relative and s.antecedent}

    def at(self, mention: dc.Mention) -> Answer | None:
        """The row of a mention. A relative pronoun has that of its antecedent."""
        seen = set()
        while mention.pos in self._antecedents and not mention.part and mention not in seen:
            seen.add(mention)
            mention = dc.Mention(*self._antecedents[mention.pos])
        return self.mentions.get(str(mention))


def same(a: Answer, b: Answer) -> bool:
    """Whether two rows can name one figure."""
    return bool({a.answer, *a.also} & {b.answer, *b.also})


def score_links(key: AnswerKey) -> tuple[Counter, list[tuple[dc.Link, Answer, Answer]]]:
    """Counts of (rule, right | wrong | unscored), and the wrong links.

    A link of a relative pronoun to its antecedent is what the key itself relies on, and so is
    unscored, like a link with an end that the key does not list.
    """
    counts: Counter = Counter()
    wrong = []
    for link in key.canto.links():
        a, b = key.at(link.source), key.at(link.target)
        if link.rule == "relative" or a is None or b is None:
            counts[link.rule, "unscored"] += 1
        elif same(a, b):
            counts[link.rule, "right"] += 1
        else:
            counts[link.rule, "wrong"] += 1
            wrong.append((link, a, b))
    return counts, wrong


def main() -> None:
    for number in (1, 5):
        key = AnswerKey("inferno", number)
        counts, wrong = score_links(key)
        print(f"inferno {number}")
        for rule in sorted({r for r, _ in counts}):
            print(f"  {rule:<16}" + "  ".join(
                f"{state} {counts[rule, state]:>3}" for state in ("right", "wrong", "unscored")))
        for link, a, b in wrong:
            print(f"  wrong: {link.source} {a.word} = {a.answer}  ->  {link.target} {b.word} = {b.answer}"
                  f"  [{link.rule}, {link.status}]")


if __name__ == "__main__":
    main()

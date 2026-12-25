"""Score the answers of a run against `ref/answers/`: experiments X1 and X2.

Two scores: each answer by itself, and the figure each position has after joining. A high first
and a low second score mean that errors spread along the chains.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import dante_corpus as dc

from .answer_key import Answer, AnswerKey
from .corpus import load_scenes
from .corpus_adapter import CantoAdapter
from .frame import NARRATOR, TRAVELLERS, Frame, Node, parse_mention
from .questions import ANYONE, CLAUSE, NONE, Questions, Reply, load_answers

_PAIR = "Dante e Virgilio"


@dataclass
class Score:
    answers: Counter = field(default_factory=Counter)   # (question kind, right | wrong | unscored)
    figures: Counter = field(default_factory=Counter)   # right | wrong | open
    wrong: list[str] = field(default_factory=list)
    unscored: list[str] = field(default_factory=list)


def is_member(figure: str, group: str) -> bool:
    """`Francesca da Rimini` is one of `Francesca e Paolo`."""
    parts = group.split(" e ")
    return len(parts) > 1 and figure.split()[0] in parts


def name_matches(name: str, figure: str) -> bool | None:
    """Whether a name an answer gave covers a label of the key; None if the label is a
    description and not a name."""
    parts = [p.split()[0] for p in figure.split(" e ")]
    if not all(p[:1].isupper() for p in parts):
        return True if name.casefold() == figure.casefold() else None
    given = set(re.findall(r"\w+", name))
    return set(parts) <= given and (len(parts) > 1 or " e " not in name)


class Scorer:
    def __init__(self, key: AnswerKey):
        self.key = key

    def labels(self, node: str, members: tuple[str, ...] = ()) -> set[str]:
        """What the key calls the thing that an option stands for."""
        role, _, rest = node.partition(":")
        if node == NARRATOR:
            return {"Dante"}
        if node == TRAVELLERS:
            return {_PAIR}
        if role in ("speaker", "addressee"):
            row = getattr(self.key, role + "s").get(rest)
            named = [self.key.at(m) for x in members if (m := parse_mention(x)) and not m.part]
            named = [r.answer for r in named if r and r.kind == "phrase"][:1]   # a whole group speaks
            return set(named) or ({row.answer} if row else set())
        if role == "both":
            pair = {self.key.speakers[rest].answer, self.key.addressees[rest].answer}
            return {" e ".join(sorted(p.split()[0] for p in pair))}
        if role == "with":
            return {_PAIR} if self.key.addressees[rest].answer == "Dante" else set()
        if role == "one":
            return set()
        rows = [self.key.at(parse_mention(m)) for m in (node, *members)]
        return next(({r.answer} for r in rows if r), set())

    def accepts(self, row: Answer, option: dict) -> bool:
        node = option["node"]
        if node.startswith("one:"):
            return any(is_member(row.answer, x) for x in self.labels(node[4:], tuple(option["members"])))
        return any(row.accepts(x) for x in self.labels(node, tuple(option["members"])))

    def expected(self, question_id: str) -> Answer | None:
        base = question_id.removesuffix(":wide")
        role, _, rest = base.partition(":")
        if role in ("speaker", "addressee"):
            return getattr(self.key, role + "s").get(rest)
        return self.key.mentions.get(rest)

    def judge(self, rec: dict) -> bool | None:
        """Whether one recorded answer is right."""
        row = self.expected(rec["id"])
        if row is None:
            return None
        if rec["kind"] == "Identity" and rec["answer"] == ANYONE:
            return row.accepts(ANYONE)
        if rec["kind"] == "Identity":
            verdicts = [name_matches(rec["answer"], x) for x in (row.answer, *row.also)]
            return True if True in verdicts else None if None in verdicts else False
        offered = [o for o in rec["options"] if o["node"] not in (NONE, CLAUSE, ANYONE)]
        if rec["answer"] in (CLAUSE, ANYONE):
            return row.accepts(rec["answer"])
        if rec["answer"] == NONE:
            return not any(self.accepts(row, o) for o in offered) and not any(
                row.accepts(o["node"]) for o in rec["options"] if o["node"] in (CLAUSE, ANYONE))
        return self.accepts(row, next(o for o in offered if o["node"] == rec["answer"]))

    def figure(self, frame: Frame, node: Node, row: Answer, clauses: set,
               anyone: set = frozenset()) -> str:
        """right | wrong | open, for the group a position ended in. A group is what most of its
        noun phrases are by the key, unless it was given the name of someone else."""
        root = frame.root(node)
        members = frame.members(node)
        if set(members) & (clauses | frame.impersonal):
            return "right" if row.accepts(CLAUSE) else "wrong"
        if set(members) & anyone:
            return "right" if row.accepts(ANYONE) else "wrong"
        if not frame.is_settled(node):
            return "open"
        found: Counter = Counter()
        for n in members:
            if isinstance(n, dc.Mention):
                if frame.is_noun(n) and n not in frame.descriptions or n in frame.openers:
                    found.update({a.answer} if (a := self.key.at(n)) else ())
            elif n in (NARRATOR, TRAVELLERS) or n.startswith(("both:", "with:")):
                found.update(self.labels(n))
        name = frame.names.get(root)
        verdicts = [name_matches(name, x) for x in (row.answer, *row.also)] if name else [None]
        if found:
            right = sum(n for x, n in found.items() if row.accepts(x))
            return "right" if right * 2 > found.total() and set(verdicts) != {False} else "wrong"
        return "right" if True in verdicts else "open" if None in verdicts else "wrong"


def score(path: Path, canticle: str, canto: int) -> Score:
    records = load_answers(path)
    header = json.loads(path.read_text(encoding="utf-8").split("\n", 1)[0])
    lines = tuple(header["lines"])
    _, scenes = load_scenes(canticle, canto)
    questions = Questions(CantoAdapter(canticle, canto, scenes), lines=lines)
    scorer = Scorer(AnswerKey(canticle, canto))
    out = Score()
    for q in questions.ask():
        rec = records.get(q.id)
        if rec is None:
            continue
        questions.answer(q, Reply(rec["answer"], rec["line"]))
        verdict = scorer.judge(rec)
        state = {True: "right", False: "wrong", None: "unscored"}[verdict]
        out.answers[q.kind, state] += 1
        if verdict is not True:
            row = scorer.expected(q.id)
            text = next((o["text"] for o in rec["options"] if o["node"] == rec["answer"]), rec["answer"])
            (out.wrong if verdict is False else out.unscored).append(
                f"{q.id}: {text}" + (f"  (key: {row.answer})" if row else ""))
    frame = questions.frame
    rows = [(m, scorer.key.mentions.get(str(m))) for m in frame.slots if lines[0] <= m.line <= lines[1]]
    for qid, qc in questions.contexts.items():
        if lines[0] <= qc.span.start_line <= lines[1]:
            rows += [(f"speaker:{qid}", scorer.key.speakers.get(qid)),
                     (f"addressee:{qid}", scorer.key.addressees.get(qid))]
    for node, row in rows:
        if row:
            out.figures[scorer.figure(frame, node, row, questions.clauses, questions.anyone)] += 1
    return out


def usage(log: Path) -> dict[str, float]:
    """Calls, tokens and seconds of a run, from its request log."""
    found: Counter = Counter()
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if rec.get("record") == "llm_response":
                found["calls"] += 1
                for k in ("input_tokens", "output_tokens", "thought_tokens", "duration_seconds"):
                    found[k] += rec.get(k) or 0
    return dict(found)

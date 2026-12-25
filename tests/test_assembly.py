"""Figures, events, speech, presence and corrections from scripted answers, with no model."""
from __future__ import annotations

import tempfile
import unittest
from functools import cache
from pathlib import Path

import dante_corpus as dc

from dante_analyze.answer_key import AnswerKey
from dante_analyze.assembly import Assembly, Correction, guide, load_corrections, noun_kinds, verb_labels
from dante_analyze.interpretation import CLOSED_VOCAB
from dante_analyze.questions import Questions, Reply, record
from dante_analyze.scoring import Scorer

from tests.test_questions import adapter as load_adapter, key_reply

M = dc.Mention
adapter = cache(load_adapter)


def answers(number: int, change: dict[str, str] | None = None) -> dict[str, dict]:
    questions, scorer, out = Questions(adapter(number)), Scorer(AnswerKey("inferno", number)), {}
    for q in questions.ask():
        reply = key_reply(q, scorer)
        if q.id in (change or {}):
            reply = Reply(change[q.id], q.at[0])
        questions.answer(q, reply)
        out[q.id] = record(q, reply)
    return out


class AssemblyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.answers = {n: answers(n, {"ref:94.8": "travellers", "ref:95.6": "travellers"} if n == 5 else None)
                       for n in (1, 5)}
        cls.done = {n: Assembly(adapter(n), cls.answers[n]) for n in (1, 5)}

    def corrected(self, *rows: Correction) -> Assembly:
        return Assembly(adapter(5), self.answers[5], rows)

    def test_figures(self) -> None:
        for a in self.done.values():
            self.assertEqual(([], []), (a.missing, a.stale))
            self.assertEqual(len(a.figures), len({f.id for f in a.figures}))
        five = self.done[5]
        pair = five.figure(M(80, 5))
        self.assertEqual({"Francesca da Rimini", "Paolo"}, {p.id for p in pair.parts})
        company = five.figure(M(95, 6))                                     # a voi
        self.assertEqual("Dante e Virgilio", company.name)
        self.assertIs(company, five.figure(M(94, 8)))
        self.assertEqual({"Dante", "Virgilio"}, {p.id for p in company.parts})

    def test_events(self) -> None:
        found = {(e.at[0], e.lemma): {r: [f.id for f in fs] for r, fs in e.args} for e in self.done[5].events}
        self.assertEqual({"subj": ["Paolo"], "iobj": ["Francesca da Rimini"]}, found[136, "baciare"])
        self.assertEqual({"subj": ["Amore"], "obj": ["Paolo"]}, found[101, "prendere"])
        stays = next(e for e in self.done[5].events if e.at[0] == 105)
        self.assertTrue(stays.negated)
        self.assertEqual("5:88", stays.quote_id)

    def test_relations(self) -> None:
        def found(number: int, line: int) -> set:
            return {(x.subj.name, x.label, x.obj.name) for e in self.done[number].events if e.at[0] == line
                    for x in e.relations()}
        self.assertIn(("Paolo", "touches", "Francesca da Rimini"), found(5, 136))
        self.assertIn(("Virgilio", "guides", "Dante"), found(1, 133))
        self.assertIn(("Francesca e Paolo", "gives", "Dante e Virgilio"), found(5, 108))   # passive, da lor
        self.assertIn(("Amore", None, "Paolo"), found(5, 101))              # prendere has many meanings
        plea = next(e for e in self.done[1].events if e.at[0] == 89 and e.lemma == "aiutare")
        self.assertEqual("imperative", plea.mood)

    def test_kinds(self) -> None:
        kinds = {f.name: f.kind for n in (1, 5) for f in self.done[n].figures}
        self.assertEqual(("creature", "thing", "place", "person"),
                         (kinds["Lupa"], kinds["il viso"], kinds["Ravenna"], kinds["Paolo"]))
        five = {p.figure.name for p in self.done[5].presence}
        self.assertFalse({"il viso", "mare", "Ravenna"} & five)
        self.assertIn("32.2", {d.coord for d in self.done[1].doubts() if "Lonza" in d.reason})

    def test_tables(self) -> None:
        self.assertLessEqual(set(verb_labels().values()), set(CLOSED_VOCAB))
        self.assertLessEqual({role for _, role in verb_labels()}, {"obj", "to", "con"})
        self.assertEqual({"person", "creature", "either"}, set(noun_kinds().values()))

    def test_speech(self) -> None:
        found = {s.quote_id: s for s in self.done[5].speeches}
        self.assertEqual("Francesca da Rimini", found["5:88"].speaker.id)
        self.assertEqual({"speaker": "answer", "addressee": "syntax"}, found["5:88"].source)
        self.assertEqual("syntax", found["5:121"].source["speaker"])

    def test_presence(self) -> None:
        shown = {p.figure.id: p for p in self.done[5].presence}
        self.assertIn(140, shown["Paolo"].shown)                            # l'altro piangëa
        self.assertEqual((), shown["Semiramide"].shown)
        self.assertEqual((), shown["Dio"].shown)
        self.assertIn(107, shown["Francesca da Rimini"].shown)

    def test_corrections(self) -> None:
        a = self.corrected(
            Correction("position", "104.4", "costui", "Virgilio", "test"),
            Correction("figure", "68.1", "ombre", "=32.3", "test"),
            Correction("figure", "107.3", "chi", "Gianciotto Malatesta", "test"),
            Correction("position", "139.6", "questo", "(clause)", "test"),
            Correction("position", "speaker:5:52", "", "Minosse", "test"))
        self.assertEqual("Virgilio", a.figure(M(104, 4)).id)
        self.assertEqual("Paolo", a.figure(M(101, 2)).id)                   # the rest of the group stays
        self.assertIs(a.figure(M(32, 3)), a.figure(M(69, 1)))               # the whole group moves
        self.assertEqual("Gianciotto Malatesta", a.figure(M(107, 3)).id)
        self.assertIsNone(a.figure(M(139, 6)))
        speech = next(s for s in a.speeches if s.quote_id == "5:52")
        self.assertEqual(("Minosse", "correction"), (speech.speaker.id, speech.source["speaker"]))

    def test_correction_of_a_noun_nobody_asked_about(self) -> None:
        a = self.corrected(Correction("position", "134.5", "amante", "Lancillotto", "test"))
        self.assertEqual("Lancillotto", a.figure(M(134, 5)).name)

    def test_corrections_that_do_not_fit(self) -> None:
        for row in (Correction("position", "104.4", "colui", "Paolo", "test"),
                    Correction("position", "104.1:9", "mi", "Paolo", "test")):
            with self.assertRaises(ValueError):
                self.corrected(row)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "05.tsv"
            path.write_text("kind\tcoord\tword\tanswer\tsource\tnote\nposition\t13.7\tmolte\tanime\tCarlyle 5:13\t\n",
                            encoding="utf-8")
            self.assertEqual([Correction("position", "13.7", "molte", "anime", "Carlyle 5:13")],
                             load_corrections(path))
            path.write_text("kind\tcoord\tword\tanswer\tsource\tnote\nposition\t13.7\tmolte\tanime\t\t\n",
                            encoding="utf-8")
            with self.assertRaises(ValueError):                             # a correction names its source
                load_corrections(path)
            self.assertEqual([], load_corrections(Path(folder) / "06.tsv"))

    def test_doubts(self) -> None:
        change = {"ref:13.7": "7.5"}
        a = Assembly(adapter(5), answers(5, change))
        self.assertIn("differs in number", {d.coord: d.reason for d in a.doubts()}["13.7"])
        fixed = Assembly(adapter(5), answers(5, change),
                         [Correction("position", "13.7", "molte", "anime davanti a Minosse", "test")])
        self.assertNotIn("13.7", {d.coord for d in fixed.doubts()})

    def test_nothing_answered(self) -> None:
        a = Assembly(adapter(5), {})
        self.assertTrue(a.missing)
        self.assertIsNone(next(s for s in a.speeches if s.quote_id == "5:88").speaker)

    def test_guide(self) -> None:
        self.assertEqual(["Virgilio", "Virgilio", "Beatrice", "Beatrice", "Bernardo di Chiaravalle"],
                         [guide(*x) for x in (("inferno", 1), ("purgatorio", 30), ("purgatorio", 31),
                                              ("paradiso", 1), ("paradiso", 32))])


if __name__ == "__main__":
    unittest.main()

"""The answer key covers the open positions, and matches the verse."""
from __future__ import annotations

import unittest

from dante_analyze import CantoAdapter
from dante_analyze.answer_key import CONFIDENCES, KINDS, AnswerKey, score_links


class AnswerKeyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.keys = {n: AnswerKey("inferno", n) for n in (1, 5)}

    def test_every_slot_and_quote_has_an_answer(self) -> None:
        for number, key in self.keys.items():
            a = CantoAdapter("inferno", number)
            slots = {f"{l}.{t}" + (f":{i}" if "+" in x.pos else "")
                     for (l, t, i), x in a.case_item_by_coord.items()}
            slots |= {f"{l}.{t}:subj" for l, t in a.pro_drop_by_coord}
            self.assertEqual(set(), slots - set(key.mentions))
            quotes = {q.span.quote_id for q in a.quote_contexts}
            self.assertEqual(quotes, set(key.speakers))
            self.assertEqual(quotes, set(key.addressees))

    def test_rows_are_well_formed_and_match_the_verse(self) -> None:
        for key in self.keys.values():
            self.assertEqual(len(key.rows), len({(r.kind, r.coord) for r in key.rows}))
            for row in key.rows:
                self.assertIn(row.kind, KINDS)
                self.assertIn(row.confidence, CONFIDENCES)
                self.assertTrue(row.answer)
                self.assertNotIn(row.answer, row.also)
                if row.confidence != "high":
                    self.assertTrue(row.reason and (row.also or row.kind == "speaker"), row)
                if row.word:
                    line, token = map(int, row.coord.split(":")[0].split("."))
                    self.assertEqual(row.word, key.canto.line(line).tokens[token - 1])

    def test_link_rules_agree_with_the_key(self) -> None:
        for key in self.keys.values():
            _, wrong = score_links(key)
            self.assertEqual([], wrong)


if __name__ == "__main__":
    unittest.main()

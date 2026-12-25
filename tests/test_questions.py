"""The frame, the questions and their scoring, with scripted answers and no model."""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

import dante_corpus as dc
from dante_corpus.harness import CorpusRunner, RunConfig, StubGenerate

from dante_analyze import CantoAdapter, load_scenes
from dante_analyze.answer_key import AnswerKey
from dante_analyze.frame import NARRATOR, Frame
from dante_analyze.questions import (
    ANYONE, CLAUSE, NONE, QuestionAdapter, Questions, Reply, Session, answers_path, letter, load_answers,
    parse_reply, same_name,
)
from dante_analyze.scoring import Scorer, score


def adapter(number: int) -> CantoAdapter:
    return CantoAdapter("inferno", number, load_scenes("inferno", number)[1])


def key_reply(q, scorer: Scorer) -> Reply:
    """The answer the key gives, where the options hold it."""
    row = scorer.expected(q.id)
    if q.kind == "Identity":
        return Reply(row.answer if row else "unknown", q.at[0])
    if row.accepts("(clause)"):
        return Reply(CLAUSE, q.at[0])
    found = [o.node for o in q.options if o.node not in (NONE, CLAUSE, ANYONE)
             and scorer.accepts(row, {"node": o.node, "members": o.members})]
    found.sort(key=lambda n: not n.startswith("one:"))      # one speaks for the pair
    if not found and row.confidence != "disputed" and row.accepts(ANYONE) and any(o.node == ANYONE for o in q.options):
        return Reply(ANYONE, q.at[0])
    return Reply(found[0] if found else NONE, q.at[0])


class FrameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.frames = {n: Frame(adapter(n)) for n in (1, 5)}

    def same(self, canto: int, a, b) -> bool:
        frame = self.frames[canto]
        return frame.root(a) == frame.root(b)

    def test_syntax_joins_mentions(self) -> None:
        M = dc.Mention
        self.assertTrue(self.same(1, M(10, 1), NARRATOR))                       # Io, narration
        self.assertTrue(self.same(1, "speaker:1:65", NARRATOR))                 # gridai a lui
        self.assertTrue(self.same(1, "speaker:1:93", "speaker:1:91"))           # resumed quote
        self.assertTrue(self.same(5, "speaker:5:52", "speaker:5:54"))           # inquit on the second part
        self.assertTrue(self.same(5, M(80, 5), "addressee:5:80"))               # O anime affannate
        self.assertTrue(self.same(1, "speaker:1:67", M(73, 2, "subj")))         # Poeta fui
        self.assertEqual([], [c for f in self.frames.values() for c in f.conflicts])

    def test_what_settles_a_group(self) -> None:
        M = dc.Mention
        one, five = self.frames[1], self.frames[5]
        self.assertFalse(one.is_settled("speaker:1:91"))      # tua guida describes the speaker only
        self.assertTrue(one.is_settled(M(118, 3)))            # color che son contenti
        self.assertFalse(five.is_settled("speaker:5:88"))     # no inquit
        self.assertFalse(five.is_settled("addressee:5:112"))  # O lasso calls upon nobody
        self.assertIn(M(48, 3, "subj"), one.slots)

    def test_names_keep_groups_apart(self) -> None:
        frame = Frame(self.frames[1].adapter)
        self.assertFalse(frame.join(dc.Mention(79, 5), dc.Mention(74, 1), "test"))  # Virgilio, Enea
        self.assertEqual({"Virgilio", "Enea"}, {frame.conflicts[0].a, frame.conflicts[0].b})
        self.assertTrue(frame.name(dc.Mention(73, 1), "Virgilio"))
        self.assertEqual(frame.root(dc.Mention(73, 1)), frame.root(dc.Mention(79, 5)))


class QuestionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.scorers = {n: Scorer(AnswerKey("inferno", n)) for n in (1, 5)}

    def run_with_key(self, number: int, lines=None):
        questions, asked = Questions(adapter(number), lines=lines), {}
        for q in questions.ask():
            asked[q.id] = q
            questions.answer(q, key_reply(q, self.scorers[number]))
        return questions, asked

    def test_key_answers_settle_every_position(self) -> None:
        for number, limit in ((1, 65), (5, 105)):
            questions, asked = self.run_with_key(number)
            self.assertLess(len(asked), limit)
            scorer = self.scorers[number]
            for m in questions.frame.slots:
                row = scorer.key.mentions[str(m)]
                state = scorer.figure(questions.frame, m, row, questions.clauses, questions.anyone)
                self.assertIn(state, ("right", "open"), (number, str(m)))
            self.assertEqual([], questions.frame.conflicts)

    def test_questions_never_ask_what_is_settled(self) -> None:
        questions, asked = self.run_with_key(1)
        frame = questions.frame
        for m, item in frame.slots.items():
            if item.quote_party or item.pre_ref:
                self.assertNotIn(f"ref:{m}", asked)

    def test_options(self) -> None:
        _, asked = self.run_with_key(5, (76, 95))
        speaker = asked["speaker:5:88"]
        self.assertIn("one of «cotali» (85)", [o.text for o in speaker.options])
        we = asked["ref:77.4"]
        self.assertEqual("both:5:76", we.options[0].node)
        self.assertEqual(NONE, we.options[-1].node)
        for q in asked.values():
            self.assertEqual(len(q.options), len({o.node for o in q.options}), q.id)

    def test_speaker_is_one_and_the_group_is_offered(self) -> None:
        """Francesca says *io*, so one of the pair speaks; *noi* is the pair, ten lines back."""
        questions = Questions(adapter(5), lines=(88, 104))
        for q in questions.ask():
            texts = {o.node: o.text for o in q.options}
            if q.id == "speaker:5:88":
                self.assertNotIn("80.5", texts)
                questions.answer(q, Reply("one:80.5", 108))
            elif q.id == "ref:90.1":
                self.assertEqual("«anime affannate» (80), of whom the speaker is one", texts["80.5"])
                self.assertIn("the quote of lines 88–107 is spoken by one of «anime affannate» (80)", q.prompt())
                questions.answer(q, Reply("80.5", 90))
            elif q.id == "ref:101.2":
                self.assertIn("the speaker of lines 88–107, one of «anime affannate» (80) [differs in person]",
                              texts.values())
                break

    def test_answer_not_in_the_list_is_put_off(self) -> None:
        """Later questions may point to the open figure, and it is asked about again after them."""
        questions, order = Questions(adapter(5), lines=(97, 107)), []
        for q in questions.ask():
            order.append(q.id)
            if q.kind == "Identity":
                break
            if q.id == "ref:101.2":
                self.assertEqual("the answer is not in this list", q.options[-1].text)
            offered = {o.node for o in q.options}
            questions.answer(q, Reply("101.2" if q.id == "ref:104.4" and "101.2" in offered else NONE, q.at[0]))
        self.assertLess(order.index("ref:104.4"), order.index("ref:101.2:wide"))
        self.assertNotIn("ref:104.4:wide", order)
        self.assertEqual(questions.frame.root(dc.Mention(101, 2)), questions.frame.root(dc.Mention(104, 4)))

    def test_refused_options_come_back_with_new_ones(self) -> None:
        """5:106 *noi*: the pair was refused at first, and is offered again."""
        questions, asked = Questions(adapter(5), lines=(88, 114)), {}
        for q in questions.ask():
            asked[q.id] = q
            reply = Reply(NONE, q.at[0]) if q.id == "ref:106.3" else key_reply(q, self.scorers[5])
            questions.answer(q, reply)
        nodes = [o.node for o in asked["ref:106.3:wide"].options]
        self.assertIn("80.5", nodes)
        self.assertIn("both:5:88", nodes)
        self.assertGreater(len(nodes), len(asked["ref:106.3"].options))
        self.assertEqual(questions.frame.root(dc.Mention(80, 5)), questions.frame.root(dc.Mention(106, 3)))

    def test_one_pair_has_one_name(self) -> None:
        known = ["Paolo e Francesca", "Francesca da Rimini", "Guido", "anime"]
        for name in ("Francesca e Paolo", "Francesca da Rimini e Paolo Malatesta", "Paolo e Francesca"):
            self.assertEqual("Paolo e Francesca", same_name(name, known))
        self.assertEqual("Francesca", same_name("Francesca", known))
        self.assertEqual("Francesca da Rimini", same_name("Francesca", known, ["Francesca da Rimini"]))
        for name in ("Paolo", "Paolo e Virgilio", "Paolo, Francesca e Dido", "Guido da Montefeltro",
                     "anime dei lussuriosi"):
            self.assertEqual(name, same_name(name, known, ["Francesca da Rimini"]))
        two = ["Guido Cavalcanti", "Guido Guinizzelli"]
        self.assertEqual("Guido", same_name("Guido", two, two))

    def test_a_description_does_not_join_groups(self) -> None:
        questions = Questions(adapter(1), lines=(121, 135))
        for q in questions.ask():
            reply = Reply("i beati", 129) if q.id == "who:129.3" else key_reply(q, self.scorers[1])
            questions.answer(q, reply)
        frame, M = questions.frame, dc.Mention
        self.assertEqual("i beati", frame.names[frame.root(M(129, 3))])
        self.assertNotEqual(frame.root(M(120, 7)), frame.root(M(129, 3)))       # le beate genti
        for name in ("Virgilio", "la lupa", "Francesca da Rimini e Paolo Malatesta"):
            self.assertTrue(questions.is_proper(name), name)
        for name in ("i beati", "Beati", "I peccatori carnali", "l'eletto", "Virgilio e le anime"):
            self.assertFalse(questions.is_proper(name), name)

    def test_a_simile_is_not_named(self) -> None:
        for number, found in ((1, {"22.3", "55.4"}), (5, {"126.3"})):
            questions, asked = self.run_with_key(number)
            self.assertEqual(found, {str(m) for m in questions.frame.similes})
            self.assertFalse({f"who:{m}" for m in found} & set(asked))

    def test_an_indirect_question_is_no_simile(self) -> None:
        paradiso = CantoAdapter("paradiso", 11, load_scenes("paradiso", 11)[1])
        self.assertNotIn(dc.Mention(118, 5), Frame(paradiso).similes)       # qual fu colui: Domenico

    def test_we_of_a_later_quote(self) -> None:
        """5:127: Francesca's name is not yet joined to the speaker of 88-107."""
        _, asked = self.run_with_key(5, (88, 138))
        self.assertIn("«anime affannate» (80), of whom the speaker of lines 88–107 is one",
                      [o.text for o in asked["ref:127.1"].options])
        self.assertNotIn("ref:127.1:wide", asked)

    def test_anyone(self) -> None:
        questions, asked = self.run_with_key(1, (93, 99))
        self.assertIn(dc.Mention(95, 3), questions.anyone)
        self.assertIn("95.3", {o.node for o in asked["ref:96.3"].options})
        self.assertFalse([i for i in asked if i.startswith("who:9") and i != "who:94.3"])

    def test_travellers_are_offered_inside_a_quote(self) -> None:
        """13:88 *dirne*: the guide says *we* to a spirit, and means Dante and himself."""
        questions, seen = Questions(adapter(13), lines=(82, 93)), {}
        for q in questions.ask():
            seen[q.id] = [o.node for o in q.options]
            questions.answer(q, Reply("unknown" if q.kind == "Identity" else NONE, q.at[0]))
        self.assertIn("travellers", seen["ref:88.2:0"])
        self.assertIn("travellers", seen["ref:93.5"])

    def test_one_of_two(self) -> None:
        """13:118 *Quel dinanzi* is one of the two; a second *one* of them would be the same figure."""
        questions = Questions(adapter(13), lines=(115, 118))
        q = next(q for q in questions.ask() if q.id == "ref:118.1")
        texts = {o.node: o.text for o in q.options}
        self.assertEqual("one of «due da la sinistra costa» (115)", texts["one:115.3"])
        self.assertNotIn("115.3", texts)
        questions.answer(q, Reply("one:115.3", 118))
        self.assertNotIn("one:115.3", {o.node for o in questions._singled(
            tuple(o for o in q.options if o.node != "one:115.3"))})

    def test_who_are_you(self) -> None:
        """13:137 *Chi fosti* and 13:139 *O anime che giunte* are the ones spoken to."""
        questions, M = Questions(adapter(13), lines=(130, 142)), dc.Mention
        for q in questions.ask():
            choice = {"addressee:13:137": "131.4", "ref:139.4": "travellers"}.get(q.id, NONE)
            questions.answer(q, Reply("unknown" if q.kind == "Identity" else choice, q.at[0]))
        frame = questions.frame
        self.assertEqual(frame.root(M(131, 4)), frame.root(M(137, 2)))
        self.assertEqual(frame.root("travellers"), frame.root(M(139, 6)))

    def test_persons_no_pronoun_takes_up_are_named(self) -> None:
        questions = Questions(adapter(13), lines=(73, 78))
        asked = []
        for q in questions.ask():
            asked.append(q.id)
            questions.answer(q, Reply("unknown" if q.kind == "Identity" else NONE, q.at[0]))
        self.assertIn("who:75.3", asked)                    # al mio segnor
        self.assertTrue(questions._is_someone(dc.Mention(127, 2)))      # quel che s'appiattò
        self.assertFalse(questions._is_someone(dc.Mention(45, 6)))      # come l'uom che teme

    def test_foreign_words(self) -> None:
        """Arnaut's own words are read (*Purg.* 26:140); the *me* of a psalm is nobody here."""
        purgatorio = lambda n: CantoAdapter("purgatorio", n, load_scenes("purgatorio", n)[1])
        questions = Questions(purgatorio(26), lines=(139, 148))
        frame = questions.frame
        self.assertEqual(frame.root("speaker:26:140"), frame.root(dc.Mention(142, 1)))       # Ieu
        q = next(q for q in questions.ask() if q.id == "addressee:26:140")
        self.assertIn('Line 142 is not in Italian: «Ieu sui Arnaut, que plor e vau cantan» means '
                      '"I am Arnaut, who weep and go singing".', q.prompt())
        self.assertFalse([m for m in Frame(purgatorio(33)).slots if m.line in (10, 11, 12)])  # Modicum

    def test_figure_needs_a_group_that_is_not_mixed(self) -> None:
        questions, scorer = Questions(adapter(5)), self.scorers[5]
        frame, M = questions.frame, dc.Mention
        state = lambda: scorer.figure(frame, M(80, 5), scorer.key.mentions["80.5"], set())
        self.assertEqual("right", state())
        frame.join(M(85, 5), M(80, 5), "test")
        self.assertEqual("wrong", state())

    def test_quote_is_shown_whole(self) -> None:
        _, asked = self.run_with_key(5, (88, 95))
        self.assertIn("97 ", asked["speaker:5:88"].passage)
        self.assertGreaterEqual(asked["speaker:5:88"].lines[1], 107)

    def test_answer_key_never_reaches_a_prompt(self) -> None:
        for module in ("frame", "questions"):
            text = (Path(__file__).parents[1] / "dante_analyze" / f"{module}.py").read_text(encoding="utf-8")
            self.assertNotIn("answer_key", text)
            self.assertIsNone(re.search(r"import.*scoring", text))

    def test_quote_ids_with_a_letter(self) -> None:
        """Two quotes may start in one line (`34:20A`)."""
        questions = Questions(adapter(34), lines=(20, 21))
        for q in questions.ask():
            self.assertEqual(len(q.options), len({o.node for o in q.options}))
            questions.answer(q, Reply("unknown" if q.kind == "Identity" else NONE, q.at[0]))
        self.assertIn("speaker:34:20A", questions._replies | {n: 0 for n in questions.frame._parent})

    def test_heading_shows_the_question_alone(self) -> None:
        for q in Questions(adapter(1), lines=(88, 90)).ask():
            self.assertNotIn("Nel mezzo", q.heading())
            self.assertLess(len(q.heading().splitlines()), 12)
            if q.kind == "Identity":
                self.assertIn("\n- «", q.heading())
            else:
                self.assertEqual(q.heading().count("\n"), 0)
                self.assertTrue(q.describe(q.options[0].node).startswith("A. "))

    def test_reply(self) -> None:
        _, asked = self.run_with_key(1, (88, 90))
        q = asked["ref:89.3"]
        right = letter([o.text for o in q.options].index("«la bestia» (88)"))
        for text in (f"Answer: {right}\nLine: 88", f"**Answer:** {right}.\n**Line:** 88",
                     f"Answer: {right}. «la bestia»\nLine: 88"):
            reply, error = parse_reply(text, q)
            self.assertEqual(("88.3", 88, ""), (reply.choice, reply.line, error))
        for text in ("la bestia", f"Answer: {right}", f"Answer: {right}\nLine: 3", "Answer: ZZ\nLine: 88",
                     "Answer: none\nLine: 88"):
            self.assertIsNone(parse_reply(text, q)[0], text)
        self.assertEqual(["A", "Z", "AA", "AZ", "BA"], [letter(i) for i in (0, 25, 26, 51, 52)])


class RunTest(unittest.TestCase):
    """Through `CorpusRunner`: storage, resuming, correction, session and score."""

    LINES = (82, 99)

    def scripted(self, root: Path, *, session: bool = False, spoil: bool = False):
        scorer, state = Scorer(AnswerKey("inferno", 1)), {"spoil": spoil}
        live = Questions(adapter(1), lines=self.LINES)
        stream = live.ask()
        current = {"q": None}

        def reply(messages: list[dict]) -> str:
            if state["spoil"]:
                state["spoil"] = False
                return "I think it is Virgil."
            q = current["q"] = next(stream)
            r = key_reply(q, scorer)
            live.answer(q, r)
            letters = {o.node: letter(i) for i, o in enumerate(q.options)}
            return f"Answer: {letters.get(r.choice, r.choice)}\nLine: {r.line}"

        stub = StubGenerate(reply)
        talk = Session(stub) if session else None
        with open("/dev/null", "w") as sink:
            report = CorpusRunner().run(
                [("inferno", 1)], adapter=QuestionAdapter(root, lines=self.LINES, session=talk),
                config=RunConfig(), generate=talk or stub, stream=sink)
        return stub, report

    def test_run_resume_and_score(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stub, report = self.scripted(root, spoil=True)
            self.assertTrue(report.gate_passed)
            self.assertIn("could not be parsed", stub.calls[1][-1]["content"])
            path = answers_path(root, "inferno", 1)
            stored = load_answers(path)
            self.assertEqual(len(stored), len(stub.calls) - 1)
            self.assertTrue(all(len(c) == 2 for c in stub.calls))

            again, _ = self.scripted(root)
            self.assertEqual([], again.calls)

            found = score(path, "inferno", 1)
            self.assertEqual([], found.wrong)
            self.assertEqual(0, found.figures["wrong"])

            rows = path.read_text(encoding="utf-8").splitlines()     # drop the last answer
            path.write_text("\n".join(rows[:-1]) + "\n", encoding="utf-8")
            self.assertEqual(len(stored) - 1, len(load_answers(path)))
            changed = json.loads(rows[1])
            self.assertEqual({"id", "kind", "at", "options", "answer", "line", "digest"}, set(changed))

    def test_session_carries_accepted_answers(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            stub, _ = self.scripted(Path(folder), session=True, spoil=True)
            sizes = [len(c) for c in stub.calls]
            self.assertEqual([2, 2] + [2 + 2 * i for i in range(1, len(sizes) - 1)], sizes)
            self.assertNotIn("I think it is Virgil.", str(stub.calls[-1]))
            self.assertTrue(any("are shown above" in c[-1]["content"] for c in stub.calls))


if __name__ == "__main__":
    unittest.main()

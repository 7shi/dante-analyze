"""Events, their contexts, pairs and presence, on places read in the verse. No model."""
from __future__ import annotations

import unittest
from functools import cache

from dante_analyze.events import Event, Events, events
from dante_analyze.graph import graph
from dante_analyze.presence import presence
from dante_analyze.tables import LABELS, verb_labels


@cache
def canto(canticle: str, number: int) -> Events:
    return events(canticle, number)


def find(canticle: str, number: int, line: int, word: str) -> Event:
    return next(e for e in canto(canticle, number) if e.at[0] == line and e.word == word)


# canticle, canto, line, word, contexts from the outermost in
CONTEXTS = [
    ("inferno", 13, 104, "rivesta", "speech wish negated"),
    ("inferno", 13, 23, "vedea", "negated"),
    ("inferno", 13, 23, "facesse", "negated"),                      # a relative clause under what is denied
    ("inferno", 13, 25, "Cred'", ""),
    ("inferno", 13, 26, "uscisser", "content content content"),     # Cred' io ch'ei credette ch'io credesse
    ("inferno", 13, 40, "arso", "compared"),                        # the picture is not told, what it shows is
    ("inferno", 13, 42, "cigola", "compared"),
    ("inferno", 13, 43, "usciva", ""),
    ("inferno", 13, 46, "creder", "speech condition"),
    ("inferno", 13, 49, "distesa", "speech hypothetical negated"),
    ("inferno", 13, 88, "lega", "speech condition content content"),        # come: how
    ("inferno", 13, 126, "uscisser", "compared"),
    ("inferno", 1, 27, "lasciò", "negated"),
    ("inferno", 1, 55, "acquista", "compared"),                     # E qual è quei che
    ("inferno", 1, 70, "fosse", "speech"),                          # ancor che
    ("inferno", 5, 22, "impedir", "speech command negated"),        # an infinitive that forbids
    ("inferno", 5, 29, "fa", "compared"),
    ("inferno", 5, 57, "tòrre", "speech aim"),
    ("inferno", 5, 79, "piega", ""),                                # sì tosto come: when
    ("inferno", 5, 84, "vegnon", "compared"),
    ("inferno", 5, 105, "vedi", "speech"),                          # come vedi: as is the case
    ("inferno", 26, 29, "vede", "compared"),                        # Quante 'l villan ... di tante fiamme
    ("inferno", 26, 82, "scrissi", "speech"),                       # quando, beside a condition
    ("inferno", 26, 93, "nomasse", "speech"),                       # prima che
    ("inferno", 26, 97, "vincer", "speech negated"),                # né ... né ... potero
    ("inferno", 26, 116, "negar", "speech speech command negated"),
    ("purgatorio", 3, 79, "escon", "compared"),
    ("purgatorio", 3, 85, "vid'", ""),
]


class EventsTest(unittest.TestCase):
    def test_contexts(self) -> None:
        for canticle, number, line, word, expected in CONTEXTS:
            with self.subTest(f"{canticle} {number}:{line} {word}"):
                got = " ".join(c.kind for c in find(canticle, number, line, word).contexts)
                self.assertEqual(expected, got)

    def test_every_predicate_once(self) -> None:
        ev = canto("inferno", 13)
        self.assertEqual(sorted((s.line, s.token) for s in ev.canto.skel()), [e.at for e in ev])

    def test_who_believes(self) -> None:
        inner = find("inferno", 13, 26, "uscisser")
        self.assertEqual(["Dante", "Virgilio", "Dante"], [str(c.who) for c in inner.contexts])
        speech = find("inferno", 13, 104, "rivesta").contexts[0]
        self.assertEqual("Pier della Vigna", str(speech.who))
        needs = find("inferno", 13, 88, "dirne").contexts[-1]       # *ti piaccia dirne*: who is asked, not "it"
        self.assertEqual("Pier della Vigna", str(needs.who))

    def test_told_and_claimed(self) -> None:
        self.assertTrue(find("inferno", 13, 11, "cacciar").told)
        kissed = find("inferno", 5, 136, "basciò")
        self.assertFalse(kissed.told)
        self.assertTrue(kissed.claimed)
        self.assertFalse(find("inferno", 13, 49, "distesa").claimed)

    def test_conditions(self) -> None:
        self.assertEqual(((46, 5),), find("inferno", 13, 49, "distesa").conditions)

    def test_pairs(self) -> None:
        def pairs(e: Event) -> set[tuple]:
            return {(p.doer.name, p.label, p.role, p.other.name) for p in e.pairs()}
        self.assertIn(("Arpie", "chases", "obj", "Troiani"), pairs(find("inferno", 13, 11, "cacciar")))
        passive = find("inferno", 13, 3, "segnato")                 # che da neun sentiero era segnato
        self.assertEqual({("obj", "«un bosco» (2)")}, {(p.role, p.other.label) for p in passive.pairs()})
        # An adverb of place says whom it is measured from: *Vien dietro a me*, *Or mi vien dietro*
        self.assertIn(("Dante", "follows", "obl:dietro", "Virgilio"), pairs(find("purgatorio", 5, 13, "Vien")))
        self.assertIn(("Dante", "follows", "obl:dietro", "Virgilio"), pairs(find("inferno", 14, 73, "vien")))
        self.assertEqual({("Virgilio", "tells", "obl:a", "Dante")}, pairs(find("inferno", 31, 76, "disse")))    # «Elli stessi s'accusa»
        self.assertIn("compares", {label for _, label, _, _ in pairs(find("purgatorio", 1, 118, "andavam"))})

    def test_sayings(self) -> None:
        def saying(canticle: str, number: int, quote_id: str) -> tuple[list, str]:
            s = next(s for s in canto(canticle, number).sayings if s.quote_id == quote_id)
            return [(p.doer.name, p.label, p.other.name) for p in s.pairs()], " ".join(c.kind for c in s.contexts)
        self.assertEqual(([("Dante", "speaks-to", "Francesca da Rimini")], ""), saying("inferno", 5, "5:116"))
        self.assertEqual(([("Dante", "speaks-to", "Virgilio")], "compared"), saying("purgatorio", 15, "15:82"))
        self.assertIn("negated", saying("paradiso", 29, "29:110")[1])       # Non disse Cristo
        self.assertIn("condition", saying("inferno", 32, "32:118")[1])      # Se fossi domandato
        for s in canto("inferno", 32).sayings:
            self.assertNotIn(s.quote_id, [c.quote_id for c in s.contexts])
        ev = canto("inferno", 26)
        self.assertEqual(len(ev.sayings), len({s.quote_id for s in ev.sayings}))

    def test_subject_of_an_infinitive(self) -> None:
        tornar = find("inferno", 13, 54, "tornar")                   # dove tornar li lece
        self.assertEqual("Dante", next(str(a.who) for a in tornar.args if a.role == "subj"))

    def test_labels(self) -> None:
        self.assertLessEqual(set(verb_labels().values()), LABELS)

    def test_presence(self) -> None:
        five = {p.figure.name: p for p in presence(canto("inferno", 5)) if p.figure.name}
        self.assertIn(67, five["Paride"].shown)                     # Vedi Parìs
        self.assertEqual((), five["Lancillotto"].shown)             # only told of
        self.assertEqual((), five["Dio"].shown)
        self.assertIn(136, five["Francesca da Rimini"].shown)
        self.assertIn(108, five["Virgilio"].shown)                  # with *ci*, the travellers

    def test_those_a_speaker_shows(self) -> None:
        def shown(canticle: str, number: int, name: str) -> tuple[int, ...]:
            return next(p.shown for p in presence(canto(canticle, number)) if p.figure.name == name)
        self.assertIn(111, shown("inferno", 12, "Obizzo II d'Este"))        # quell' altro ... è Opizzo da Esti
        self.assertIn(139, shown("paradiso", 12, "Rabano"))              # Rabano è qui
        self.assertIn(105, shown("inferno", 21, "Scarmiglione"))            # Posa, posa, Scarmiglione!
        self.assertEqual((), shown("purgatorio", 11, "Dio"))                # O Padre nostro
        self.assertEqual((), shown("purgatorio", 20, "Fabrizio"))           # O buon Fabrizio
        self.assertNotIn(79, shown("paradiso", 6, "Augusto"))               # Con costui: spoken of just before
        self.assertNotIn(17, shown("inferno", 12, "Teseo"))                 # Forse tu credi che qui sia ...

    def test_graph(self) -> None:
        def edges(number: int, things: bool = False) -> list[tuple]:
            return [(e.at[0], e.doer.label, e.lemma, e.label, e.other.label, str(e.speaker or ""), len(e.contexts))
                    for e in graph(canto("inferno", number), things)]
        five, francesca, paolo = edges(5), "Francesca da Rimini", "Paolo Malatesta"
        self.assertIn((136, paolo, "baciare", "touches", francesca, francesca, 1), five)
        self.assertIn((107, "Gianciotto Malatesta", "spegnere", "defeats", paolo, francesca, 1), five)
        self.assertIn((135, paolo, "dividere", None, francesca, francesca, 2), five)        # denied
        self.assertIn((116, "Dante", "", "speaks-to", francesca, "", 0), five)
        self.assertIn((108, francesca, "porgere", "gives", "Virgilio", "", 0), five)        # *ci*: both travellers
        self.assertFalse([e for e in five if e[1] == e[4]])
        self.assertIn((91, "Circe", "sottrarre", None, "Ulisse", "Ulisse", 1), edges(26))
        self.assertFalse([e for e in edges(26) if e[4] == "Siviglia"])                      # a place
        self.assertIn((110, "Ulisse", "lasciare", None, "Siviglia", "Ulisse", 1), edges(26, True))

    def test_ties(self) -> None:
        def ties(canticle: str, number: int) -> list[tuple]:
            return [(e.at[0], e.doer.label, e.lemma, e.other.label, len(e.contexts))
                    for e in graph(canto(canticle, number)) if e.role == "of"]
        one = ties("inferno", 1)
        self.assertIn((74, "Enea", "figliuolo", "Anchise", 1), one)
        self.assertIn((85, "Virgilio", "maestro", "Dante", 1), one)                         # Tu se' lo mio maestro
        self.assertIn((98, "Dante", "fedele", "Santa Lucia", 3), ties("inferno", 2))        # Mary's words, told by two
        self.assertIn((56, "Abele", "figlio", "Adamo", 1), ties("inferno", 4))              # d'Abèl suo figlio
        self.assertFalse([t for t in ties("inferno", 4) if t[2] == "ombra"])                # l'ombra d'Abèl
        self.assertIn((121, "San Domenico", "patriarca", "Tommaso d'Aquino", 1), ties("paradiso", 11))  # il nostro patrïarca

    def test_imperatives(self) -> None:
        told = [(e.at[0], e.doer.label, e.lemma, e.other.label, len(e.contexts), e.role)
                for e in graph(canto("inferno", 26)) if e.role in ("imperative", "prohibition")]
        self.assertIn((83, "Virgilio", "muovere", "Ulisse", 0, "prohibition"), told)        # non vi movete
        self.assertEqual({"Ulisse"}, {t[1] for t in told if t[0] in (116, 118)})            # to his companions

    def test_the_poet_calls(self) -> None:
        def poet(canticle: str, number: int) -> set[tuple]:
            return {(e.at[0], e.role, e.other.label) for e in graph(canto(canticle, number)) if e.doer.label == "Dante" and not e.contexts}
        self.assertLessEqual({(7, "vocative", "Muse"), (7, "imperative", "Muse")}, poet("inferno", 2))     # O muse ... m'aiutate
        self.assertIn((71, "prohibition", "Umanità (figli d'Eva)"), poet("purgatorio", 12))                 # non chinate il volto


if __name__ == "__main__":
    unittest.main()

"""The journey of the cantos that have been read, and its exceptions."""
from dante_analyze import journey
from dante_analyze.journey import Journey, Override


def starts(canticle, number, rows=None):
    return [s.first for s in Journey(canticle, number, rows).scenes]


def test_scenes_of_the_cantos_read():
    assert starts("inferno", 8) == [1, 13, 25, 31, 64, 76, 79, 82, 109, 115]
    assert starts("purgatorio", 9) == [1, 13, 34, 64, 73, 94]
    assert starts("paradiso", 22) == [1, 25, 100, 106]


def test_scenes_of_the_first_cantos():
    """Read in the verse, with 16 exceptions in seven cantos."""
    assert [starts("inferno", n) for n in range(1, 8)] == [
        [1, 13, 28, 31, 37, 49, 61], [1, 141], [1, 19, 79, 82, 121], [1, 23, 82, 103, 106, 109, 148, 151],
        [1, 4, 25, 73], [1, 13, 37, 94, 112], [1, 16, 103, 130]]


def test_scenes_cover_the_canto_by_whole_sentences():
    j = Journey("inferno", 8)
    assert [s.first for s in j.scenes[1:]] + [j.end + 1] == [s.last + 1 for s in j.scenes]
    assert all(j.start(s.first) == s.first for s in j.scenes)


def test_going_and_being_left():
    stays = {s.name: s for s in Journey("inferno", 8).stays}
    assert (stays["Filippo Argenti"].leave, stays["Filippo Argenti"].left_behind) == (64, True)     # Quivi il lasciammo
    assert (stays["Demoni"].leave, stays["Demoni"].left_behind) == (114, False)
    assert not stays["Flegias"].told


def test_a_canto_without_exceptions():
    j = Journey("inferno", 13)
    assert j.place(10) == "«un bosco» (2)"                          # ci mettemmo per un bosco
    assert j.place(50) == "«un bosco» (2)"                          # io lasciai la cima cadere is no place


def test_every_exception_fits():
    assert journey.check() == []


def test_a_useless_or_stale_exception_is_reported(monkeypatch):
    rows = (Override(8, 100, 100, "place", "-", "Another verse", ""),)
    monkeypatch.setattr(journey, "exceptions", lambda canticle: rows if canticle == "inferno" else ())
    assert [" ".join(p.split(": ")[1].split()[:2]) for p in journey.check()] == ["the verse", "changes nothing"]

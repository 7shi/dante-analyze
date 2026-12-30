"""The journey of the cantos that have been read, and its exceptions."""
from concurrent.futures import ProcessPoolExecutor

from dante_analyze import journey
from dante_analyze.journey import Journey, Override


def starts(canticle, number, rows=None):
    return [s.first for s in Journey(canticle, number, rows).scenes]


INFERNO = {
    1: [1, 13, 28, 31, 37, 49, 61],
    2: [1, 141],
    3: [1, 19, 79, 82, 121],
    4: [1, 23, 82, 103, 106, 109, 148, 151],
    5: [1, 4, 25, 73],
    6: [1, 13, 37, 94, 112],
    7: [1, 16, 103, 130],
    8: [1, 13, 25, 31, 64, 76, 79, 82, 109, 115],
    9: [1, 34, 76, 106],
    10: [1, 22, 40, 52, 73, 124, 133],
    11: [1],
    12: [1, 28, 52, 100, 124],
    13: [1, 31, 115, 130],
    14: [1, 4, 43, 76],
    15: [1, 13, 22],
    16: [1, 91, 94, 127],
    17: [1, 31, 43, 64, 79, 91, 100, 127],
    18: [1, 19, 25, 40, 67, 73, 100, 112, 115],
    19: [1, 7, 40, 43, 124],
    20: [1],
    21: [1, 25, 46, 64, 76, 91, 136],
    22: [1, 31, 133, 151],
    23: [1, 34, 52, 76, 109],
    24: [1, 16, 37, 61, 67, 79, 97],
    25: [1, 16, 34, 79],
    26: [1, 13, 25, 76],
    27: [1, 133],
    28: [1, 22, 64, 91, 103, 112],
    29: [1, 40, 52, 73],
    30: [1, 22, 49, 91],
    31: [1, 7, 46, 82, 112, 142],
    32: [1, 16, 40, 52, 73, 103, 124],
    33: [1, 91, 109],
    34: [1, 10, 16, 70, 76, 85, 97, 133, 139],
}


PURGATORIO = {
    1: [1, 28, 112, 118, 121, 130],
    2: [1, 13, 43, 52, 76, 118],
    3: [1, 46, 55, 103],
    4: [1, 19, 31, 34, 52, 97, 103],
    5: [1, 22, 64, 85, 130],
    6: [1, 25, 58],
    7: [1, 70],
    8: [1, 22, 46, 94, 109],
    9: [1, 13, 34, 64, 73, 94],
    10: [1, 7, 13, 97],
    11: [1, 46, 73],
    12: [1, 10, 79, 115],
    13: [1, 28, 43, 94],
    14: [1, 130],
    15: [1, 28, 37, 82, 85, 115, 139],
    16: [1, 25],
    17: [1, 10, 13, 46, 64, 76],
    18: [1, 88, 139],
    19: [1, 34, 40, 52, 70, 79],
    20: [1, 16, 124],
    21: [1, 7],
    22: [1, 115, 130],
    23: [1, 10, 37],
    24: [1, 19, 70, 100, 112, 133],
    25: [1, 109, 121],
    26: [1, 16, 25, 52, 136],
    27: [1, 46, 55, 64, 94, 109, 124],
    28: [1, 22, 34],
    29: [1, 43],
    30: [1, 22, 49],
    31: [1, 91, 94, 97, 103, 112, 127],
    32: [1, 25, 37, 70, 109],
    33: [1, 13, 103],
}


PARADISO = {
    1: [1, 43, 76],
    2: [1, 22],
    3: [1, 10, 34],
    4: [1],
    5: [1, 88, 100, 115],
    6: [1],
    7: [1, 10],
    8: [1, 13, 16, 31],
    9: [1, 13, 67],
    10: [1, 28, 64, 82],
    11: [1],
    12: [1, 22],
    13: [1, 31],
    14: [1, 34, 67, 82, 91],
    15: [1, 13],
    16: [1],
    17: [1],
    18: [1, 52, 64, 73, 100],
    19: [1],
    20: [1],
    21: [1, 31, 43],
    22: [1, 25, 100, 106],
    23: [1, 16, 88, 121],
    24: [1, 19],
    25: [1, 13, 100],
    26: [1, 70],
    27: [1, 76, 97],
    28: [1, 13],
    29: [1],
    30: [1, 16, 34, 64, 124],
    31: [1, 58, 94, 118],
    32: [1, 88],
    33: [1, 55, 127],
}


def test_scenes_of_paradiso():
    with ProcessPoolExecutor(4) as pool:
        assert dict(zip(PARADISO, pool.map(starts, ["paradiso"] * 33, PARADISO))) == PARADISO


def test_scenes_of_purgatorio():
    with ProcessPoolExecutor(4) as pool:
        assert dict(zip(PURGATORIO, pool.map(starts, ["purgatorio"] * 33, PURGATORIO))) == PURGATORIO


def test_scenes_of_inferno():
    with ProcessPoolExecutor(4) as pool:
        assert dict(zip(INFERNO, pool.map(starts, ["inferno"] * 34, INFERNO))) == INFERNO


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
    assert journey.check(workers=4) == []


def test_a_useless_or_stale_exception_is_reported(monkeypatch):
    rows = (Override(8, 100, 100, "place", "-", "Another verse", ""),)
    monkeypatch.setattr(journey, "exceptions", lambda canticle: rows if canticle == "inferno" else ())
    assert [" ".join(p.split(": ")[1].split()[:2]) for p in journey.check()] == ["the verse", "changes nothing"]


def test_who_goes_on_into_the_next_canto_does_not_appear_again():
    assert "Stazio" in Journey("purgatorio", 23).scenes[0].cast
    assert not any("Stazio appears" in r for s in Journey("purgatorio", 23).scenes for r in s.reasons)


def test_who_vanishes_is_gone_though_named_later():
    catone = next(s for s in Journey("purgatorio", 1).stays if s.name == "Catone")
    assert (catone.leave, catone.told) == (109, True)           # Così sparì


def test_eyes_and_thoughts_do_not_move_the_travellers():
    assert {m.place for m in Journey("paradiso", 25, ()).own_moves} <= {""}      # leväi li occhi a' monti; ne la fede ... intra' io

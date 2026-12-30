"""The view by scene, joined from the journey and dante-corpus."""
from test_journey import PARADISO, PURGATORIO

from dante_analyze.journey import Journey
from dante_analyze.view import region_at, regions, text, views


def test_a_scene_says_where_who_and_what():
    view = next(v for v in views("inferno", 8) if v["lines"] == [31, 63])
    assert view["place"] == "Stige"
    assert view["cast"] == ["Flegias", "Filippo Argenti"] and "Bella degli Abati" in view["mentioned"]
    embrace = next(h for h in view["happens"] if h["line"] == 43)
    assert embrace["args"][0] == {"role": "subj", "who": "Virgilio"}
    speech = next(h for h in view["happens"] if h.get("quote") == "8:44")
    assert (speech["speaker"], speech["addressee"], speech["last"]) == ("Virgilio", "Dante", 51)
    assert "contexts" not in speech["claims"][0]                    # that he says it is clear from the quote
    assert "43 Virgilio: cingere" in text(view)


def test_the_predicate_is_kept_and_disse_is_not_repeated():
    rows = [h for v in views("inferno", 8, everything=True) for h in v["happens"]]
    laden = next(h for h in rows if h["line"] == 27 and h.get("verb") == "parere")
    assert laden["args"][0]["who"] != "Virgilio" and {"role": "attr", "who": "carca"} in laden["args"]
    assert not any(h.get("verb") == "gridare" and h["line"] == 81 for h in rows)


def test_who_is_left_later_is_there_until_then():
    view = next(v for v in views("inferno", 32) if v["lines"][0] == 103)
    assert "Bocca" in view["cast"]


def test_similes_are_ranges_and_not_events():
    view = next(v for v in views("inferno", 8) if v["lines"] == [13, 24])
    assert view["similes"] == [[22, 23]]
    assert not any(h["line"] == 22 for h in view["happens"])


def test_every_region_begins_with_a_scene():
    by_canto = {}
    for (canto, line), region, _ in regions("inferno"):
        by_canto.setdefault(canto, []).append(line)
    assert [at for at, *_ in regions("inferno")] == sorted(at for at, *_ in regions("inferno"))
    for canto in (3, 12, 17, 34):                       # those with the most changes; a scene lies in one region
        firsts = {s.first for s in Journey("inferno", canto).scenes}
        assert set(by_canto[canto]) <= firsts
    for (canto, line), *_ in regions("purgatorio"):
        assert line in PURGATORIO[canto]
    for (canto, line), *_ in regions("paradiso"):
        assert line in PARADISO[canto]


def test_the_region_holds_until_the_next():
    assert region_at("inferno", 11, 50) == ("sesto cerchio", "eretici")
    assert region_at("inferno", 22, 1)[1] == "barattieri"
    assert region_at("purgatorio", 20, 50) == ("quinta cornice", "avari e prodighi")
    assert region_at("paradiso", 16, 50) == ("cielo di Marte", "combattenti per la fede")
    assert region_at("paradiso", 1, 1) == ("", "")


def test_souls_pointed_out_are_there():
    stage = [n for v in views("inferno", 12) for n in (*v["cast"], *v["others"])]
    assert {"Attila", "Pirro"} <= set(stage)


def test_the_guide_is_there_until_he_is_gone():
    assert [v["company"][1:] for v in views("purgatorio", 30)] == [["Virgilio"], ["Virgilio"], []]
    assert [v["company"][1:] for v in views("paradiso", 31)] == [["Beatrice"], ["Beatrice"], [], []]


def test_figures_of_dreams_and_carvings_are_apart():
    assert "Sirena" in views("purgatorio", 19)[0]["aside"]
    carved = next(v for v in views("purgatorio", 10) if v["lines"][0] == 13)
    assert "Traiano" in carved["aside"] and "Traiano" not in carved["cast"] + carved["others"] + carved["mentioned"]


def test_stazio_goes_with_them_though_the_verse_is_silent():
    assert all("Stazio" in v["cast"] for v in views("purgatorio", 26))
    assert "Stazio" not in views("purgatorio", 21)[0]["cast"]

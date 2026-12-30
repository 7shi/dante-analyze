"""The package and the corpus it builds on can be loaded. Tests of shared code go here."""
import dante_analyze
import dante_corpus as dc


def test_the_corpus_is_there():
    assert dante_analyze.__doc__
    assert dc.canto("inferno", 1).line(1).text == "Nel mezzo del cammin di nostra vita"

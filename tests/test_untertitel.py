from clips.untertitel import Wort, ass_text


def zeilen(ass):
    return [z for z in ass.splitlines() if z.startswith("Dialogue")]


def test_leer_ergibt_none():
    assert ass_text([]) is None


def test_gruppen_zu_drei():
    w = [
        Wort("ich", 0.0, 0.3),
        Wort("schwöre", 0.3, 0.7),
        Wort("wallah", 0.7, 1.2),
        Wort("das", 1.2, 1.5),
        Wort("stimmt", 1.5, 2.0),
    ]
    d = zeilen(ass_text(w))
    assert len(d) == 2
    assert d[0].startswith("Dialogue: 0,0:00:00.00,0:00:01.20,Clip,")
    assert d[0].endswith("{\\pos(540,1500)}ICH SCHWÖRE WALLAH")


def test_pause_trennt():
    w = [Wort("a", 0.0, 0.2), Wort("b", 0.3, 0.5), Wort("c", 1.5, 1.8)]
    assert len(zeilen(ass_text(w))) == 2


def test_sonderzeichen():
    d = zeilen(ass_text([Wort("{test}\\", 0.0, 0.5)]))
    assert d[0].endswith("}TEST")
    assert "{test" not in d[0]


def test_kopf():
    ass = ass_text([Wort("a", 0.0, 0.5)])
    assert "PlayResX: 1080" in ass
    assert "PlayResY: 1920" in ass
    assert "Montserrat ExtraBold" in ass

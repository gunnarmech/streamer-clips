import pytest

from clips.erkennung import Gruppe
from clips.gesicht import Box
from clips.layout import Layout, ausschnitte, einordnen


def g(x, y, w, h, anteil=1.0):
    return Gruppe(Box(x, y, w, h), anteil)


def test_facecam_ecke():
    l = einordnen([g(1600, 750, 140, 140)], 1920, 1080)
    assert l.art == "facecam"


def test_zwei_personen_links_oben():
    l = einordnen([g(1300, 300, 170, 170), g(350, 320, 160, 160)], 1920, 1080)
    assert l.art == "zwei" and l.gesichter[0].x == 350


def test_eine_person_mitte():
    assert einordnen([g(860, 300, 260, 260)], 1920, 1080).art == "eine"


def test_kleines_gesicht_mitte_breit():
    assert einordnen([g(900, 500, 90, 90)], 1920, 1080).art == "breit"


def test_drei_gruppen_breit():
    assert einordnen([g(100, 100, 150, 150), g(800, 100, 150, 150), g(1500, 100, 150, 150)], 1920, 1080).art == "breit"


def test_keine_gruppe_breit():
    assert einordnen([], 1920, 1080) == Layout("breit", ())


@pytest.mark.parametrize("b,h", [(1920, 1080), (1280, 720), (1080, 1920)])
def test_ausschnitte_im_bild_und_gerade(b, h):
    for gr in ([g(int(b*.83), int(h*.7), int(h*.13), int(h*.13))],
               [g(int(b*.2), int(h*.3), int(h*.15), int(h*.15)), g(int(b*.7), int(h*.3), int(h*.15), int(h*.15))],
               [g(int(b*.45), int(h*.3), int(h*.25), int(h*.25))]):
        l = einordnen(gr, b, h)
        for a in ausschnitte(l, b, h):
            assert a.x >= 0 and a.y >= 0 and a.x + a.w <= b and a.y + a.h <= h
            assert a.w % 2 == 0 and a.h % 2 == 0


def test_verhaeltnisse():
    o, u = ausschnitte(einordnen([g(1600, 750, 140, 140)], 1920, 1080), 1920, 1080)
    assert abs(o.w / o.h - 1080 / 960) < 0.02 and abs(u.w / u.h - 1080 / 960) < 0.02
    (e,) = ausschnitte(einordnen([g(860, 300, 260, 260)], 1920, 1080), 1920, 1080)
    assert abs(e.w / e.h - 1080 / 1920) < 0.02 and e.h == 1080


def test_riesiges_gesicht_begrenzt():
    l = Layout("zwei", (Box(100, 50, 600, 600), Box(1200, 50, 600, 600)))
    for a in ausschnitte(l, 1920, 1080):
        assert a.h <= 1080 and abs(a.w / a.h - 1080 / 960) < 0.02


def test_mitte_weicht_facecam_aus():
    l = Layout("facecam", (Box(1100, 500, 150, 150),))
    o, u = ausschnitte(l, 1920, 1080)
    assert u.x + u.w <= o.x or u.x == 0


def test_breit_keine_ausschnitte():
    assert ausschnitte(Layout("breit", ()), 1920, 1080) == []


def test_zwei_gruppen_ohne_zweite_person_nimmt_staerkere():
    l = einordnen([g(860, 300, 260, 260, 0.9), g(100, 100, 60, 60, 0.4)], 1920, 1080)
    assert l.art == "eine" and l.gesichter[0].x == 860


def test_zwei_starke_gruppen_ohne_layout_breit():
    assert einordnen([g(860, 300, 260, 260, 0.9), g(100, 100, 60, 60, 0.7)], 1920, 1080).art == "breit"


def test_zwei_gesichter_unten_bei_40_prozent():
    l = Layout("zwei", (Box(300, 300, 150, 150), Box(1300, 300, 150, 150)))
    o, u = ausschnitte(l, 1920, 1080)
    assert o.h == 600 and u.h == 600
    assert abs((375 - o.y) / o.h - 0.4) < 0.01


# Gemessen an echten Trymacs-Clips (1920x1080), siehe tools/beispiele.py.
def test_facecam_mit_groesserem_gesicht_bleibt_facecam():
    # Facecam-Ecke mit Gesichtshoehe 0.235 (Clip "Duschen"), vorher "eine"
    assert einordnen([g(1512, 595, 189, 254)], 1920, 1080).art == "facecam"


def test_spielfigur_gesicht_ist_kein_zweites_gesicht():
    # Facecam (Anteil 1.0) plus Spielfigur im Bild nur 42 Prozent der Zeit (Clip "Du musst dich calmen")
    gruppen = [g(1564, 638, 156, 194, 1.0), g(801, 454, 124, 161, 0.42)]
    assert einordnen(gruppen, 1920, 1080).art == "facecam"


def test_grosses_gesicht_ausserhalb_der_ecke_bleibt_eine():
    # Booster-Clip: Gesicht 0.267 gross, soll nicht als Facecam gelten
    assert einordnen([g(1500, 450, 290, 288)], 1920, 1080).art == "eine"

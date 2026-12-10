import pytest

from clips.erkennung import Gruppe
from clips.gesicht import Box
from clips.erkennung import gruppen
from clips.layout import RANKING_HALB, RANKING_VOLL, Layout, ausschnitte, einordnen, gesichtsbereiche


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


def test_facecam_unten_bleibt_in_der_mitte_auch_wenn_facecam_drin_liegt():
    # Facecam-Gesicht rechts unten nahe der Mitte, 1920x1080
    lay = Layout("facecam", (Box(1300, 700, 120, 120),), ((680, 840),))
    oben, unten = ausschnitte(lay, 1920, 1080)
    assert abs((unten.x + unten.w / 2) - 960) <= 2
    assert abs((unten.y + unten.h / 2) - 540) <= 2


def test_ranking_groessen_verhaeltnis():
    lay = Layout("facecam", (Box(1600, 800, 120, 120),), ((760, 940),))
    oben, unten = ausschnitte(lay, 1920, 1080, halb=RANKING_HALB, voll=RANKING_VOLL)
    assert abs(oben.w / oben.h - 1080 / 720) < 0.02
    assert abs(unten.w / unten.h - 1080 / 720) < 0.02
    eine = ausschnitte(Layout("eine", (Box(900, 300, 200, 200),), ((230, 520),)), 1920, 1080,
                       halb=RANKING_HALB, voll=RANKING_VOLL)[0]
    assert abs(eine.w / eine.h - 1080 / 1440) < 0.02


def test_einzelclip_standard_unveraendert():
    lay = Layout("zwei", (Box(300, 300, 200, 200), Box(1300, 300, 200, 200)), ((230, 520), (230, 520)))
    for k in ausschnitte(lay, 1920, 1080):
        assert abs(k.w / k.h - 1080 / 960) < 0.02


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


def test_grosses_gesicht_zu_gross_fuer_facecam_in_der_mitte_bleibt_eine():
    # Gesicht 0.267 gross, soll nicht als Facecam gelten; in der Bildmitte bleibt es "eine"
    assert einordnen([g(830, 450, 290, 288)], 1920, 1080).art == "eine"


def test_grosses_gesicht_ausserhalb_der_mitte_gibt_breit():
    # Kamera-Stream ohne Spiel: Gesicht rechts (cx 0.85), die Haende mit den Karten links
    assert einordnen([g(1518, 420, 223, 288)], 1920, 1080).art == "breit"
    assert einordnen([g(100, 420, 223, 288)], 1920, 1080).art == "breit"


def test_zeitweise_sichtbares_gesicht_gibt_breit():
    # Codex-Fall: 4 von 10 Bildern ein grosses Gesicht, 3 Bilder anderswo, 3 ohne Gesicht
    bilder = ([[Box(860, 300, 260, 260)]] * 4 + [[Box(200, 300, 260, 260)]] * 3 + [[]] * 3)
    gr = gruppen(bilder, 1920, 1080)
    assert [x.anteil for x in gr] == [0.4]
    assert einordnen(gr, 1920, 1080).art == "breit"


def test_facecam_unter_schwelle_gibt_breit():
    assert einordnen([g(1600, 750, 140, 140, 0.59)], 1920, 1080).art == "breit"
    assert einordnen([g(1600, 750, 140, 140, 0.6)], 1920, 1080).art == "facecam"


def test_aufstehen_bleibt_in_der_spanne():
    # Person sitzt bei y=300, steht in 30 Prozent der Bilder auf (y=80)
    bilder = [[Box(860, 300, 260, 260)]] * 7 + [[Box(860, 80, 260, 260)]] * 3
    gr = gruppen(bilder, 1920, 1080)
    assert gr[0].spanne == (80, 560)
    l = einordnen(gr, 1920, 1080)
    assert l.art == "eine" and l.spannen == ((80, 560),)
    (a,) = ausschnitte(l, 1920, 1080)
    assert a.y <= 80 and a.y + a.h >= 1080


def test_aufstehen_facecam_fenster_schiebt_nach_oben():
    spanne = (300, 700)
    l = Layout("facecam", (Box(1500, 500, 150, 150),), (spanne,))
    o, _ = ausschnitte(l, 1920, 1080)
    assert o.y <= 500 and o.y + o.h >= 650


def test_facecam_oben_zeigt_gesicht_mit_kleinem_fenster():
    gesicht = Box(1518, 642, 155, 195)
    o, _ = ausschnitte(Layout("facecam", (gesicht,)), 1920, 1080)
    assert o.h == 312 and o.y <= gesicht.y and o.y + o.h >= gesicht.y + gesicht.h


def test_facecam_spanne_verschiebt_nur_soweit_gesicht_drin_bleibt():
    # Probelauf: Gesicht y 642 bis 837, Spanne (261, 860) passt nicht ins Fenster
    gesicht = Box(1518, 642, 155, 195)
    o, _ = ausschnitte(Layout("facecam", (gesicht,), ((261, 860),)), 1920, 1080)
    assert o.y <= 642 and o.y + o.h >= 837


def test_spanne_zu_gross_mittig_auf_spanne():
    l = Layout("zwei", (Box(300, 300, 150, 150), Box(1300, 300, 150, 150)), ((0, 1000), (300, 450)))
    o, u = ausschnitte(l, 1920, 1080)
    assert o.y == 200 and o.h == 600
    assert u.y <= 300 and u.y + u.h >= 450


def test_gruppe_ohne_spanne_nimmt_box():
    assert g(0, 10, 5, 20).senkrecht == (10, 30)


def test_gesichtsbereiche_eine():
    l = einordnen([g(860, 540, 260, 260)], 1920, 1080)
    (k,) = ausschnitte(l, 1920, 1080)
    (bereich,) = gesichtsbereiche(l, [k])
    s = 1920 / k.h
    assert bereich == (round((540 - 0.35 * 260) * s), round((800 + 0.2 * 260) * s))
    assert bereich[0] < 960 < bereich[1]  # schneidet die Mitte des Bildes


def test_gesichtsbereiche_zwei_je_haelfte():
    l = Layout("zwei", (Box(300, 300, 150, 150), Box(1300, 300, 150, 150)))
    boxen = ausschnitte(l, 1920, 1080)
    oben, unten = gesichtsbereiche(l, boxen)
    assert 0 <= oben[0] < oben[1] <= 960
    assert 960 <= unten[0] < unten[1] <= 1920


def test_gesichtsbereiche_facecam_nur_oben():
    l = Layout("facecam", (Box(1500, 500, 150, 150),))
    boxen = ausschnitte(l, 1920, 1080)
    (bereich,) = gesichtsbereiche(l, boxen)
    assert bereich[1] <= 960


def test_gesichtsbereiche_breit_leer():
    assert gesichtsbereiche(Layout("breit", ()), []) == []

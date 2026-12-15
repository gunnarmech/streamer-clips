import pytest

from clips.fenster import Grenzen, einpassen, grundfenster
from clips.moment import Bewertung
from clips.untertitel import Wort


def b(ks, m, re):
    return Bewertung(8, True, "x", "Kurz Titel", None, ks, m, re, "")


def summe(f):
    return sum(e - s for s, e in f)


def test_grundfenster_an_wortgrenzen():
    w = [Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0), Wort("Gott!", 11.9, 12.4), Wort("Was", 13.9, 14.2)]
    g = grundfenster(b(7.6, 10.0, 13.0), w, 21.0)
    assert (g.start, g.ende) == (7.5, 14.2)
    assert (g.kontext_start, g.reaktion_ende, g.dauer) == (7.6, 13.0, 21.0)


def test_grundfenster_nie_ueber_dauer():
    g = grundfenster(b(2.0, 5.0, 20.5), [], 21.0)
    assert g.ende == 21.0


def test_grundfenster_zu_lang_none():
    assert grundfenster(b(0.0, 10.0, 26.0), [], 40.0) is None


def test_grundfenster_wort_hoechstens_eine_sekunde_frueher():
    w = [Wort("Hallo", 5.0, 5.2)]
    assert grundfenster(b(7.0, 8.0, 9.0), w, 20.0).start == 7.0


def test_einpassen_schon_im_ziel_unveraendert():
    gs = [Grenzen(2.0, 15.0, 3.0, 12.0, 30.0)] * 5  # Summe 65
    assert einpassen(gs) == [(2.0, 15.0)] * 5


def test_einpassen_verlaengert_erst_vorn_dann_hinten():
    gs = [Grenzen(5.0, 15.0, 5.0, 14.0, 30.0)] * 5  # Summe 50
    f = einpassen(gs)
    assert 61.5 <= summe(f) <= 89.8
    assert all(e <= 15.0 + 1e-9 for _, e in f)  # 11,5 s fehlen, vorn reicht (5 x 5 s)


def test_einpassen_verlaengert_hinten_wenn_vorn_nicht_reicht():
    gs = [Grenzen(2.0, 12.0, 2.0, 11.0, 30.0)] * 5  # Summe 50, vorn nur 10 s
    f = einpassen(gs)
    assert all(s == 0.0 for s, _ in f)
    assert 61.5 <= summe(f) <= 89.8
    assert all(e <= 14.0 + 1e-9 for _, e in f)


def test_einpassen_hinten_hoechstens_zwei_sekunden():
    gs = [Grenzen(0.0, 10.0, 0.0, 9.0, 30.0)] * 5  # vorn kein Platz, Summe 50
    assert einpassen(gs) is None  # hinten nur 5 x 2 s = 60 < 61,5


def test_einpassen_hinten_nie_ueber_dauer():
    gs = [Grenzen(0.0, 10.0, 0.0, 9.0, 10.5)] * 5
    assert einpassen(gs) is None


def test_einpassen_vorn_nie_ueber_25_s():
    # Summe 56 (< 61,5); der lange Platz (24 s) darf vorn nur 1 s wachsen, hinten ist die Kappe erreicht
    gs = [Grenzen(10.0, 34.0, 10.0, 33.0, 50.0)] + [Grenzen(5.0, 13.0, 5.0, 12.0, 40.0)] * 4
    f = einpassen(gs)
    assert f is not None
    assert 61.5 <= summe(f) <= 89.8
    assert all(e - s <= 25.0 + 1e-9 for s, e in f)


def test_einpassen_hebt_platz_unter_vier_sekunden_an():
    gs = [Grenzen(5.0, 7.0, 5.0, 6.0, 30.0)] + [Grenzen(0.0, 15.0, 0.0, 14.0, 30.0)] * 4  # Summe 62
    f = einpassen(gs)
    assert f is not None
    assert all(e - s >= 4.0 - 1e-9 for s, e in f)
    assert 61.5 <= summe(f) <= 89.8


def test_einpassen_platz_unter_vier_sekunden_nicht_erreichbar_none():
    gs = [Grenzen(0.0, 3.0, 0.0, 2.0, 3.0)] + [Grenzen(0.0, 15.0, 0.0, 14.0, 30.0)] * 4
    assert einpassen(gs) is None


def test_einpassen_kuerzt_nie_vor_reaktion_ende_und_nie_hinter_kontext_start():
    gs = [Grenzen(0.0, 22.0, 3.0, 20.0, 30.0)] * 5  # Summe 110
    f = einpassen(gs)
    assert all(s <= 3.0 + 1e-9 and e >= 20.0 - 1e-9 for s, e in f)
    assert summe(f) <= 89.8


def test_einpassen_kuerzt_laengste_plaetze_hinten():
    gs = [Grenzen(0.0, 25.0, 0.0, 10.0, 40.0)] * 2 + [Grenzen(0.0, 14.0, 0.0, 10.0, 40.0)] * 3  # Summe 92
    f = einpassen(gs)
    assert summe(f) <= 89.8 + 1e-9
    assert [e for _, e in f][2:] == [14.0] * 3  # kuerzere Plaetze bleiben


def test_einpassen_zu_lang_unmoeglich_none():
    gs = [Grenzen(0.0, 21.0, 0.0, 20.0, 30.0)] * 5  # Kern schon 100 s
    assert einpassen(gs) is None


def test_einpassen_kurzmodus_nutzt_material_bis_zum_verlaengerungsziel():
    gs = [Grenzen(10.0, 15.0, 10.0, 15.0, 30.0)] * 5  # 25 s, vorn je 10 s Material
    # Standard: nur bis knapp ueber die Untergrenze (30 s), das Material bleibt ungenutzt.
    assert summe(einpassen(gs, min_gesamt=30.0)) == pytest.approx(30.0, abs=1e-3)
    # Mit Ziel 61,5: bis dorthin, die Untergrenze 30 bleibt die Pruefgrenze.
    assert summe(einpassen(gs, min_gesamt=30.0, verlaengern_bis=61.5)) == pytest.approx(61.5, abs=1e-3)
    # Reicht das Material nicht (nur 5 x 2 s hinten), wird es ganz genutzt.
    knapp = [Grenzen(0.0, 5.0, 0.0, 5.0, 20.0)] * 5
    assert summe(einpassen(knapp, min_gesamt=30.0, verlaengern_bis=61.5)) == pytest.approx(35.0, abs=1e-3)


def test_einpassen_verlaengerungsziel_laesst_untergrenze_gelten():
    gs = [Grenzen(0.0, 4.0, 0.0, 4.0, 4.0)] * 5
    assert einpassen(gs, min_gesamt=30.0, verlaengern_bis=61.5) is None

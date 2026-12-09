import re

import pytest

from clips.gesicht import Box
from clips.zuschnitt import (
    CLIPBEREICH,
    ausschnitt_bei,
    crop_filter,
    grundausschnitt,
    zoom_faktor,
)

B, H = 1920, 1080


def test_grund_mittig_ohne_gesicht():
    g = grundausschnitt(B, H, None)
    assert g.h == 1080
    assert g.w == round(1080 * 1080 / 940)
    assert g.y == 0
    assert g.x == (B - g.w) // 2


def test_grund_gesicht_rechts():
    gesicht = Box(1700, 800, 150, 150)
    g = grundausschnitt(B, H, gesicht)
    assert g.x <= gesicht.x and g.x + g.w >= gesicht.x + gesicht.w
    assert g.y <= gesicht.y and g.y + g.h >= gesicht.y + gesicht.h
    assert g.x >= 0 and g.x + g.w <= B


def test_grund_schmales_quellbild():
    g = grundausschnitt(1000, 1080, None)
    assert g.w == 1000 and g.x == 0
    assert g.h == round(1000 * 940 / 1080)


def test_clipbereich():
    assert CLIPBEREICH == (0, 860, 1080, 940)


def test_zoom_faktor_kurve():
    sp = [5.0]
    assert zoom_faktor(4.0, sp) == 1.0
    assert zoom_faktor(5.3, sp) == 1.6
    assert zoom_faktor(6.4, sp) == 1.6
    assert zoom_faktor(7.0, sp) == 1.0
    assert zoom_faktor(5.15, sp) == pytest.approx(1.3)
    assert zoom_faktor(6.65, sp) == pytest.approx(1.3)


def test_crop_fest_ohne_gesicht():
    g = grundausschnitt(B, H, None)
    f = crop_filter(g, None, [5.0], B, H)
    assert "between(" not in f
    assert f == f"crop={g.w}:{g.h}:{g.x}:{g.y},scale=1080:940,setsar=1"


def test_crop_fest_ohne_spitzen():
    gesicht = Box(1700, 800, 150, 150)
    g = grundausschnitt(B, H, gesicht)
    f = crop_filter(g, gesicht, [], B, H)
    assert "between(" not in f
    assert f.endswith("scale=1080:940,setsar=1")


def test_crop_zoom_mit_gesicht():
    gesicht = Box(1700, 800, 150, 150)
    g = grundausschnitt(B, H, gesicht)
    f = crop_filter(g, gesicht, [5.0], B, H)
    assert "between(t," in f
    assert f.endswith("scale=1080:940,setsar=1")
    assert f.startswith(f"crop={g.w}:{g.h}:{g.x}:{g.y},scale=w=")
    assert "eval=frame" in f
    assert "crop=1080:940:x=" in f


def test_position_nutzt_zoomausdruck_statt_iw_ih():
    gesicht = Box(1700, 800, 150, 150)
    g = grundausschnitt(B, H, gesicht)
    f = crop_filter(g, gesicht, [5.0], B, H)
    skaliert, ausschnitt = f.split(",scale=w=")[1].split(":eval=frame,")
    pos = ausschnitt.split(",scale=1080:940")[0]
    assert "iw" not in pos and "ih" not in pos
    sw = re.search(r"w='([^']*)'", "w=" + skaliert).group(1)
    sh = re.search(r"h='([^']*)'", skaliert).group(1)
    assert sw in pos and sh in pos


def test_kein_unescaptes_komma_in_ausdruecken():
    gesicht = Box(1700, 800, 150, 150)
    g = grundausschnitt(B, H, gesicht)
    f = crop_filter(g, gesicht, [5.0, 12.5], B, H)
    ohne_quotes = re.sub(r"'[^']*'", "''", f)
    assert "'" not in ohne_quotes.replace("''", "")
    teile = ohne_quotes.split(",")
    assert len(teile) == 5
    for teil in teile:
        assert re.match(r"^(crop|scale|setsar)=", teil)


def test_zoom_gesicht_bleibt_drin():
    for gesicht in (Box(1700, 800, 150, 150), Box(100, 50, 300, 300), Box(900, 400, 80, 100)):
        g = grundausschnitt(B, H, gesicht)
        for i in range(101):
            t = i / 10
            a = ausschnitt_bei(t, g, gesicht, [5.0])
            assert a.x <= gesicht.x and a.y <= gesicht.y
            assert a.x + a.w >= gesicht.x + gesicht.w
            assert a.y + a.h >= gesicht.y + gesicht.h
            assert a.x >= 0 and a.y >= 0 and a.x + a.w <= B and a.y + a.h <= H
            assert a.x >= g.x and a.x + a.w <= g.x + g.w
            assert a.y >= g.y and a.y + a.h <= g.y + g.h


def test_zoom_wirkt():
    gesicht = Box(900, 400, 80, 100)
    g = grundausschnitt(B, H, gesicht)
    assert ausschnitt_bei(4.0, g, gesicht, [5.0]).w == g.w
    assert ausschnitt_bei(6.0, g, gesicht, [5.0]).w < g.w * 0.7


def test_grosses_gesicht_zoomt_nicht_ueber_gesicht_hinaus():
    gesicht = Box(400, 100, 1100, 900)
    g = grundausschnitt(B, H, gesicht)
    a = ausschnitt_bei(6.0, g, gesicht, [5.0])
    assert a.x <= gesicht.x and a.x + a.w >= gesicht.x + gesicht.w

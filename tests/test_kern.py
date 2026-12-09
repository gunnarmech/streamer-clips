from unittest.mock import MagicMock, patch
from pathlib import Path

from clips import kern
from clips.untertitel import Wort


def _spitze_lautheit():
    laut = [0.1] * 300
    for i in range(200, 220):
        laut[i] = 1.0
    return laut


def test_kern_um_spitze():
    woerter = [Wort(text="a", start=17.3, ende=17.8), Wort(text="b", start=23.9, ende=24.4)]
    start, ende = kern.kern_fenster(_spitze_lautheit(), woerter, 30.0, 8.0)
    assert start <= 20.0 and ende >= 22.0
    assert abs((ende - start) - 8.0) <= 1.5
    assert 0.0 <= start and ende <= 30.0


def test_kern_ohne_woerter():
    start, ende = kern.kern_fenster(_spitze_lautheit(), [], 30.0, 8.0)
    assert abs((ende - start) - 8.0) < 1e-6
    assert start <= 20.0 and ende >= 22.0


def test_kern_kurzer_clip():
    assert kern.kern_fenster([0.5] * 50, [], 5.0, 8.0) == (0.0, 5.0)


def test_spitzen_abstand():
    laut = [0.1] * 200
    laut[50] = 0.9
    laut[70] = 1.0
    assert kern.spitzen(laut, 0.0, 20.0) == [7.0]
    laut[70] = 0.1
    laut[110] = 1.0
    assert kern.spitzen(laut, 0.0, 20.0) == [5.0, 11.0]


def test_laengen_auffuellen():
    ziele = kern.laengen_verteilen([30.0] * 5, [8.0] * 5)
    assert 61 <= sum(ziele) <= 62
    assert all(4 <= z <= 25 for z in ziele)


def test_laengen_kuerzen():
    ziele = kern.laengen_verteilen([30.0] * 5, [25.0] * 5)
    assert sum(ziele) <= 90
    assert all(4 <= z <= 25 for z in ziele)


def test_laengen_unmoeglich():
    assert kern.laengen_verteilen([10.0] * 5, [8.0] * 5) is None


def test_lautheit_ohne_ton():
    container = MagicMock()
    container.streams.audio = []
    container.__enter__.return_value = container
    with patch("clips.kern.av.open", return_value=container):
        assert kern.lautheit(Path("x.mp4")) == []


def test_kern_nichtganzzahlige_dauer_spitze_am_ende():
    laut = [0.1] * 100 + [1.0] * 20
    start, ende = kern.kern_fenster(laut, [], 11.96, 8.0)
    assert 0.0 <= start and ende <= 11.96
    assert abs((ende - start) - 8.0) < 1e-6

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import pytest  # noqa: E402

import beispiele  # noqa: E402
from beispiele import _angabe, _clip_aus_datei, _dauer  # noqa: E402


def test_dauer_in_sekunden():
    assert _dauer("  Duration: 01:02:03.50, start: 0.0") == 3723.5
    assert _dauer("  Duration: 00:00:29.04, start") == 29.04


def test_dauer_fehlt_gibt_null():
    assert _dauer("kein Video") == 0.0


def test_angabe_mit_und_ohne_titel():
    assert _angabe("AbcClip") == ("AbcClip", "")
    assert _angabe("AbcClip=Trymacs fliegt") == ("AbcClip", "Trymacs fliegt")
    assert _angabe("AbcClip=a=b") == ("AbcClip", "a=b")


@pytest.mark.parametrize("arg", ["AbcClip=", "AbcClip=  ", "=Titel", ""])
def test_angabe_leerer_titel_oder_id_ist_ungueltig(arg):
    with pytest.raises(ValueError):
        _angabe(arg)


def test_clip_aus_datei_nimmt_dauer_der_datei_und_titel(monkeypatch, tmp_path):
    datei = tmp_path / "x-roh.mp4"
    monkeypatch.setattr(beispiele.bauen, "laden", lambda clip, ordner: datei)
    monkeypatch.setattr(beispiele, "dateidauer", lambda pfad: 21.5 if pfad == datei else 0.0)
    clip = _clip_aus_datei("x", "Trymacs fliegt", tmp_path)
    assert clip.duration == 21.5 and clip.title == "Trymacs fliegt" and clip.id == "x"

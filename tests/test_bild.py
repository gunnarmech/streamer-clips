import base64
import json
from pathlib import Path

import pytest

from clips import bild
from clips.bild import BildBefund, anwenden, pruefen, pruefen_bild, standbilder, verrechnen
from clips.moment import LEITPLANKE_S, Bewertung
from clips.untertitel import Wort
from tests.test_moment import FakeHttp

JPEG = b"\xff\xd8bild"


def bewertung(**kw):
    werte = dict(
        punkte=8, verstaendlich=True, worum="Er zieht ein Mew", kurztitel="Mew gezogen",
        kategorie="lost", kontext_start=4.0, moment=8.0, reaktion_ende=10.0, begruendung="",
    )
    werte.update(kw)
    return Bewertung(**werte)


def clipdaten(dauer=20.0):
    return {
        "id": "c1", "titel": "Trymacs zieht RGB Mew", "dauer": dauer, "worum": "Mew wird gezogen",
        "woerter": [Wort("Wir", 7.5, 7.7), Wort("ziehen.", 7.9, 8.4)],
    }


BILDER = [(0.5, JPEG), (1.5, JPEG), (2.5, JPEG)]


def antwort(**kw):
    roh = {"sichtbar": True, "was_man_sieht": "Eine Karte wird gezogen", "moment": 2.5}
    roh.update(kw)
    return json.dumps(roh)


# standbilder

def _fake_ffmpeg(befehle, anzahl):
    """Schreibt anzahl Bilder in den Ordner des Ausgabemusters (letztes Argument)."""
    def fake_run(cmd, **kw):
        befehle.append(cmd)
        ordner = Path(cmd[-1]).parent
        for i in range(1, anzahl + 1):
            (ordner / f"b{i:03d}.jpg").write_bytes(JPEG + bytes([i]))

        class R:
            returncode = 0
            stderr = ""
        return R()
    return fake_run


def test_standbilder_zeiten_und_befehl(monkeypatch, tmp_path):
    befehle = []
    monkeypatch.setattr(bild.subprocess, "run", _fake_ffmpeg(befehle, 5))
    ergebnis = standbilder(tmp_path / "clip.mp4", 3.2)
    assert [t for t, _ in ergebnis] == [0.5, 1.5, 2.5]  # nicht ueber die Dauer hinaus
    assert ergebnis[0][1] == JPEG + bytes([1])
    cmd = befehle[0]
    assert "fps=1,scale=448:-2" in cmd and cmd[cmd.index("-q:v") + 1] == "6"
    assert cmd[cmd.index("-frames:v") + 1] == "60"
    assert cmd[cmd.index("-ss") + 1] == "0.5"


def test_standbilder_hoechstens_60(monkeypatch, tmp_path):
    monkeypatch.setattr(bild.subprocess, "run", _fake_ffmpeg([], 80))
    assert len(standbilder(tmp_path / "c.mp4", 200.0)) == 60


def test_standbilder_ffmpeg_fehler(monkeypatch, tmp_path):
    class R:
        returncode = 1
        stderr = "kaputt"

    monkeypatch.setattr(bild.subprocess, "run", lambda cmd, **kw: R())
    with pytest.raises(RuntimeError):
        standbilder(tmp_path / "c.mp4", 10.0)


# pruefen

def test_pruefen_gueltig():
    assert pruefen({"sichtbar": True, "was_man_sieht": "X", "moment": 2.5}, 20.0) == BildBefund(True, "X", 2.5)
    assert pruefen({"sichtbar": False, "was_man_sieht": "Y", "moment": None}, 20.0) == BildBefund(False, "Y", None)


@pytest.mark.parametrize("roh", [
    None, [], {"was_man_sieht": "X", "moment": 1.0}, {"sichtbar": "ja", "was_man_sieht": "X"},
    {"sichtbar": 1, "was_man_sieht": "X"}, {"sichtbar": True, "was_man_sieht": 5},
    {"sichtbar": True},
])
def test_pruefen_ungueltig(roh):
    assert pruefen(roh, 20.0) is None


@pytest.mark.parametrize("moment", ["2,5", "zwei", True, -1.0, 21.0, [1]])
def test_pruefen_ungueltiger_moment_wird_none(moment):
    b = pruefen({"sichtbar": True, "was_man_sieht": "X", "moment": moment}, 20.0)
    assert b == BildBefund(True, "X", None)


def test_pruefen_ohne_momentfeld_und_grenzen():
    assert pruefen({"sichtbar": True, "was_man_sieht": "X"}, 20.0).moment is None
    assert pruefen({"sichtbar": True, "was_man_sieht": "X", "moment": 0}, 20.0).moment == 0.0
    assert pruefen({"sichtbar": True, "was_man_sieht": "X", "moment": 20}, 20.0).moment == 20.0


# pruefen_bild

def test_pruefen_bild_anfrage_mit_bildern():
    http = FakeHttp([antwort()])
    b = pruefen_bild(clipdaten(), BILDER, ["m1"], "k", session=http)
    assert b == BildBefund(True, "Eine Karte wird gezogen", 2.5)
    inhalt = http.aufrufe[0]["json"]["messages"][0]["content"]
    assert inhalt[0]["type"] == "text"
    assert "Trymacs zieht RGB Mew" in inhalt[0]["text"] and "Mew wird gezogen" in inhalt[0]["text"]
    assert "[7.5] Wir" in inhalt[0]["text"] and "sichtbar" in inhalt[0]["text"]
    assert [e["text"] for e in inhalt[1::2]] == ["Sekunde 0.5:", "Sekunde 1.5:", "Sekunde 2.5:"]
    url = inhalt[2]["image_url"]["url"]
    assert url == "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()
    assert http.aufrufe[0]["json"]["model"] == "m1"


def test_pruefen_bild_worum_leer_ok():
    http = FakeHttp([antwort()])
    c = clipdaten()
    c["worum"] = ""
    assert pruefen_bild(c, BILDER, ["m1"], "k", session=http) is not None


def test_pruefen_bild_naechstes_modell_bei_fehler_und_ungueltig():
    http = FakeHttp([None, "kein json", antwort(sichtbar="ja"), antwort()])
    b = pruefen_bild(clipdaten(), BILDER, ["a", "b", "c", "d"], "k", session=http)
    assert b is not None and len(http.aufrufe) == 4
    assert [a["json"]["model"] for a in http.aufrufe] == ["a", "b", "c", "d"]


def test_pruefen_bild_alle_scheitern_none():
    assert pruefen_bild(clipdaten(), BILDER, ["a", "b"], "k", session=FakeHttp([None, None])) is None


@pytest.mark.parametrize("modelle,schluessel,bilder", [([], "k", BILDER), (["a"], None, BILDER), (["a"], "k", [])])
def test_pruefen_bild_ohne_voraussetzung_none(modelle, schluessel, bilder):
    http = FakeHttp([antwort()])
    assert pruefen_bild(clipdaten(), bilder, modelle, schluessel, session=http) is None
    assert http.aufrufe == []


def test_pruefen_bild_frist_und_einzel_zeitlimit():
    t = [0.0]
    http = FakeHttp([None, None, None])
    pruefen_bild(clipdaten(), BILDER, ["a", "b", "c"], "k", frist_s=60.0, uhr=lambda: t[0], session=http)
    assert http.aufrufe[0]["timeout"] == 60.0  # Rest der Frist unter EINZEL_ZEITLIMIT_S

    t = [0.0]

    def uhr():
        t[0] += 40.0
        return t[0]

    http = FakeHttp([None] * 5)
    pruefen_bild(clipdaten(), BILDER, ["a", "b", "c", "d", "e"], "k", frist_s=100.0, uhr=uhr, session=http)
    assert len(http.aufrufe) < 5  # Frist beendet die Schleife


def test_pruefen_bild_einzel_zeitlimit_obergrenze():
    http = FakeHttp([None])
    pruefen_bild(clipdaten(), BILDER, ["a"], "k", session=http)
    assert http.aufrufe[0]["timeout"] == bild.EINZEL_ZEITLIMIT_S


# anwenden

def test_anwenden_ohne_befund_unveraendert():
    b = bewertung()
    assert anwenden(b, None, 20.0) is b


def test_anwenden_nicht_sichtbar():
    b = anwenden(bewertung(), BildBefund(False, "Man sieht keine Karte", None), 20.0)
    assert b.punkte == 3 and b.verstaendlich is False and b.worum == "Man sieht keine Karte"
    assert (b.kontext_start, b.moment, b.reaktion_ende) == (4.0, 8.0, 10.0)


def test_anwenden_nicht_sichtbar_punkte_nie_hoeher_und_worum_leer_bleibt():
    b = anwenden(bewertung(punkte=2), BildBefund(False, "", None), 20.0)
    assert b.punkte == 2 and b.worum == "Er zieht ein Mew" and b.verstaendlich is False


def test_anwenden_sichtbar_ohne_moment_unveraendert():
    b = bewertung()
    assert anwenden(b, BildBefund(True, "X", None), 20.0) == b


def test_anwenden_moment_setzt_zeiten():
    b = anwenden(bewertung(), BildBefund(True, "X", 10.5), 20.0)
    assert b.moment == 10.5
    # Start 4.0 laege 6.5 s vor dem Moment: Leitplanke zieht ihn auf moment - 6
    assert b.kontext_start == 10.5 - LEITPLANKE_S and b.reaktion_ende == 12.0


def test_anwenden_start_mindestens_2_5_vor_moment_und_leitplanke():
    b = anwenden(bewertung(kontext_start=9.0, moment=9.5, reaktion_ende=11.0), BildBefund(True, "X", 10.5), 20.0)
    assert b.kontext_start == 8.0 and b.reaktion_ende == 12.0
    b = anwenden(bewertung(kontext_start=0.0, moment=3.0, reaktion_ende=5.0), BildBefund(True, "X", 12.0), 20.0)
    assert b.kontext_start == 12.0 - LEITPLANKE_S


def test_anwenden_mit_begruendung_keine_leitplanke():
    b = anwenden(
        bewertung(kontext_start=0.0, moment=3.0, reaktion_ende=5.0, begruendung="langer Anlauf"),
        BildBefund(True, "X", 12.0), 20.0,
    )
    assert b.kontext_start == 0.0


def test_anwenden_grenzen_null_und_dauer():
    b = anwenden(bewertung(kontext_start=0.0, moment=1.0, reaktion_ende=2.0), BildBefund(True, "X", 1.0), 20.0)
    assert b.kontext_start == 0.0 and b.moment == 1.0
    b = anwenden(bewertung(), BildBefund(True, "X", 19.5), 20.0)
    assert b.reaktion_ende == 20.0 and b.kontext_start <= b.moment <= b.reaktion_ende
    b = anwenden(bewertung(), BildBefund(True, "X", 20.0), 20.0)
    assert b.kontext_start <= b.moment <= b.reaktion_ende == 20.0


def test_anwenden_reihenfolge_immer_gewahrt():
    for m in (0.0, 0.7, 3.0, 9.9, 15.0, 19.9, 20.0):
        b = anwenden(bewertung(), BildBefund(True, "X", m), 20.0)
        assert 0 <= b.kontext_start <= b.moment <= b.reaktion_ende <= 20.0


# verrechnen

def test_verrechnen_wendet_an():
    http = FakeHttp([antwort(sichtbar=False, moment=None, was_man_sieht="Nichts")])
    b, f = verrechnen(clipdaten(), bewertung(), BILDER, ["m"], "k", session=http)
    assert f == BildBefund(False, "Nichts", None) and b.punkte == 3


def test_verrechnen_fehler_jeder_art_laesst_text(capsys):
    def kaputt(*a, **k):
        raise KeyError("geheim")

    b0 = bewertung()
    b, f = verrechnen(clipdaten(), b0, BILDER, ["m"], "k", pruefer=kaputt)
    assert b is b0 and f is None
    err = capsys.readouterr().err
    assert "KeyError" in err and "geheim" not in err


def test_verrechnen_bilder_als_funktion_ffmpeg_fehler(capsys):
    def keine():
        raise RuntimeError("ffmpeg kaputt")

    b0 = bewertung()
    b, f = verrechnen(clipdaten(), b0, keine, ["m"], "k")
    assert b is b0 and f is None
    assert "RuntimeError" in capsys.readouterr().err


def test_verrechnen_ohne_modelle_oder_schluessel_nichts():
    b0 = bewertung()
    assert verrechnen(clipdaten(), b0, BILDER, [], "k") == (b0, None)
    assert verrechnen(clipdaten(), b0, BILDER, ["m"], None) == (b0, None)

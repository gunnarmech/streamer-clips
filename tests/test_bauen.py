import subprocess
from datetime import datetime, timezone

import pytest

from clips import bauen
from clips.modell import Clip

CLIP = Clip("abc", "https://clips.twitch.tv/abc", "trymacs", "T", 1,
            datetime(2026, 11, 30, tzinfo=timezone.utc), 30.0, None, None, "")


def test_laden_ruft_yt_dlp_mit_format(monkeypatch, tmp_path):
    aufrufe = []

    def fake_run(cmd, **kw):
        aufrufe.append(cmd)
        (tmp_path / "abc-roh.mp4").write_bytes(b"x")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(bauen.subprocess, "run", fake_run)
    assert bauen.laden(CLIP, tmp_path) == tmp_path / "abc-roh.mp4"
    cmd = aufrufe[0]
    assert "best[ext=mp4]/best" in cmd and "https://clips.twitch.tv/abc" in cmd


def test_laden_fehler(monkeypatch, tmp_path):
    monkeypatch.setattr(
        bauen.subprocess, "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "HTTP 404"),
    )
    with pytest.raises(bauen.DownloadFehler):
        bauen.laden(CLIP, tmp_path)


from pathlib import Path

from clips.auswahl import Treffer
from clips.erkennung import Gruppe
from clips.gesicht import Box
from clips.suche import meldung_frisch
from clips.archiv import meldung_archiv
from clips.moment import Bewertung
from clips.untertitel import Wort


@pytest.fixture
def stuetzen(monkeypatch, tmp_path):
    """Ersetzt laden, transkribieren, finden, ueberschrift und rendern."""
    z = {"aufrufe": [], "ueberschrift_text": None, "render_fehler": False}
    monkeypatch.setattr(bauen, "laden", lambda c, o: tmp_path / "abc-roh.mp4")
    monkeypatch.setattr(bauen, "transkribieren", lambda p: [Wort("Hallo", 0, 1), Wort("Welt", 1, 2)])
    monkeypatch.setattr(bauen, "einblenden", lambda: False)
    monkeypatch.setattr(bauen.erkennung, "finden", lambda p: ([], 0, 0))
    z["bewertung"] = None
    z["bewerten_aufrufe"] = []
    monkeypatch.setattr(bauen.kern, "lautheit", lambda p: [0.0])
    monkeypatch.setattr(bauen.kern, "spitzen", lambda laut, a, b: [])

    def fake_bewerten(clips, modelle, schluessel, session=None, frist_s=None, name="", nur_zeiten=False):
        z["bewerten_aufrufe"].append(
            {"clips": clips, "modelle": modelle, "schluessel": schluessel, "frist_s": frist_s, "name": name,
             "nur_zeiten": nur_zeiten}
        )
        if isinstance(z["bewertung"], Exception):
            raise z["bewertung"]
        return None if z["bewertung"] is None else {clips[0]["id"]: z["bewertung"]}

    monkeypatch.setattr(bauen.moment, "bewerten", fake_bewerten)

    def fake_ueberschrift(titel, text, name, modelle, schluessel):
        z["ueberschrift_text"] = text
        return f"{name} Feinschmecker"

    monkeypatch.setattr(bauen, "ueberschrift_modell", fake_ueberschrift)

    def fake_rendern(quelle, ziel, titel, ass_pfad, ffmpeg="ffmpeg", art="breit",
                     ausschnitte=None, ueberschrift=None, meiden=None, start=0.0):
        z["aufrufe"].append({"start": start, "art": art, "ausschnitte": ausschnitte, "ass_pfad": ass_pfad,
                             "ueberschrift": ueberschrift, "meiden": meiden})
        if z["render_fehler"] and art != "breit":
            raise RuntimeError("ffmpeg")

    monkeypatch.setattr(bauen, "rendern", fake_rendern)
    return z


def test_bauen_facecam(stuetzen, monkeypatch, tmp_path):
    monkeypatch.setattr(
        bauen.erkennung, "finden", lambda p: ([Gruppe(Box(1600, 750, 140, 140), 1.0)], 1920, 1080)
    )
    g = bauen.bauen(CLIP, tmp_path, "Trymacs", ["m"], "k")
    assert g.layout == "facecam" and g.ueberschrift == "Trymacs Feinschmecker"
    letzter = stuetzen["aufrufe"][-1]
    assert letzter["art"] == "facecam" and len(letzter["ausschnitte"]) == 2
    assert letzter["ass_pfad"] is None
    assert stuetzen["ueberschrift_text"] == "Hallo Welt"


def test_bauen_whisper_fehler(stuetzen, monkeypatch, tmp_path):
    def kaputt(p):
        raise RuntimeError("whisper")

    monkeypatch.setattr(bauen, "transkribieren", kaputt)
    assert bauen.bauen(CLIP, tmp_path).pfad.name == "abc.mp4"
    assert stuetzen["ueberschrift_text"] == ""


def test_bauen_whisper_fehler_meldet_typ_auf_stderr(stuetzen, monkeypatch, tmp_path, capsys):
    def kaputt(p):
        raise ValueError("geheimer Inhalt")

    monkeypatch.setattr(bauen, "transkribieren", kaputt)
    bauen.bauen(CLIP, tmp_path)
    err = capsys.readouterr().err
    assert "Whisper fehlgeschlagen: ValueError" in err
    assert "geheimer Inhalt" not in err


def test_bauen_ueberschrift_fehler_meldet_typ(stuetzen, monkeypatch, tmp_path, capsys):
    def kaputt(*a):
        raise KeyError("x")

    monkeypatch.setattr(bauen, "ueberschrift_modell", kaputt)
    bauen.bauen(CLIP, tmp_path)
    assert "Ueberschrift fehlgeschlagen: KeyError" in capsys.readouterr().err


def test_bauen_reicht_gesichtsbereiche_durch(stuetzen, monkeypatch, tmp_path):
    monkeypatch.setattr(
        bauen.erkennung, "finden", lambda p: ([Gruppe(Box(860, 300, 260, 260), 1.0)], 1920, 1080)
    )
    bauen.bauen(CLIP, tmp_path)
    meiden = stuetzen["aufrufe"][-1]["meiden"]
    assert len(meiden) == 1 and meiden[0][0] < meiden[0][1]


def test_bauen_erkennung_leer_breit(stuetzen, tmp_path):
    g = bauen.bauen(CLIP, tmp_path)
    assert g.layout == "breit"
    assert g.ueberschrift == "trymacs Feinschmecker"


def test_bauen_ueberschrift_fehler_nimmt_rueckfall(stuetzen, monkeypatch, tmp_path):
    def kaputt(*a):
        raise RuntimeError("llm")

    monkeypatch.setattr(bauen, "ueberschrift_modell", kaputt)
    monkeypatch.setattr(bauen, "ueberschrift_rueckfall", lambda t: "Rueckfall")
    assert bauen.bauen(CLIP, tmp_path).ueberschrift == "Rueckfall"


def test_bauen_render_fehler_faellt_auf_breit(stuetzen, monkeypatch, tmp_path):
    monkeypatch.setattr(
        bauen.erkennung, "finden", lambda p: ([Gruppe(Box(1600, 750, 140, 140), 1.0)], 1920, 1080)
    )
    stuetzen["render_fehler"] = True
    g = bauen.bauen(CLIP, tmp_path)
    assert [a["art"] for a in stuetzen["aufrufe"]] == ["facecam", "breit"]
    assert stuetzen["aufrufe"][-1]["ausschnitte"] is None
    assert not stuetzen["aufrufe"][-1]["meiden"]
    assert g.layout == "breit"


def test_bauen_render_fehler_meldet_typ(stuetzen, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(
        bauen.erkennung, "finden", lambda p: ([Gruppe(Box(1600, 750, 140, 140), 1.0)], 1920, 1080)
    )
    stuetzen["render_fehler"] = True
    bauen.bauen(CLIP, tmp_path)
    assert "Layout-Render fehlgeschlagen, breit: RuntimeError" in capsys.readouterr().err


def test_bauen_untertitel_wenn_einblenden(stuetzen, monkeypatch, tmp_path):
    monkeypatch.setattr(bauen, "einblenden", lambda: True)
    monkeypatch.setattr(bauen, "ass_text", lambda w, y_mitte, versatz=0.0: "ASS")
    bauen.bauen(CLIP, tmp_path)
    assert stuetzen["aufrufe"][-1]["ass_pfad"] == tmp_path / "abc.ass"


def test_meldung_frisch_mit_ueberschrift():
    jetzt = datetime(2026, 11, 30, 1, tzinfo=timezone.utc)
    treffer = Treffer(CLIP, 1, False)
    titel, text = meldung_frisch(treffer, "Trymacs", jetzt, "Kroko Grund")
    assert text.endswith("\nÜberschrift: Kroko Grund")
    assert titel == "Trymacs: T"
    assert "Überschrift" not in meldung_frisch(treffer, "Trymacs", jetzt)[1]


def test_meldung_archiv_ohne_ueberschrift_wie_bisher():
    assert meldung_archiv(CLIP, "Trymacs") == meldung_archiv(CLIP, "Trymacs", ueberschrift=None)
    assert meldung_archiv(CLIP, "Trymacs", ueberschrift="X")[1].endswith("\nÜberschrift: X")


def test_workflows_haben_openrouter_schluessel():
    import yaml

    wf = Path(__file__).resolve().parent.parent / ".github" / "workflows"
    for datei, job in (("suche.yml", "suche"), ("archiv.yml", "archiv")):
        w = yaml.safe_load((wf / datei).read_text(encoding="utf-8"))
        envs = [s.get("env", {}) for s in w["jobs"][job]["steps"]]
        assert any(e.get("OPENROUTER_API_KEY") == "${{ secrets.OPENROUTER_API_KEY }}" for e in envs)


def bew(kontext_start=7.5, moment=10.0):
    return Bewertung(8, True, "w", "Kurz Titel", None, kontext_start, moment, moment + 3, "")


def test_einzel_start_an_wortgrenze():
    w = [Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0)]
    assert bauen.einzel_start(bew(kontext_start=7.6), w, 21.0) == 7.5


def test_einzel_start_kleiner_schnitt_entfaellt():
    assert bauen.einzel_start(bew(kontext_start=1.2), [], 21.0) == 0.0


def test_einzel_start_rest_unter_acht_entfaellt():
    assert bauen.einzel_start(bew(kontext_start=14.0), [], 21.0) == 0.0


def test_einzel_start_ohne_bewertung_null():
    assert bauen.einzel_start(None, [], 21.0) == 0.0


def test_bauen_reicht_start_an_rendern(stuetzen, monkeypatch, tmp_path):
    monkeypatch.setattr(
        bauen, "transkribieren", lambda p: [Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0)]
    )
    stuetzen["bewertung"] = bew(kontext_start=7.6)
    g = bauen.bauen(CLIP, tmp_path, "Trymacs", ["m"], "k")
    assert stuetzen["aufrufe"][-1]["start"] == 7.5 and g.start == 7.5
    a = stuetzen["bewerten_aufrufe"][0]
    assert a["frist_s"] == bauen.EINZEL_FRIST_S == 120 and a["name"] == "Trymacs"
    assert a["modelle"] == ["m"] and a["schluessel"] == "k" and a["nur_zeiten"] is True
    assert a["clips"][0]["id"] == "abc" and a["clips"][0]["dauer"] == 30.0


def test_bauen_ohne_schluessel_kein_modellaufruf(stuetzen, tmp_path):
    g = bauen.bauen(CLIP, tmp_path)
    assert stuetzen["bewerten_aufrufe"] == [] and g.start == 0.0


def test_bauen_bewerten_fehler_kein_schnitt_typ_auf_stderr(stuetzen, tmp_path, capsys):
    stuetzen["bewertung"] = KeyError("geheimer Inhalt")
    g = bauen.bauen(CLIP, tmp_path, "T", ["m"], "k")
    assert g.start == 0.0 and stuetzen["aufrufe"][-1]["start"] == 0.0
    err = capsys.readouterr().err
    assert "Momentbewertung fehlgeschlagen: KeyError" in err and "geheimer Inhalt" not in err


def test_bauen_render_fehler_breit_behaelt_start(stuetzen, monkeypatch, tmp_path):
    monkeypatch.setattr(
        bauen.erkennung, "finden", lambda p: ([Gruppe(Box(1600, 750, 140, 140), 1.0)], 1920, 1080)
    )
    stuetzen["render_fehler"] = True
    stuetzen["bewertung"] = bew(kontext_start=7.5)
    bauen.bauen(CLIP, tmp_path, "T", ["m"], "k")
    assert [a["start"] for a in stuetzen["aufrufe"]] == [7.5, 7.5]


def test_bauen_untertitel_zeiten_um_start_verschoben(stuetzen, monkeypatch, tmp_path):
    monkeypatch.setattr(bauen, "einblenden", lambda: True)
    gesehen = {}

    def fake_ass(w, y_mitte, versatz=0.0):
        gesehen["versatz"] = versatz
        return "ASS"

    monkeypatch.setattr(bauen, "ass_text", fake_ass)
    stuetzen["bewertung"] = bew(kontext_start=7.5)
    bauen.bauen(CLIP, tmp_path, "T", ["m"], "k")
    assert gesehen["versatz"] == 7.5


def test_bauen_bildpruefung_wirkt_auf_start(stuetzen, monkeypatch, tmp_path):
    monkeypatch.setattr(
        bauen, "transkribieren", lambda p: [Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0)]
    )
    stuetzen["bewertung"] = bew(kontext_start=3.0)
    aufrufe = []

    def fake_verrechnen(clip, b, bilder, modelle, schluessel, **kw):
        aufrufe.append((clip, callable(bilder), modelle, schluessel))
        from dataclasses import replace
        return replace(b, kontext_start=7.6), None

    monkeypatch.setattr(bauen.bild, "verrechnen", fake_verrechnen)
    g = bauen.bauen(CLIP, tmp_path, "T", ["m"], "k", bildmodelle=["bm"])
    assert g.start == 7.5
    assert aufrufe[0][0]["id"] == "abc" and aufrufe[0][1] is True
    assert aufrufe[0][2:] == (["bm"], "k")


def test_bauen_bildpruefung_ohne_bildmodelle_bleibt_text(stuetzen, monkeypatch, tmp_path):
    monkeypatch.setattr(
        bauen, "transkribieren", lambda p: [Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0)]
    )
    stuetzen["bewertung"] = bew(kontext_start=7.6)

    def keine_standbilder(*a, **k):
        raise AssertionError("ohne Bildmodelle darf nichts erzeugt werden")

    monkeypatch.setattr(bauen.bild, "standbilder", keine_standbilder)
    g = bauen.bauen(CLIP, tmp_path, "T", ["m"], "k")
    assert g.start == 7.5


def test_bauen_standbilder_fehler_textergebnis_bleibt(stuetzen, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(
        bauen, "transkribieren", lambda p: [Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0)]
    )
    stuetzen["bewertung"] = bew(kontext_start=7.6)

    def kaputt(*a, **k):
        raise RuntimeError("ffmpeg")

    monkeypatch.setattr(bauen.bild, "standbilder", kaputt)
    g = bauen.bauen(CLIP, tmp_path, "T", ["m"], "k", bildmodelle=["bm"])
    assert g.start == 7.5
    assert "Bildpruefung fehlgeschlagen: RuntimeError" in capsys.readouterr().err

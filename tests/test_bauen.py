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
from clips.untertitel import Wort


@pytest.fixture
def stuetzen(monkeypatch, tmp_path):
    """Ersetzt laden, transkribieren, finden, ueberschrift und rendern."""
    z = {"aufrufe": [], "ueberschrift_text": None, "render_fehler": False}
    monkeypatch.setattr(bauen, "laden", lambda c, o: tmp_path / "abc-roh.mp4")
    monkeypatch.setattr(bauen, "transkribieren", lambda p: [Wort("Hallo", 0, 1), Wort("Welt", 1, 2)])
    monkeypatch.setattr(bauen, "einblenden", lambda: False)
    monkeypatch.setattr(bauen.erkennung, "finden", lambda p: ([], 0, 0))

    def fake_ueberschrift(titel, text, name, modelle, schluessel):
        z["ueberschrift_text"] = text
        return f"{name} Feinschmecker"

    monkeypatch.setattr(bauen, "ueberschrift_modell", fake_ueberschrift)

    def fake_rendern(quelle, ziel, titel, ass_pfad, ffmpeg="ffmpeg", art="breit",
                     ausschnitte=None, ueberschrift=None, meiden=None):
        z["aufrufe"].append({"art": art, "ausschnitte": ausschnitte, "ass_pfad": ass_pfad,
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
    monkeypatch.setattr(bauen, "ass_text", lambda w, y_mitte: "ASS")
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

import sys
import types

from clips import untertitel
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
    assert d[0].endswith("{\\pos(540,960)}ich schwöre wallah")


def test_pause_trennt():
    w = [Wort("a", 0.0, 0.2), Wort("b", 0.3, 0.5), Wort("c", 1.5, 1.8)]
    assert len(zeilen(ass_text(w))) == 2


def test_sonderzeichen():
    d = zeilen(ass_text([Wort("{test}\\", 0.0, 0.5)]))
    assert d[0].endswith("}test")
    assert "{test" not in d[0]


def test_kopf():
    ass = ass_text([Wort("a", 0.0, 0.5)])
    assert "PlayResX: 1080" in ass
    assert "PlayResY: 1920" in ass
    assert "Montserrat ExtraBold" in ass


def test_normale_schreibung():
    ass = ass_text([Wort("Mann,", 0, 0.3), Wort("meine", 0.3, 0.6), Wort("Frau", 0.6, 0.9)])
    assert "Mann, meine Frau" in ass
    assert "MANN" not in ass


def test_standard_mitte():
    assert "\\pos(540,960)" in ass_text([Wort("a", 0.0, 0.5)])


def test_versatz():
    w = [Wort("alt", 9.0, 9.5), Wort("neu", 10.0, 10.5)]
    d = zeilen(ass_text(w, versatz=10.0))
    assert len(d) == 1
    assert d[0].startswith("Dialogue: 0,0:00:00.00,0:00:00.50,Clip,")
    assert "alt" not in d[0]


def test_versatz_wort_ueber_nullpunkt_beginnt_bei_null():
    d = zeilen(ass_text([Wort("halb", 9.8, 10.4)], versatz=10.0))
    assert d[0].startswith("Dialogue: 0,0:00:00.00,0:00:00.40,Clip,")


def _falsches_whisper(monkeypatch):
    geladen = []

    class FalschesModell:
        def __init__(self, name, **kwargs):
            geladen.append(name)

        def transcribe(self, *args, **kwargs):
            return [], None

    modul = types.ModuleType("faster_whisper")
    modul.WhisperModel = FalschesModell
    monkeypatch.setitem(sys.modules, "faster_whisper", modul)
    monkeypatch.setattr(untertitel, "_modelle", {})
    return geladen


def test_modell_aus_env(monkeypatch, tmp_path):
    geladen = _falsches_whisper(monkeypatch)
    monkeypatch.delenv("WHISPER_MODELL", raising=False)
    untertitel.transkribieren(tmp_path / "a.mp4")
    monkeypatch.setenv("WHISPER_MODELL", "small")
    untertitel.transkribieren(tmp_path / "a.mp4")
    untertitel.transkribieren(tmp_path / "a.mp4")
    assert geladen == ["medium", "small"]


def test_begriffe_aus_yaml(tmp_path):
    from clips.untertitel import begriffe
    p = tmp_path / "s.yml"
    p.write_text("whisper_begriffe:\n  - Chef Strobl\n  - ''\n  - Trymacs\n", encoding="utf-8")
    assert begriffe(p) == ["Chef Strobl", "Trymacs"]
    assert begriffe(tmp_path / "fehlt.yml") == []


def test_echte_config_hat_begriffe():
    from clips.untertitel import begriffe
    assert "Chef Strobl" in begriffe()


def test_einblenden_schalter(tmp_path):
    from clips.untertitel import einblenden
    p = tmp_path / "s.yml"
    p.write_text("untertitel_einblenden: true\n", encoding="utf-8")
    assert einblenden(p) is True
    p.write_text("archiv_pro_tag: 3\n", encoding="utf-8")
    assert einblenden(p) is False
    assert einblenden() is False  # echte streamers.yml: aus

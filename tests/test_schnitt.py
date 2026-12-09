import re
import shutil
import subprocess
from pathlib import Path

import pytest

from clips.gesicht import Box
from clips.schnitt import (
    filtergraph,
    filtergraph_layout,
    passende_groesse,
    rendern,
    titel_zeilen,
)
from clips.untertitel import Wort, ass_text

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def ffmpeg_pfad():
    pfad = shutil.which("ffmpeg")
    if pfad:
        return pfad
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return None


def info(ffmpeg, datei):
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(datei)], capture_output=True, text=True)
    return r.stderr


def quelle_erzeugen(ffmpeg, ziel, mit_ton):
    cmd = [ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=30"]
    if mit_ton:
        cmd += ["-f", "lavfi", "-i", "sine"]
    cmd += ["-t", "3", "-pix_fmt", "yuv420p", str(ziel)]
    subprocess.run(cmd, check=True, capture_output=True)


def test_titel_umbruch():
    assert titel_zeilen("Trymacs rastet komplett aus wegen Eli") == [
        "Trymacs rastet",
        "komplett aus wegen Eli",
    ]
    lang = titel_zeilen("Das ist ein sehr langer Titel der niemals auf zwei Zeilen passt " * 3)
    assert len(lang) == 2
    assert lang[1].endswith("…")
    assert len(lang[1]) <= 22


def test_filter_ohne_untertitel(tmp_path):
    g = filtergraph(["A"], None, FONTS, tmp_path)
    assert "boxblur" in g
    assert "subtitles" not in g


def test_filter_ohne_titel(tmp_path):
    g = filtergraph([], tmp_path / "x.ass", FONTS, tmp_path)
    assert "drawtext" not in g
    assert "subtitles=" in g
    assert g.endswith("[out]")


def test_filter_mit_untertitel(tmp_path):
    g = filtergraph(["A", "B"], tmp_path / "x.ass", FONTS, tmp_path)
    assert "subtitles=" in g
    assert g.count("drawtext") == 2


@pytest.mark.skipif(ffmpeg_pfad() is None, reason="kein ffmpeg")
def test_rendern_echt(tmp_path):
    ff = ffmpeg_pfad()
    quelle = tmp_path / "q.mp4"
    quelle_erzeugen(ff, quelle, True)
    ass = tmp_path / "u.ass"
    ass.write_text(ass_text([Wort("hallo", 0.0, 0.5), Wort("Welt", 0.5, 1.0)]), encoding="utf-8")
    ziel = tmp_path / "out.mp4"
    rendern(quelle, ziel, "Trymacs rastet komplett aus wegen Eli: Übel", ass, ff)
    assert ziel.exists()
    text = info(ff, ziel)
    assert re.search(r"Video:.*\b1080x1920\b", text)
    assert "Audio:" in text


@pytest.mark.skipif(ffmpeg_pfad() is None, reason="kein ffmpeg")
def test_rendern_ohne_ton(tmp_path):
    ff = ffmpeg_pfad()
    quelle = tmp_path / "q.mp4"
    quelle_erzeugen(ff, quelle, False)
    ziel = tmp_path / "out.mp4"
    rendern(quelle, ziel, "Nur Bild", None, ff)
    text = info(ff, ziel)
    assert re.search(r"Video:.*\b1080x1920\b", text)
    assert "Audio:" not in text


def test_titel_grossbuchstaben_passt():
    from PIL import ImageFont

    zeile, groesse = passende_groesse("W" * 22, FONTS)
    assert groesse < 78
    breite = ImageFont.truetype(str(FONTS / "Montserrat-ExtraBold.ttf"), groesse).getlength(zeile)
    assert breite <= 1000


def test_zu_breit_wird_gekuerzt():
    from PIL import ImageFont

    zeile, groesse = passende_groesse("W" * 60, FONTS)
    assert groesse == 48 and zeile.endswith("…")
    assert ImageFont.truetype(str(FONTS / "Montserrat-ExtraBold.ttf"), 48).getlength(zeile) <= 1000


def test_erstes_wort_zu_lang():
    z = titel_zeilen("Supercalifragilisticexpialigetisch kurz")
    assert z[0].endswith("…") and len(z[0]) <= 22
    assert titel_zeilen("Superlangeswortohnejedeleerstelle")[0].endswith("…")


def test_emoji_wird_entfernt():
    assert titel_zeilen("Das 😂 ist Übel ß") == ["Das ist Übel ß"]


def test_filter_enthaelt_expansion_none(tmp_path):
    assert "expansion=none" in filtergraph(["A"], None, FONTS, tmp_path)


def _fake_ffmpeg(groessen, aufrufe):
    def fake(cmd, **kw):
        aufrufe.append(cmd)
        Path(cmd[-1]).write_bytes(b"x" * groessen[min(len(aufrufe), len(groessen)) - 1])
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    return fake


def test_befehl_begrenzt_bitrate(tmp_path, monkeypatch):
    aufrufe = []
    monkeypatch.setattr("clips.schnitt.subprocess.run", _fake_ffmpeg([10], aufrufe))
    rendern(tmp_path / "q.mp4", tmp_path / "o.mp4", "Titel", None)
    cmd = aufrufe[0]
    assert cmd[cmd.index("-maxrate") + 1] == "6M"
    assert cmd[cmd.index("-bufsize") + 1] == "12M"
    assert cmd[cmd.index("-crf") + 1] == "21"
    assert len(aufrufe) == 1


def test_zu_gross_einmal_mit_crf_26_neu(tmp_path, monkeypatch):
    aufrufe = []
    monkeypatch.setattr("clips.schnitt.MAX_BYTES", 100)
    monkeypatch.setattr("clips.schnitt.subprocess.run", _fake_ffmpeg([500, 50], aufrufe))
    rendern(tmp_path / "q.mp4", tmp_path / "o.mp4", "Titel", None)
    assert len(aufrufe) == 2
    assert aufrufe[1][aufrufe[1].index("-crf") + 1] == "26"


def test_immer_zu_gross_fehler(tmp_path, monkeypatch):
    aufrufe = []
    monkeypatch.setattr("clips.schnitt.MAX_BYTES", 100)
    monkeypatch.setattr("clips.schnitt.subprocess.run", _fake_ffmpeg([500, 400], aufrufe))
    with pytest.raises(RuntimeError, match="64 MB"):
        rendern(tmp_path / "q.mp4", tmp_path / "o.mp4", "Titel", None)
    assert len(aufrufe) == 2


def test_layout_graph_facecam(tmp_path):
    gr = filtergraph_layout(
        "facecam", [Box(1500, 600, 480, 426), Box(400, 190, 1080, 960)],
        ["Trymacs Feinschmecker"], None, FONTS, tmp_path,
    )
    assert "vstack" in gr and "crop=480:426:1500:600" in gr and gr.endswith("[out]")
    assert "textfile=" in gr and "expansion=none" in gr


def test_layout_graph_eine_ohne_titel(tmp_path):
    gr = filtergraph_layout("eine", [Box(600, 0, 608, 1080)], [], None, FONTS, tmp_path)
    assert "scale=1080:1920" in gr and "drawtext" not in gr


def test_layout_graph_breit_ueberschrift_oberhalb(tmp_path):
    gr = filtergraph_layout("breit", [], ["Kroko Grund"], None, FONTS, tmp_path)
    assert "boxblur" in gr and "drawtext" in gr


def test_layout_graph_mit_untertitel(tmp_path):
    gr = filtergraph_layout("eine", [Box(600, 0, 608, 1080)], ["A"], tmp_path / "x.ass", FONTS, tmp_path)
    assert gr.index("drawtext") < gr.index("subtitles=") and gr.endswith("[out]")


def _block(art, zeilen, tmp_path, meiden=None):
    """Obere und untere Kante des Ueberschriftblocks aus den drawtext-Stufen."""
    from clips.schnitt import ZEILENABSTAND, _ueberschrift_drawtexts

    stufen = _ueberschrift_drawtexts(art, zeilen, FONTS, tmp_path, meiden)
    ys = [int(re.search(r":y=(-?\d+)$", st).group(1)) for st in stufen]
    gr = [int(re.search(r"fontsize=(\d+)", st).group(1)) for st in stufen]
    oben = ys[0] - (gr[0] * ZEILENABSTAND - gr[0]) / 2
    return oben, oben + sum(g * ZEILENABSTAND for g in gr)


def test_ueberschrift_ohne_meiden_um_960(tmp_path):
    oben, unten = _block("eine", ["Kroko Grund"], tmp_path)
    assert abs((oben + unten) / 2 - 960) <= 1
    oben, unten = _block("eine", ["Kroko Grund"], tmp_path, [(100, 400)])
    assert abs((oben + unten) / 2 - 960) <= 1


def test_ueberschrift_breit_unterkante_630(tmp_path):
    _, unten = _block("breit", ["Kroko Grund"], tmp_path, [(800, 1100)])
    assert abs(unten - 630) <= 1


def test_ueberschrift_unter_gesicht(tmp_path):
    oben, unten = _block("eine", ["Kroko Grund"], tmp_path, [(700, 1000)])
    assert abs(oben - 1040) <= 1 and unten <= 1450


def test_ueberschrift_ueber_gesicht_wenn_unten_kein_platz(tmp_path):
    oben, unten = _block("eine", ["Kroko Grund"], tmp_path, [(800, 1380)])
    assert abs(unten - (800 - 40)) <= 1 and oben >= 250


def test_ueberschrift_groessere_luecke_begrenzt(tmp_path):
    # Gesicht fast ueber die ganze Zone: Block bleibt innerhalb 250 bis 1450
    oben, unten = _block("eine", ["Kroko Grund"], tmp_path, [(300, 1300)])
    assert oben >= 250 - 1 and unten <= 1450 + 1


def test_layout_graph_reicht_meiden_durch(tmp_path):
    gr = filtergraph_layout("eine", [Box(600, 0, 608, 1080)], ["Kroko Grund"], None, FONTS,
                            tmp_path, [(700, 1000)])
    y = int(re.search(r":y=(\d+)", gr).group(1))
    assert y >= 1040


@pytest.mark.skipif(ffmpeg_pfad() is None, reason="kein ffmpeg")
def test_layout_render_echt(tmp_path):
    ff = ffmpeg_pfad()
    quelle = tmp_path / "q.mp4"
    quelle_erzeugen(ff, quelle, True)
    ziel = tmp_path / "out.mp4"
    rendern(quelle, ziel, None, None, ffmpeg=ff, art="zwei",
            ausschnitte=[Box(100, 100, 540, 480), Box(1200, 100, 540, 480)],
            ueberschrift="Stilles Hallo")
    assert re.search(r"Video:.*\b1080x1920\b", info(ff, ziel))


@pytest.mark.skipif(ffmpeg_pfad() is None, reason="kein ffmpeg")
def test_layout_render_sonderzeichen(tmp_path):
    ff = ffmpeg_pfad()
    quelle = tmp_path / "q.mp4"
    quelle_erzeugen(ff, quelle, False)
    ziel = tmp_path / "out.mp4"
    rendern(quelle, ziel, None, None, ffmpeg=ff, art="eine",
            ausschnitte=[Box(656, 0, 608, 1080)], ueberschrift="Max' Plan: 100% 😂 Übel")
    assert ziel.exists()


@pytest.mark.skipif(ffmpeg_pfad() is None, reason="kein ffmpeg")
def test_layout_render_breit_mit_ueberschrift(tmp_path):
    ff = ffmpeg_pfad()
    quelle = tmp_path / "q.mp4"
    quelle_erzeugen(ff, quelle, False)
    ziel = tmp_path / "out.mp4"
    rendern(quelle, ziel, None, None, ffmpeg=ff, ueberschrift="Kroko Grund")
    assert re.search(r"Video:.*\b1080x1920\b", info(ff, ziel))


def test_rendern_start_setzt_ss_vor_eingang(monkeypatch, tmp_path):
    aufrufe = []
    monkeypatch.setattr("clips.schnitt.subprocess.run", _fake_ffmpeg([10], aufrufe))
    rendern(tmp_path / "q.mp4", tmp_path / "o.mp4", None, None, start=7.5)
    cmd = aufrufe[0]
    i = cmd.index("-ss")
    assert cmd[i:i + 4] == ["-ss", "7.500", "-i", str(tmp_path / "q.mp4")]


def test_rendern_ohne_start_kein_ss(monkeypatch, tmp_path):
    aufrufe = []
    monkeypatch.setattr("clips.schnitt.subprocess.run", _fake_ffmpeg([10], aufrufe))
    rendern(tmp_path / "q.mp4", tmp_path / "o.mp4", None, None)
    assert "-ss" not in aufrufe[0]

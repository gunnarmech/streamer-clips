"""Ranking-Render: fuenf Teile (Platz 5 bis 1) mit Titel und wachsender Liste zu einem Video."""

import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from clips.schnitt import (
    CRF,
    CRF_KLEIN,
    MAX_BYTES,
    SCHRIFTDATEI,
    _ffmpeg_befehl,
    _lauf,
    _lesbar,
    _pfad,
)
from clips.untertitel import Wort, ass_text, einblenden
from clips.gesicht import Box

# Kopfband oben: Titel und wachsende Liste. Darunter liegt der Clipbereich 1080x1440.
KOPF = 480
CLIP_HOEHE = 1920 - KOPF
HALB_HOEHE = CLIP_HOEHE // 2
LISTE_ZEILE = 66
LISTE_GROESSE = 40
# y der untersten Zeile (Platz 5); fuenf Zeilen samt Rand bleiben ganz im Kopfband
LISTE_UNTEN = KOPF - LISTE_GROESSE - 12
TITEL_Y = 24
TITEL_GROESSE = 60
LISTE_X = 40
# Mitte des Clipbereichs
UNTERTITEL_Y = KOPF + CLIP_HOEHE // 2


@dataclass
class Teil:
    platz: int
    quelle: Path
    start: float
    ende: float
    kurztitel: str
    art: str
    ausschnitte: list[Box]
    woerter: list[Wort]


def dateidauer(pfad: Path) -> float:
    """Echte Dauer einer Videodatei in Sekunden (PyAV)."""
    import av

    with av.open(str(pfad)) as container:
        return float(container.duration) / av.time_base


def kurztitel_saeubern(text: str, max_zeichen: int = 32) -> str:
    ohne_steuer = "".join(
        " " if c.isspace() else c for c in text if c.isspace() or unicodedata.category(c) != "Cc"
    )
    sauber = _lesbar(ohne_steuer)
    if not sauber:
        return "Moment"
    if len(sauber) > max_zeichen:
        sauber = sauber[: max_zeichen - 1].rstrip() + "…"
    return sauber


def listen_zeilen(teile: list[Teil], aktueller_platz: int) -> list[tuple[int, str]]:
    """Zeilen fuer die Plaetze 5 bis aktueller_platz; Platz 5 unten, die Liste waechst nach oben."""
    nach_platz = {t.platz: t for t in teile}
    return [
        (LISTE_UNTEN - (5 - p) * LISTE_ZEILE, f"{p}. {nach_platz[p].kurztitel}")
        for p in range(5, aktueller_platz - 1, -1)
    ]


def titel_groesse(titel: str, fonts_dir: Path, max_breite: int = 1000) -> int:
    """Groesste Titelgroesse bis TITEL_GROESSE, bei der die Zeile samt Rand in max_breite passt
    (je Seite mindestens 40 px Abstand zum Bildrand)."""
    from PIL import ImageFont

    schrift = str(fonts_dir / SCHRIFTDATEI)
    rand = 2 * 4
    for groesse in range(TITEL_GROESSE, 19, -1):
        if ImageFont.truetype(schrift, groesse).getlength(titel) + rand <= max_breite:
            return groesse
    return 20


def _text(datei: Path, inhalt: str) -> Path:
    datei.write_text(inhalt, encoding="utf-8")
    return datei


def _crop(eingang: str, k: Box, breite: int, hoehe: int, ausgang: str) -> str:
    return f"{eingang}crop={k.w}:{k.h}:{k.x}:{k.y},scale={breite}:{hoehe},setsar=1{ausgang}"


def segment_filter(
    teil: Teil,
    titel: str,
    zeilen: list[tuple[int, str]],
    ass_pfad: Path | None,
    fonts_dir: Path,
    textdir: Path,
) -> str:
    schrift = _pfad(fonts_dir / SCHRIFTDATEI)
    # Die Zeit im Filter beginnt mit -ss bei 0, setpts haelt Bild und Untertitel in Gleichlauf
    stufen = [
        "[0:v]setpts=PTS-STARTPTS,split[a][b]",
        "[a]scale=-2:1920,crop=1080:1920,boxblur=40:3,eq=brightness=-0.08[bg]",
    ]
    boxen = teil.ausschnitte
    if teil.art in ("facecam", "zwei") and len(boxen) == 2:
        stufen[0] = "[0:v]setpts=PTS-STARTPTS,split=3[a][b1][b2]"
        stufen += [_crop(f"[b{i + 1}]", k, 1080, HALB_HOEHE, f"[h{i}]") for i, k in enumerate(boxen)]
        stufen.append("[h0][h1]vstack[fg]")
        versatz = f"0:{KOPF}"
    elif teil.art == "eine" and len(boxen) == 1:
        stufen.append(_crop("[b]", boxen[0], 1080, CLIP_HOEHE, "[fg]"))
        versatz = f"0:{KOPF}"
    else:
        stufen.append("[b]scale=1080:-2[fg]")
        versatz = f"0:{KOPF}+({CLIP_HOEHE}-h)/2"
    texte = [
        f"drawtext=fontfile={schrift}:textfile={_pfad(_text(textdir / 'titel.txt', titel))}"
        f":fontsize={titel_groesse(titel, fonts_dir)}:expansion=none:fontcolor=yellow:borderw=4:bordercolor=black"
        f":x=(w-text_w)/2:y={TITEL_Y}"
    ]
    for i, (zy, zeile) in enumerate(zeilen):
        datei = _text(textdir / f"liste{i}.txt", zeile)
        texte.append(
            f"drawtext=fontfile={schrift}:textfile={_pfad(datei)}:fontsize={LISTE_GROESSE}"
            f":expansion=none:fontcolor=white:borderw=4:bordercolor=black:x={LISTE_X}:y={zy}"
        )
    if ass_pfad is not None:
        texte.append(f"subtitles={_pfad(ass_pfad)}:fontsdir={_pfad(fonts_dir)}")
    stufen.append(f"[bg][fg]overlay={versatz}," + ",".join(texte) + "[out]")
    return ";".join(stufen)


def segment_ass(teil: Teil, textdir: Path) -> Path | None:
    """ASS-Datei der Untertitel; Zeiten relativ zum Teilbeginn (versatz=teil.start)."""
    ass = ass_text(teil.woerter, y_mitte=UNTERTITEL_Y, versatz=teil.start)
    return _text(textdir / "u.ass", ass) if ass else None


def _segment_befehl(ffmpeg: str, teil: Teil, graph: str, ziel: Path, crf: int) -> list[str]:
    cmd = _ffmpeg_befehl(ffmpeg, teil.quelle, graph, ziel, crf)
    cmd[2:2] = ["-ss", f"{teil.start:.3f}", "-to", f"{teil.ende:.3f}"]
    return cmd


def _teile_rendern(
    teile: list[Teil], titel: str, ffmpeg: str, fonts_dir: Path, tmp: Path, crf: int
) -> list[Path]:
    dateien = []
    for teil in teile:
        textdir = tmp / f"p{teil.platz}"
        textdir.mkdir(exist_ok=True)
        ass_pfad = segment_ass(teil, textdir) if einblenden() else None
        graph = segment_filter(
            teil, titel, listen_zeilen(teile, teil.platz), ass_pfad, fonts_dir, textdir
        )
        ziel = tmp / f"teil{teil.platz}-{crf}.mp4"
        _lauf(_segment_befehl(ffmpeg, teil, graph, ziel, crf))
        dateien.append(ziel)
    return dateien


def _zusammenfuegen(dateien: list[Path], liste: Path, ziel: Path, ffmpeg: str) -> None:
    liste.write_text(
        "".join(f"file '{str(d).replace(chr(92), '/')}'\n" for d in dateien), encoding="utf-8"
    )
    _lauf([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(liste), "-c", "copy",
           "-movflags", "+faststart", str(ziel)])


def rendern_ranking(teile: list[Teil], titel: str, ziel: Path, ffmpeg: str = "ffmpeg") -> float:
    """Rendert die Teile in Reihenfolge 5 bis 1 und fuegt sie ohne Neukodierung zusammen.
    Gibt die gemessene Dauer des fertigen Videos zurueck.
    Ist das Ergebnis ueber MAX_BYTES, wird einmal mit CRF_KLEIN neu gerendert."""
    fonts_dir = Path(__file__).resolve().parent.parent / "assets" / "fonts"
    geordnet = sorted(teile, key=lambda t: -t.platz)
    with tempfile.TemporaryDirectory(prefix="ranking-") as tmp_name:
        tmp = Path(tmp_name)
        for crf in (CRF, CRF_KLEIN):
            dateien = _teile_rendern(geordnet, titel, ffmpeg, fonts_dir, tmp, crf)
            _zusammenfuegen(dateien, tmp / f"liste{crf}.txt", Path(ziel), ffmpeg)
            if Path(ziel).stat().st_size <= MAX_BYTES:
                break
    if Path(ziel).stat().st_size > MAX_BYTES:
        raise RuntimeError("Ranking ist auch bei hoeherer Kompression ueber 64 MB")
    # Gemessen am fertigen Video: -to hinter dem Dateiende und Rundung weichen von den Sollzeiten ab.
    return dateidauer(Path(ziel))

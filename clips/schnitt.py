"""Schnitt nach Vorlage: 9:16 mit unscharfem Hintergrund, optional Titel, Untertitel."""

import subprocess
import tempfile
from pathlib import Path

SCHRIFTDATEI = "Montserrat-ExtraBold.ttf"
TITEL_Y = (150, 245)
MAX_GROESSE = 78
MIN_GROESSE = 48
MAX_BYTES = 64 * 1024 * 1024
CRF = 21
CRF_KLEIN = 26


def _lesbar(text: str) -> str:
    """Entfernt Zeichen, die Montserrat nicht darstellt (Emojis u.a.); Umlaute und ß bleiben."""
    ok = [
        c
        for c in text
        if c.isspace() or ord(c) < 0x250 or 0x2010 <= ord(c) <= 0x203A or c == "€"
    ]
    return " ".join("".join(ok).split())


def _kuerzen(text: str, grenze: int) -> str:
    return text if len(text) <= grenze else text[: grenze - 1].rstrip() + "…"


def titel_zeilen(text: str, max_zeichen: int = 22) -> list[str]:
    woerter = _lesbar(text).split()
    zeilen: list[str] = []
    aktuell = ""
    for i, wort in enumerate(woerter):
        kandidat = f"{aktuell} {wort}".strip()
        if len(kandidat) <= max_zeichen or not aktuell:
            aktuell = kandidat
            continue
        zeilen.append(aktuell)
        rest = " ".join(woerter[i:])
        return [_kuerzen(zeilen[0], max_zeichen), _kuerzen(rest, max_zeichen)]
    if aktuell:
        zeilen.append(_kuerzen(aktuell, max_zeichen))
    return zeilen


def passende_groesse(
    zeile: str, fonts_dir: Path, max_breite: int = 1000
) -> tuple[str, int]:
    """Groesste Schriftgroesse (48 bis 78), bei der die Zeile hoechstens max_breite breit ist.

    Passt sie auch bei 48 nicht, wird mit "…" gekuerzt, bis sie passt.
    """
    from PIL import ImageFont

    schrift = str(fonts_dir / SCHRIFTDATEI)
    for groesse in range(MAX_GROESSE, MIN_GROESSE - 1, -1):
        if ImageFont.truetype(schrift, groesse).getlength(zeile) <= max_breite:
            return zeile, groesse
    font = ImageFont.truetype(schrift, MIN_GROESSE)
    while len(zeile) > 1 and font.getlength(zeile) > max_breite:
        zeile = zeile[:-2].rstrip() + "…" if zeile.endswith("…") else zeile[:-1].rstrip() + "…"
    return zeile, MIN_GROESSE


def _pfad(pfad: Path) -> str:
    """Pfad als Filteroption: Schraegstriche, Doppelpunkt escaped, in Hochkommas."""
    s = str(pfad).replace("\\", "/").replace(":", "\\:").replace("'", "'\\\\\\''")
    return f"'{s}'"


def filtergraph(
    zeilen: list[str],
    ass_pfad: Path | None,
    fonts_dir: Path,
    textdir: Path | None = None,
) -> str:
    if textdir is None:
        textdir = Path(tempfile.mkdtemp(prefix="schnitt-"))
    stufen = [
        "[0:v]split[a][b]",
        "[a]scale=-2:1920,crop=1080:1920,boxblur=40:3,eq=brightness=-0.08[bg]",
        "[b]scale=1080:-2[fg]",
        "[bg][fg]overlay=(W-w)/2:(H-h)/2",
    ]
    schrift = _pfad(fonts_dir / SCHRIFTDATEI)
    drawtexts = []
    for i, zeile in enumerate(zeilen[: len(TITEL_Y)]):
        zeile, groesse = passende_groesse(zeile, fonts_dir)
        datei = textdir / f"titel{i}.txt"
        datei.write_text(zeile, encoding="utf-8")
        drawtexts.append(
            f"drawtext=fontfile={schrift}:textfile={_pfad(datei)}:fontsize={groesse}"
            f":expansion=none:fontcolor=white:borderw=6:bordercolor=black"
            f":x=(w-text_w)/2:y={TITEL_Y[i]}"
        )
    if ass_pfad is not None:
        drawtexts.append(f"subtitles={_pfad(ass_pfad)}:fontsdir={_pfad(fonts_dir)}")
    if drawtexts:
        stufen[3] += "," + ",".join(drawtexts)
    stufen[3] += "[out]"
    return ";".join(stufen)


def _ffmpeg_befehl(ffmpeg: str, quelle: Path, graph: str, ziel: Path, crf: int) -> list[str]:
    return [
        ffmpeg, "-y", "-i", str(quelle),
        "-filter_complex", graph,
        "-map", "[out]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
        "-maxrate", "6M", "-bufsize", "12M",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", "-r", "30",
        str(ziel),
    ]


def _lauf(cmd: list[str]) -> None:
    ergebnis = subprocess.run(cmd, capture_output=True, text=True)
    if ergebnis.returncode != 0:
        raise RuntimeError(f"ffmpeg fehlgeschlagen: {ergebnis.stderr[-800:]}")


def rendern(
    quelle: Path,
    ziel: Path,
    titel: str | None,
    ass_pfad: Path | None,
    ffmpeg: str = "ffmpeg",
) -> None:
    """Rendert unter MAX_BYTES; ist das Ergebnis zu gross, einmal mit crf 26 neu.
    Ohne titel (None oder leer) kommt kein Titel ins Bild."""
    fonts_dir = Path(__file__).resolve().parent.parent / "assets" / "fonts"
    with tempfile.TemporaryDirectory(prefix="schnitt-") as tmp:
        graph = filtergraph(titel_zeilen(titel) if titel else [], ass_pfad, fonts_dir, Path(tmp))
        _lauf(_ffmpeg_befehl(ffmpeg, quelle, graph, ziel, CRF))
        if Path(ziel).stat().st_size > MAX_BYTES:
            _lauf(_ffmpeg_befehl(ffmpeg, quelle, graph, ziel, CRF_KLEIN))
    if Path(ziel).stat().st_size > MAX_BYTES:
        raise RuntimeError("Clip ist auch bei hoeherer Kompression ueber 64 MB")

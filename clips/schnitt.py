"""Schnitt nach Vorlage: 9:16 mit unscharfem Hintergrund, optional Titel, Untertitel."""

import subprocess
import tempfile
from pathlib import Path

from clips.gesicht import Box

SCHRIFTDATEI = "Montserrat-ExtraBold.ttf"
TITEL_Y = (150, 245)
MAX_GROESSE = 78
MIN_GROESSE = 48
MAX_BYTES = 64 * 1024 * 1024
CRF = 21
CRF_KLEIN = 26
UEBERSCHRIFT_MITTE = 960
UEBERSCHRIFT_BREIT_UNTEN = 630
ZEILENABSTAND = 1.15
UEBERSCHRIFT_ABSTAND = 40
UEBERSCHRIFT_GRENZEN = (250, 1450)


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


def _ffmpeg_befehl(
    ffmpeg: str, quelle: Path, graph: str, ziel: Path, crf: int, start: float = 0.0
) -> list[str]:
    vorlauf = ["-ss", f"{start:.3f}"] if start > 0 else []
    return [
        ffmpeg, "-y", *vorlauf, "-i", str(quelle),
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


def _oben_ohne_gesicht(gesamt: float, meiden: list[tuple[int, int]]) -> float:
    """Obere Blockkante: um UEBERSCHRIFT_MITTE, wenn der Block mit Abstand keinen Bereich
    schneidet; sonst unter, dann ueber dem Gesicht, sonst in der groesseren Luecke."""
    abstand = UEBERSCHRIFT_ABSTAND
    grenze_oben, grenze_unten = UEBERSCHRIFT_GRENZEN

    def treffer(oben: float) -> list[tuple[int, int]]:
        return [b for b in meiden if oben - abstand < b[1] and oben + gesamt + abstand > b[0]]

    mitte = UEBERSCHRIFT_MITTE - gesamt / 2
    hindernisse = treffer(mitte)
    if not hindernisse:
        return mitte
    y0 = min(b[0] for b in hindernisse)
    y1 = max(b[1] for b in hindernisse)
    unter = y1 + abstand
    if unter + gesamt <= grenze_unten and not treffer(unter):
        return unter
    ueber = y0 - abstand - gesamt
    if ueber >= grenze_oben and not treffer(ueber):
        return ueber
    luecke_unten = grenze_unten - unter
    luecke_oben = (y0 - abstand) - grenze_oben
    if luecke_unten >= luecke_oben:
        return min(unter, grenze_unten - gesamt)
    return max(ueber, grenze_oben)


def _ueberschrift_drawtexts(
    art: str, zeilen: list[str], fonts_dir: Path, textdir: Path,
    meiden: list[tuple[int, int]] | None = None,
) -> list[str]:
    """Drawtext-Stufen der Ueberschrift; Block um UEBERSCHRIFT_MITTE zentriert (weicht den
    y-Bereichen in meiden aus), bei breit mit Unterkante bei UEBERSCHRIFT_BREIT_UNTEN."""
    if not zeilen:
        return []
    angepasst = [passende_groesse(z, fonts_dir) for z in zeilen]
    hoehen = [g * ZEILENABSTAND for _, g in angepasst]
    gesamt = sum(hoehen)
    if art == "breit":
        oben = UEBERSCHRIFT_BREIT_UNTEN - gesamt
    else:
        oben = _oben_ohne_gesicht(gesamt, meiden or [])
    schrift = _pfad(fonts_dir / SCHRIFTDATEI)
    stufen = []
    for i, ((zeile, groesse), hoehe) in enumerate(zip(angepasst, hoehen)):
        datei = textdir / f"ueberschrift{i}.txt"
        datei.write_text(zeile, encoding="utf-8")
        y = round(oben + (hoehe - groesse) / 2)
        stufen.append(
            f"drawtext=fontfile={schrift}:textfile={_pfad(datei)}:fontsize={groesse}"
            f":expansion=none:fontcolor=white:borderw=6:bordercolor=black"
            f":x=(w-text_w)/2:y={y}"
        )
        oben += hoehe
    return stufen


def filtergraph_layout(
    art: str,
    ausschnitte: list[Box],
    zeilen: list[str],
    ass_pfad: Path | None,
    fonts_dir: Path,
    textdir: Path,
    meiden: list[tuple[int, int]] | None = None,
) -> str:
    """Filtergraph je Layout (Ausgabe [out]); breit ist der unscharfe Hintergrund."""
    if art in ("facecam", "zwei"):
        o, u = ausschnitte
        kern = (
            "[0:v]split=2[a][b];"
            f"[a]crop={o.w}:{o.h}:{o.x}:{o.y},scale=1080:960,setsar=1[oben];"
            f"[b]crop={u.w}:{u.h}:{u.x}:{u.y},scale=1080:960,setsar=1[unten];"
            "[oben][unten]vstack"
        )
    elif art == "eine":
        k = ausschnitte[0]
        kern = f"[0:v]crop={k.w}:{k.h}:{k.x}:{k.y},scale=1080:1920,setsar=1"
    elif art == "breit":
        kern = (
            "[0:v]split[a][b];"
            "[a]scale=-2:1920,crop=1080:1920,boxblur=40:3,eq=brightness=-0.08[bg];"
            "[b]scale=1080:-2[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2"
        )
    else:
        raise ValueError(f"unbekannte Art: {art}")
    stufen = _ueberschrift_drawtexts(art, zeilen, fonts_dir, textdir, meiden)
    if ass_pfad is not None:
        stufen.append(f"subtitles={_pfad(ass_pfad)}:fontsdir={_pfad(fonts_dir)}")
    if stufen:
        kern += "," + ",".join(stufen)
    return kern + "[out]"


def rendern(
    quelle: Path,
    ziel: Path,
    titel: str | None,
    ass_pfad: Path | None,
    ffmpeg: str = "ffmpeg",
    art: str = "breit",
    ausschnitte: list[Box] | None = None,
    ueberschrift: str | None = None,
    meiden: list[tuple[int, int]] | None = None,
    start: float = 0.0,
) -> None:
    """Rendert unter MAX_BYTES; ist das Ergebnis zu gross, einmal mit crf 26 neu.
    Mit start (Sekunden) beginnt das Video dort, das Ende bleibt (-ss vor dem Eingang).
    Ohne titel (None oder leer) kommt kein Titel ins Bild. Mit ueberschrift oder
    einem anderen art als "breit" wird der Layout-Graph benutzt."""
    fonts_dir = Path(__file__).resolve().parent.parent / "assets" / "fonts"
    with tempfile.TemporaryDirectory(prefix="schnitt-") as tmp:
        if ueberschrift is not None or art != "breit":
            zeilen = titel_zeilen(ueberschrift) if ueberschrift else []
            graph = filtergraph_layout(
                art, ausschnitte or [], zeilen, ass_pfad, fonts_dir, Path(tmp), meiden
            )
        else:
            graph = filtergraph(
                titel_zeilen(titel) if titel else [], ass_pfad, fonts_dir, Path(tmp)
            )
        _lauf(_ffmpeg_befehl(ffmpeg, quelle, graph, ziel, CRF, start))
        if Path(ziel).stat().st_size > MAX_BYTES:
            _lauf(_ffmpeg_befehl(ffmpeg, quelle, graph, ziel, CRF_KLEIN, start))
    if Path(ziel).stat().st_size > MAX_BYTES:
        raise RuntimeError("Clip ist auch bei hoeherer Kompression ueber 64 MB")

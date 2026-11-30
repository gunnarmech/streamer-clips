"""Schnitt nach Vorlage: 9:16 mit unscharfem Hintergrund, Titel und Untertiteln."""

import subprocess
import tempfile
from pathlib import Path

SCHRIFTDATEI = "Montserrat-ExtraBold.ttf"
TITEL_Y = (150, 245)


def titel_zeilen(text: str, max_zeichen: int = 22) -> list[str]:
    zeilen: list[str] = []
    aktuell = ""
    woerter = text.split()
    for i, wort in enumerate(woerter):
        kandidat = f"{aktuell} {wort}".strip()
        if len(kandidat) <= max_zeichen or not aktuell:
            aktuell = kandidat
            continue
        zeilen.append(aktuell)
        aktuell = wort
        if len(zeilen) == 1:
            rest = " ".join(woerter[i:])
            if len(rest) <= max_zeichen:
                return [zeilen[0], rest]
            return [zeilen[0], rest[: max_zeichen - 1].rstrip() + "…"]
    if aktuell:
        zeilen.append(aktuell)
    return [z if len(z) <= max_zeichen else z[: max_zeichen - 1] + "…" for z in zeilen]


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
        datei = textdir / f"titel{i}.txt"
        datei.write_text(zeile, encoding="utf-8")
        drawtexts.append(
            f"drawtext=fontfile={schrift}:textfile={_pfad(datei)}:fontsize=78"
            f":fontcolor=white:borderw=6:bordercolor=black"
            f":x=(w-text_w)/2:y={TITEL_Y[i]}"
        )
    nachlauf = drawtexts
    if ass_pfad is not None:
        nachlauf.append(f"subtitles={_pfad(ass_pfad)}:fontsdir={_pfad(fonts_dir)}")
    if nachlauf:
        stufen[3] += "," + ",".join(nachlauf)
    stufen[3] += "[out]"
    return ";".join(stufen)


def rendern(
    quelle: Path,
    ziel: Path,
    titel: str,
    ass_pfad: Path | None,
    ffmpeg: str = "ffmpeg",
) -> None:
    fonts_dir = Path(__file__).resolve().parent.parent / "assets" / "fonts"
    with tempfile.TemporaryDirectory(prefix="schnitt-") as tmp:
        graph = filtergraph(titel_zeilen(titel), ass_pfad, fonts_dir, Path(tmp))
        cmd = [
            ffmpeg, "-y", "-i", str(quelle),
            "-filter_complex", graph,
            "-map", "[out]", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", "-r", "30",
            str(ziel),
        ]
        ergebnis = subprocess.run(cmd, capture_output=True, text=True)
    if ergebnis.returncode != 0:
        raise RuntimeError(f"ffmpeg fehlgeschlagen: {ergebnis.stderr[-800:]}")

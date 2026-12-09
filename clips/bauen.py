"""Clip laden und zu einer fertigen Hochkant-MP4 bauen."""

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from clips import erkennung, layout as layout_modul
from clips.modell import Clip
from clips.schnitt import rendern
from clips.sprachmodell import ueberschrift as ueberschrift_modell, ueberschrift_rueckfall
from clips.untertitel import ass_text, einblenden, transkribieren

UNTERTITEL_Y = 1390


class DownloadFehler(RuntimeError):
    pass


def laden(clip: Clip, ordner: Path) -> Path:
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    ergebnis = subprocess.run(
        [
            sys.executable, "-m", "yt_dlp",
            "-f", "best[ext=mp4]/best",
            "--no-playlist", "--quiet", "--no-warnings",
            "-o", str(ordner / f"{clip.id}-roh.%(ext)s"),
            f"https://clips.twitch.tv/{clip.id}",
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if ergebnis.returncode != 0:
        raise DownloadFehler(
            f"Download von {clip.id} fehlgeschlagen: {ergebnis.stderr.strip()[-300:]}"
        )
    treffer = sorted(ordner.glob(f"{clip.id}-roh.*"))
    if not treffer:
        raise DownloadFehler(f"Download von {clip.id} lieferte keine Datei")
    return treffer[0]


@dataclass(frozen=True)
class Gebaut:
    pfad: Path
    layout: str
    ueberschrift: str | None


def bauen(
    clip: Clip, ordner: Path, name: str | None = None,
    modelle: list[str] | None = None, schluessel: str | None = None,
) -> Gebaut:
    ordner = Path(ordner)
    name = name or clip.broadcaster_login
    quelle = laden(clip, ordner)
    try:
        woerter = transkribieren(quelle)
    except Exception:
        woerter = []
    gruppen, breite, hoehe = erkennung.finden(quelle)
    einordnung = layout_modul.einordnen(gruppen, breite, hoehe)
    boxen = layout_modul.ausschnitte(einordnung, breite, hoehe)
    text = " ".join(w.text.strip() for w in woerter).strip()
    try:
        titelzeile = ueberschrift_modell(clip.title, text, name, modelle or [], schluessel)
    except Exception:
        titelzeile = ueberschrift_rueckfall(clip.title)
    ass = None
    # Unter dem Clipband (656 bis 1264) im unscharfen Rand, damit nichts verdeckt wird.
    ass_inhalt = ass_text(woerter, y_mitte=UNTERTITEL_Y) if einblenden() else None
    if ass_inhalt is not None:
        ass = ordner / f"{clip.id}.ass"
        ass.write_text(ass_inhalt, encoding="utf-8")
    ziel = ordner / f"{clip.id}.mp4"
    art = einordnung.art
    # Kein Twitch-Titel im Bild: Twitch-Titel sind oft nichtssagend ("o7").
    try:
        rendern(quelle, ziel, None, ass, art=art, ausschnitte=boxen, ueberschrift=titelzeile)
    except Exception:
        if art == "breit":
            raise
        art = "breit"
        rendern(quelle, ziel, None, ass, art="breit", ausschnitte=None, ueberschrift=titelzeile)
    return Gebaut(ziel, art, titelzeile)

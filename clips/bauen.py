"""Clip laden und zu einer fertigen Hochkant-MP4 bauen."""

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from clips import bild, erkennung, kern, layout as layout_modul, moment
from clips.modell import Clip
from clips.schnitt import rendern
from clips.sprachmodell import ueberschrift as ueberschrift_modell, ueberschrift_rueckfall
from clips.untertitel import Wort, ass_text, einblenden, transkribieren

UNTERTITEL_Y = 1390
EINZEL_FRIST_S = 120  # Obergrenze fuer den Modellaufruf der Momentbewertung je Einzelclip
MIN_SCHNITT_S = 1.5  # kuerzere Vorlaeufe werden nicht abgeschnitten
MIN_REST_S = 8.0  # so viel Clip muss nach dem Schnitt mindestens bleiben


def _melden(text: str, fehler: Exception) -> None:
    """Eine Zeile auf stderr, nur der Fehlertyp, nie Inhalte oder Schluessel."""
    print(f"{text}: {type(fehler).__name__}", file=sys.stderr)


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
    start: float = 0.0


def einzel_start(b: moment.Bewertung | None, woerter: list[Wort], dauer: float) -> float:
    """Sekunde, ab der ein Einzelclip beginnt: kontext_start, an den Beginn des gerade
    gesprochenen Worts gezogen. 0.0 (kein Schnitt), wenn der Schnitt unter MIN_SCHNITT_S laege
    oder weniger als MIN_REST_S Clip uebrig blieben."""
    if b is None:
        return 0.0
    start = b.kontext_start
    for w in woerter:
        if w.start <= start < w.ende:
            start = w.start
            break
    if start < MIN_SCHNITT_S or dauer - start < MIN_REST_S:
        return 0.0
    return start


def _einzel_start_ermitteln(
    clip: Clip, quelle: Path, woerter: list[Wort], name: str,
    modelle: list[str] | None, schluessel: str | None, bildmodelle: list[str] | None = None,
) -> float:
    """Momentbewertung fuer einen Clip, danach Bildpruefung (eigene Frist); jeder Fehler heisst:
    kein Schnitt bzw. das Textergebnis bleibt."""
    if not schluessel or not modelle:
        return 0.0
    try:
        laut = kern.lautheit(quelle)
        eintrag = {
            "id": clip.id, "titel": clip.title, "dauer": clip.duration, "woerter": woerter,
            "spitzen": kern.spitzen(laut, 0.0, clip.duration),
        }
        bewertungen = moment.bewerten(
            [eintrag], modelle, schluessel, frist_s=EINZEL_FRIST_S, name=name, nur_zeiten=True
        )
    except Exception as fehler:
        _melden("Momentbewertung fehlgeschlagen", fehler)
        return 0.0
    b = (bewertungen or {}).get(clip.id)
    if b is not None:
        b, _ = bild.verrechnen(
            eintrag, b, lambda: bild.standbilder(quelle, clip.duration), bildmodelle, schluessel
        )
    return einzel_start(b, woerter, clip.duration)


def bauen(
    clip: Clip, ordner: Path, name: str | None = None,
    modelle: list[str] | None = None, schluessel: str | None = None,
    bildmodelle: list[str] | None = None,
) -> Gebaut:
    ordner = Path(ordner)
    name = name or clip.broadcaster_login
    quelle = laden(clip, ordner)
    try:
        woerter = transkribieren(quelle)
    except Exception as fehler:
        _melden("Whisper fehlgeschlagen", fehler)
        woerter = []
    gruppen, breite, hoehe = erkennung.finden(quelle)
    einordnung = layout_modul.einordnen(gruppen, breite, hoehe)
    boxen = layout_modul.ausschnitte(einordnung, breite, hoehe)
    text = " ".join(w.text.strip() for w in woerter).strip()
    try:
        titelzeile = ueberschrift_modell(clip.title, text, name, modelle or [], schluessel)
    except Exception as fehler:
        _melden("Ueberschrift fehlgeschlagen", fehler)
        titelzeile = ueberschrift_rueckfall(clip.title)
    start = _einzel_start_ermitteln(clip, quelle, woerter, name, modelle, schluessel, bildmodelle)
    ass = None
    # Untertitel bei y=1390: bei breit im unscharfen Rand unter dem Clipband (656 bis 1264),
    # in den Layouts im unteren Bildbereich ueber dem Inhalt.
    ass_inhalt = ass_text(woerter, y_mitte=UNTERTITEL_Y, versatz=start) if einblenden() else None
    if ass_inhalt is not None:
        ass = ordner / f"{clip.id}.ass"
        ass.write_text(ass_inhalt, encoding="utf-8")
    ziel = ordner / f"{clip.id}.mp4"
    art = einordnung.art
    # Kein Twitch-Titel im Bild: Twitch-Titel sind oft nichtssagend ("o7").
    try:
        rendern(
            quelle, ziel, None, ass, art=art, ausschnitte=boxen, ueberschrift=titelzeile,
            meiden=layout_modul.gesichtsbereiche(einordnung, boxen), start=start,
        )
    except Exception as fehler:
        if art == "breit":
            raise
        _melden("Layout-Render fehlgeschlagen, breit", fehler)
        art = "breit"
        rendern(
            quelle, ziel, None, ass, art="breit", ausschnitte=None, ueberschrift=titelzeile,
            start=start,
        )
    return Gebaut(ziel, art, titelzeile, start)

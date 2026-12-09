"""Clip laden und zu einer fertigen Hochkant-MP4 bauen."""

import subprocess
import sys
from pathlib import Path

from clips.modell import Clip
from clips.schnitt import rendern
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


def bauen(clip: Clip, ordner: Path) -> Path:
    ordner = Path(ordner)
    quelle = laden(clip, ordner)
    ass = None
    # Unter dem Clipband (656 bis 1264) im unscharfen Rand, damit nichts verdeckt wird.
    text = ass_text(transkribieren(quelle), y_mitte=UNTERTITEL_Y) if einblenden() else None
    if text is not None:
        ass = ordner / f"{clip.id}.ass"
        ass.write_text(text, encoding="utf-8")
    ziel = ordner / f"{clip.id}.mp4"
    # Kein Titel im Bild: Twitch-Titel sind oft nichtssagend ("o7"); den Titel setzt Gunnar in der TikTok-App.
    rendern(quelle, ziel, None, ass)
    return ziel

"""Baut Einzelclips mit bauen.bauen und schreibt MP4, Standbild und Laufzeiten.

Aufruf: python tools/beispiele.py <ausgabeordner> <clip_id>...
Fuer die Sprachmodell-Ueberschrift OPENROUTER_API_KEY in der Umgebung setzen.
"""

import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from clips import bauen, erkennung  # noqa: E402
from clips.config import load_config  # noqa: E402
from clips.modell import Clip  # noqa: E402


def _ffmpeg_auf_pfad(ordner: Path) -> str:
    """Liefert den ffmpeg-Aufruf. Fehlt ffmpeg im PATH, wird die imageio-Binary
    als ffmpeg.exe in den PATH gelegt, damit auch rendern() sie findet."""
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    import imageio_ffmpeg

    bin_ordner = ordner / "_bin"
    bin_ordner.mkdir(parents=True, exist_ok=True)
    ziel = bin_ordner / "ffmpeg.exe"
    if not ziel.exists():
        shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), ziel)
    os.environ["PATH"] = str(bin_ordner) + os.pathsep + os.environ["PATH"]
    return str(ziel)


def _zeitnehmen(modul, name: str, zeiten: dict, schluessel: str):
    original = getattr(modul, name)

    def umhuellt(*args, **kwargs):
        start = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            zeiten[schluessel] = zeiten.get(schluessel, 0.0) + time.perf_counter() - start

    setattr(modul, name, umhuellt)


def _dauer(ffmpeg_ausgabe: str) -> float:
    """Dauer in Sekunden aus der ffmpeg-Zeile "Duration: h:m:s,"; 0.0, wenn sie fehlt."""
    treffer = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", ffmpeg_ausgabe)
    if not treffer:
        return 0.0
    stunden, minuten, sekunden = treffer.groups()
    return int(stunden) * 3600 + int(minuten) * 60 + float(sekunden)


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    ordner = Path(argv[1])
    ordner.mkdir(parents=True, exist_ok=True)
    ffmpeg = _ffmpeg_auf_pfad(ordner)
    modelle = load_config(WURZEL / "streamers.yml").llm_modelle
    schluessel = os.environ.get("OPENROUTER_API_KEY") or None

    zeiten: dict[str, float] = {}
    _zeitnehmen(erkennung, "finden", zeiten, "erkennung")
    _zeitnehmen(bauen, "transkribieren", zeiten, "whisper")
    _zeitnehmen(bauen, "rendern", zeiten, "render")
    _zeitnehmen(bauen, "laden", zeiten, "laden")

    for clip_id in argv[2:]:
        zeiten.clear()
        clip = Clip(
            id=clip_id, url=f"https://clips.twitch.tv/{clip_id}",
            broadcaster_login="trymacs", title="", view_count=0,
            created_at=datetime.now(timezone.utc), duration=0.0,
            video_id=None, vod_offset=None, thumbnail_url="",
        )
        gebaut = bauen.bauen(clip, ordner, modelle=modelle, schluessel=schluessel)
        info = subprocess.run(
            [ffmpeg, "-i", str(gebaut.pfad)], capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        ).stderr
        dauer = _dauer(info)
        png = ordner / f"{clip_id}.png"
        subprocess.run(
            [ffmpeg, "-y", "-ss", f"{dauer / 2:.2f}", "-i", str(gebaut.pfad),
             "-frames:v", "1", str(png)],
            capture_output=True, check=True,
        )
        zeit = ", ".join(f"{k} {v:.1f}s" for k, v in zeiten.items())
        print(f"{clip_id}, {gebaut.layout}, {gebaut.ueberschrift}")
        print(f"  Standbild {png}; Laufzeit: {zeit}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

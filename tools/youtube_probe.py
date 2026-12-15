"""Nachweis, dass YouTube von hier aus laedt.

Aufruf: python tools/youtube_probe.py <video_id>
Gibt die Laenge der Heatmap aus, laedt den Abschnitt 60 bis 70 s und gibt dessen Dauer aus.
Exit 1 bei YoutubeFehler.
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from clips import youtube  # noqa: E402


def dauer(datei: Path) -> float:
    ausgabe = subprocess.run(
        [youtube.ffmpeg_pfad() or "ffmpeg", "-i", str(datei)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", ausgabe)
    if not m:
        raise youtube.YoutubeFehler("Dauer nicht lesbar")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])


def main(video_id: str) -> int:
    try:
        angaben = youtube.info(video_id)
        print(f"Heatmap-Punkte: {len(angaben['heatmap'])}")
        print(f"Video: {angaben['titel']} ({angaben['dauer']:.0f} s, {angaben['views']} Views)")
        with tempfile.TemporaryDirectory() as t:
            datei = youtube.abschnitt_laden(video_id, 60.0, 70.0, Path(t) / "abschnitt.mp4")
            print(f"Abschnittsdauer: {dauer(datei):.2f} s")
    except youtube.YoutubeFehler as e:
        print(f"FEHLER: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))

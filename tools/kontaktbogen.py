"""Kontaktbogen: Raster aus Standbildern eines Videos (alle N Sekunden) mit Zeitstempel als PNG.

Aufruf: python tools/kontaktbogen.py <video> <zielordner> [alle_s]
"""

import subprocess
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from clips import youtube  # noqa: E402

KACHEL_B = 240
SPALTEN = 6
BESCHRIFTUNG = 28
SCHRIFT_GROESSE = 20


def _zeit(sekunden: float) -> str:
    s = int(round(sekunden))
    return f"{s // 60:02d}:{s % 60:02d}"


def bauen(video: Path, ziel: Path, alle_s: float = 2.0, lauf=subprocess.run) -> Path:
    """Legt <ziel>/<video-name>-kontaktbogen.png an: alle alle_s Sekunden ein Standbild mit Zeitstempel."""
    from PIL import Image, ImageDraw, ImageFont

    video, ziel = Path(video), Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    ffmpeg = youtube.ffmpeg_pfad()
    if not ffmpeg:
        raise RuntimeError("ffmpeg nicht gefunden")
    with tempfile.TemporaryDirectory(prefix="kontakt-") as t:
        bilder = Path(t)
        r = lauf(
            [ffmpeg, "-v", "error", "-y", "-i", str(video),
             "-vf", f"fps=1/{alle_s},scale={KACHEL_B}:-2", str(bilder / "k%04d.png")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        dateien = sorted(bilder.glob("k*.png"))
        if r.returncode != 0 or not dateien:
            raise RuntimeError(f"Kontaktbogen: keine Standbilder ({(r.stderr or '').strip()[-200:]})")
        kacheln = [Image.open(d).convert("RGB") for d in dateien]
        hoehe = kacheln[0].height
        spalten = min(len(kacheln), SPALTEN)
        reihen = -(-len(kacheln) // spalten)
        bogen = Image.new("RGB", (spalten * KACHEL_B, reihen * (hoehe + BESCHRIFTUNG)), "black")
        try:
            schrift = ImageFont.load_default(size=SCHRIFT_GROESSE)
        except TypeError:
            schrift = ImageFont.load_default()
        zeichner = ImageDraw.Draw(bogen)
        for i, kachel in enumerate(kacheln):
            x, y = (i % spalten) * KACHEL_B, (i // spalten) * (hoehe + BESCHRIFTUNG)
            bogen.paste(kachel, (x, y))
            zeichner.text((x + 6, y + hoehe + 3), _zeit(i * alle_s), fill="white", font=schrift)
        png = ziel / f"{video.stem}-kontaktbogen.png"
        bogen.save(png)
    return png


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    print(bauen(Path(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) == 4 else 2.0))

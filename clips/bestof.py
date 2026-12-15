"""Best-of-Quelle: ein YouTube-Best-of an harten Schnitten in Momente zerlegen."""

import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from clips import untertitel, youtube
from clips.untertitel import Wort


def schnitte(pfad: Path, schwelle: float = 0.4, lauf=subprocess.run) -> list[float]:
    """Zeitpunkte harter Schnitte (ffmpeg-Szenenerkennung, pts_time aus showinfo)."""
    ffmpeg = youtube.ffmpeg_pfad()
    if not ffmpeg:
        raise youtube.YoutubeFehler("ffmpeg nicht gefunden")
    cmd = [ffmpeg, "-i", str(pfad), "-vf", f"select='gt(scene,{schwelle})',showinfo",
           "-an", "-f", "null", "-"]
    r = lauf(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise youtube.YoutubeFehler(f"ffmpeg Szenenerkennung fehlgeschlagen: {(r.stderr or '').strip()[-300:]}")
    return [float(m) for m in re.findall(r"pts_time:([\d.]+)", r.stderr or "")]


def _heat(start: float, ende: float, heatmap: list[tuple[float, float, float]]) -> float | None:
    summe = gewicht = 0.0
    for a, b, wert in heatmap:
        ueberlapp = min(ende, b) - max(start, a)
        if ueberlapp > 0:
            summe += wert * ueberlapp
            gewicht += ueberlapp
    return round(summe / gewicht, 4) if gewicht else None


def segmente(schnitte: list[float], dauer: float, woerter: list[Wort],
             heatmap: list[tuple[float, float, float]], video_id: str,
             min_s: float = 4.0, max_s: float = 45.0) -> list[dict]:
    grenzen = [0.0] + sorted(t for t in schnitte if 0 < t < dauer) + [dauer]
    paare = list(zip(grenzen, grenzen[1:]))[1:-1]
    ergebnis = []
    for a, b in paare:
        if not min_s <= b - a <= max_s:
            continue
        w = [x for x in woerter if a <= x.start < b and x.text.strip()]
        ergebnis.append({
            "id": f"yt-{video_id}-{int(round(a * 1000))}",
            "start": round(a, 2),
            "ende": round(b, 2),
            "heat": _heat(a, b, heatmap) if heatmap else None,
            "text": " ".join(x.text.strip() for x in w),
            "woerter": [[x.text.strip(), round(x.start - a, 2), round(x.ende - a, 2)] for x in w],
            "verwendet": False,
        })
    return ergebnis


def zerlegen(video_id: str, login: str, ordner: Path, jetzt: datetime) -> dict:
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    meta = youtube.info(video_id)
    pfad = ordner / f"{video_id}.mp4"
    try:
        youtube.laden(video_id, pfad)
        cuts = schnitte(pfad)
        modell = os.environ.get("WHISPER_MODELL") or "small"
        woerter = untertitel.transkribieren(pfad, modell)
    finally:
        pfad.unlink(missing_ok=True)
    return {
        "titel": meta["titel"],
        "kanal": meta["kanal"],
        "hochgeladen": meta["hochgeladen"],
        "login": login,
        "status": "offen",
        "segmente": segmente(cuts, meta["dauer"], woerter, meta["heatmap"], video_id),
        "erstellt": jetzt.isoformat(),
    }

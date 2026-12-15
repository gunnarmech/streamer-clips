"""YouTube ueber yt-dlp: Metadaten samt Heatmap, Kanalliste, Video und Abschnitt laden."""

import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

FORMAT = "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720]"


class YoutubeFehler(RuntimeError):
    pass


def ffmpeg_pfad() -> str | None:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


def _basis() -> list[str]:
    cmd = [sys.executable, "-m", "yt_dlp", "--js-runtimes", "node", "--no-warnings"]
    ffmpeg = ffmpeg_pfad()
    if ffmpeg:
        cmd += ["--ffmpeg-location", ffmpeg]
    return cmd


def _ausfuehren(cmd: list[str], lauf) -> str:
    ergebnis = lauf(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if ergebnis.returncode != 0:
        raise YoutubeFehler(f"yt-dlp fehlgeschlagen: {(ergebnis.stderr or '').strip()[-300:]}")
    return ergebnis.stdout


def _url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def _zahl(wert) -> float | None:
    return float(wert) if wert is not None else None


def info(video_id: str, lauf=subprocess.run) -> dict:
    roh = _ausfuehren(_basis() + ["-J", "--no-playlist", _url(video_id)], lauf)
    try:
        d = json.loads(roh)
    except json.JSONDecodeError as e:
        raise YoutubeFehler(f"Antwort fuer {video_id} nicht lesbar") from e
    datum = d.get("upload_date") or ""
    hochgeladen = (
        datetime.strptime(datum, "%Y%m%d").strftime("%Y-%m-%d") if len(datum) == 8 else ""
    )
    heatmap = [
        (float(p["start_time"]), float(p["end_time"]), float(p["value"]))
        for p in (d.get("heatmap") or [])
    ]
    return {
        "id": d.get("id") or video_id,
        "titel": d.get("title") or "",
        "kanal": d.get("channel") or d.get("uploader") or "",
        "hochgeladen": hochgeladen,
        "dauer": float(d.get("duration") or 0.0),
        "heatmap": heatmap,
        "views": int(d.get("view_count") or 0),
    }


def kanal_videos(url: str, grenze: int = 400, lauf=subprocess.run) -> list[dict]:
    roh = _ausfuehren(
        _basis() + ["--flat-playlist", "-J", "--playlist-end", str(grenze), url], lauf
    )
    try:
        d = json.loads(roh)
    except json.JSONDecodeError as e:
        raise YoutubeFehler("Kanalliste nicht lesbar") from e
    return [
        {
            "id": e["id"],
            "titel": e.get("title") or "",
            "dauer": _zahl(e.get("duration")),
            "views": e.get("view_count"),
        }
        for e in (d.get("entries") or [])
        if e and e.get("id")
    ]


def _datei_laden(cmd: list[str], ziel: Path, lauf) -> Path:
    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    _ausfuehren(cmd, lauf)
    if not ziel.exists():
        raise YoutubeFehler(f"Download lieferte keine Datei: {ziel.name}")
    return ziel


def laden(video_id: str, ziel: Path, lauf=subprocess.run) -> Path:
    cmd = _basis() + [
        "--no-playlist", "-f", FORMAT, "--merge-output-format", "mp4",
        "-o", str(ziel), _url(video_id),
    ]
    return _datei_laden(cmd, ziel, lauf)


def abschnitt_laden(
    video_id: str, start: float, ende: float, ziel: Path, lauf=subprocess.run
) -> Path:
    cmd = _basis() + [
        "--no-playlist", "-f", FORMAT, "--merge-output-format", "mp4",
        "--download-sections", f"*{start:.2f}-{ende:.2f}", "--force-keyframes-at-cuts",
        "-o", str(ziel), _url(video_id),
    ]
    return _datei_laden(cmd, ziel, lauf)

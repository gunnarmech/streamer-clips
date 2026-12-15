"""Machbarkeitstest: erfolgreiche TikTok-Clips finden und den Moment auf Twitch wiederfinden.

Laeuft nur in GitHub Actions (TikTok ist am PC gesperrt). Schreibt eine Zusammenfassung
nach $GITHUB_STEP_SUMMARY und alle Rohdaten nach ergebnis/quellen.json.
"""

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

from clips.twitch import Twitch
from clips.untertitel import transkribieren

PROFILE = [
    "trymacs", "trymacs._clips", "trymacsclipss", "trymacs.viral",
    "daily.trymacs", "revived_gaming_clips", "clipchaos77",
]
JE_PROFIL = 40
EINZEL = [
    "https://www.tiktok.com/@daily.trymacs/video/7704480574374792480",
    "https://www.tiktok.com/@trymacs/video/7674183204194045217",
    "https://www.tiktok.com/@trymacs/video/7662705036597775649",
]
TIKTOKS_PRUEFEN = 6
TWITCH_JE_FENSTER = 40
AUS = Path("ergebnis")


def ytdlp(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "yt_dlp", *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def profil_videos(name: str) -> tuple[list[dict], str]:
    r = ytdlp("-J", "--skip-download", "--ignore-errors", "--no-warnings",
              "--playlist-end", str(JE_PROFIL), f"https://www.tiktok.com/@{name}")
    if r.returncode != 0 and not r.stdout.strip():
        return [], r.stderr.strip()[-300:]
    try:
        daten = json.loads(r.stdout or "null")
    except ValueError:
        daten = None
    if not isinstance(daten, dict):
        return [], "leer: " + r.stderr.strip()[-300:]
    videos = []
    for e in daten.get("entries") or []:
        if not e:
            continue
        videos.append({
            "profil": name,
            "url": e.get("webpage_url") or e.get("url"),
            "titel": (e.get("title") or e.get("description") or "")[:120],
            "views": e.get("view_count") or 0,
            "likes": e.get("like_count") or 0,
            "dauer": e.get("duration") or 0,
            "datum": e.get("timestamp"),
        })
    return videos, ""


def woerter(liste) -> list[str]:
    return [re.sub(r"[^\wäöüß]", "", w.text.lower()) for w in liste if w.text.strip()]


def abgleich(tt: list[str], tw: list[str]) -> tuple[int, int, int]:
    """Laengster gemeinsamer Wortblock: (Laenge, Start in TikTok, Start in Twitch)."""
    m = SequenceMatcher(None, tt, tw, autojunk=False)
    b = m.find_longest_match(0, len(tt), 0, len(tw))
    return b.size, b.a, b.b


def main() -> None:
    AUS.mkdir(exist_ok=True)
    zeilen = ["# Quellen-Test", ""]

    alle, fehler = [], {}
    for p in PROFILE:
        v, f = profil_videos(p)
        alle += v
        if f:
            fehler[p] = f
        zeilen.append(f"- @{p}: {len(v)} Videos" + (f" (Fehler: {f[:150]})" if f else ""))
    # Direkt-Links als Gegenprobe, falls Profilseiten blockiert sind.
    for url in EINZEL:
        r = ytdlp("-J", "--skip-download", "--no-warnings", url)
        try:
            e = json.loads(r.stdout or "null")
        except ValueError:
            e = None
        if isinstance(e, dict):
            alle.append({"profil": e.get("uploader") or "?", "url": url,
                         "titel": (e.get("title") or "")[:120], "views": e.get("view_count") or 0,
                         "likes": e.get("like_count") or 0, "dauer": e.get("duration") or 0,
                         "datum": e.get("timestamp")})
            zeilen.append(f"- Einzellink ok: {url}")
        else:
            zeilen.append(f"- Einzellink FEHLER {url}: {r.stderr.strip()[-200:]}")
    alle.sort(key=lambda x: x["views"], reverse=True)

    zeilen += ["", "## Top 20 nach Views", "", "| Views | Dauer | Datum | Profil | Titel |", "|---|---|---|---|---|"]
    for v in alle[:20]:
        d = datetime.fromtimestamp(v["datum"], timezone.utc).date() if v["datum"] else "?"
        zeilen.append(f"| {v['views']:,} | {v['dauer']} | {d} | {v['profil']} | {v['titel'][:70].replace('|', '/')} |")

    tw = Twitch(os.environ["TWITCH_CLIENT_ID"], os.environ["TWITCH_CLIENT_SECRET"])
    uid = tw.user_id("trymacs")
    twitch_cache: dict[str, list[str]] = {}
    twitch_info: dict[str, object] = {}

    # Nur juengere Videos (Twitch-Clips der letzten Wochen auffindbar), Einzelclips bis 90 s.
    grenze = datetime.now(timezone.utc) - timedelta(days=60)
    kandidaten = [v for v in alle if v["datum"] and v["dauer"] and v["dauer"] <= 90
                  and datetime.fromtimestamp(v["datum"], timezone.utc) > grenze][:TIKTOKS_PRUEFEN]

    zeilen += ["", "## Abgleich mit Twitch", ""]
    ergebnisse = []
    for v in kandidaten:
        ordner = AUS / "tt"
        ordner.mkdir(exist_ok=True)
        ziel = ordner / (re.sub(r"\W", "_", v["url"])[-40:] + ".mp4")
        r = ytdlp("-f", "best", "-q", "--no-warnings", "-o", str(ziel), v["url"])
        if r.returncode != 0 or not ziel.exists():
            zeilen.append(f"- {v['url']}: Download fehlgeschlagen ({r.stderr.strip()[-120:]})")
            continue
        tt_w = transkribieren(ziel, "small")
        tt = woerter(tt_w)
        hoch = datetime.fromtimestamp(v["datum"], timezone.utc)
        clips = tw.clips(uid, "trymacs", hoch - timedelta(days=21), hoch + timedelta(hours=6),
                         limit=TWITCH_JE_FENSTER)
        bester = (0, 0, 0, None)
        for c in clips:
            if c.id not in twitch_cache:
                cz = AUS / "tw" / f"{c.id}.mp4"
                cz.parent.mkdir(exist_ok=True)
                r2 = ytdlp("-f", "best[ext=mp4]/best", "-q", "--no-warnings", "-o", str(cz),
                           f"https://clips.twitch.tv/{c.id}")
                twitch_cache[c.id] = woerter(transkribieren(cz, "base")) if cz.exists() else []
                twitch_info[c.id] = {"titel": c.title, "views": c.view_count,
                                     "datum": c.created_at.isoformat(), "dauer": c.duration}
                cz.unlink(missing_ok=True)
            laenge, a, b = abgleich(tt, twitch_cache[c.id])
            if laenge > bester[0]:
                bester = (laenge, a, b, c.id)
        laenge, a, b, cid = bester
        tt_start = tt_w[a].start if cid and a < len(tt_w) else None
        eintrag = {**v, "tiktok_text": " ".join(tt)[:400], "twitch_kandidaten": len(clips),
                   "treffer_clip": cid, "treffer_woerter": laenge,
                   "treffer_info": twitch_info.get(cid), "tiktok_start_s": tt_start}
        ergebnisse.append(eintrag)
        ok = "JA" if laenge >= 5 else "nein"
        zeilen.append(f"- **{ok}** ({laenge} Woerter gleich, {len(clips)} Twitch-Clips geprueft) "
                      f"{v['views']:,} Views @{v['profil']}: {v['titel'][:60]}")
        if cid and laenge >= 5:
            info = twitch_info[cid]
            zeilen.append(f"  - Twitch: https://clips.twitch.tv/{cid} \"{info['titel']}\" "
                          f"({info['views']:,} Views, {info['dauer']} s)")
        zeilen.append(f"  - TikTok-Text: {' '.join(tt)[:200]}")
        ziel.unlink(missing_ok=True)

    (AUS / "quellen.json").write_text(json.dumps(
        {"fehler": fehler, "videos": alle, "abgleich": ergebnisse}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    text = "\n".join(zeilen)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()

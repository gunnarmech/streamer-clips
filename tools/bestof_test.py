"""Machbarkeitstest Best-of: Momente aus einem YouTube-Zusammenschnitt auf Twitch wiederfinden.

Teil "zerlegen" (lokal): Video laden, an harten Schnitten teilen, transkribieren -> ergebnis/segmente.json
Teil "abgleich" (Actions): Twitch-Clips des Zeitraums laden, transkribieren, je Segment den Clip suchen.
"""

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

AUS = Path("ergebnis")
SEGMENTE = Path("tools/bestof_segmente.json")


def _ff() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _wort(text: str) -> str:
    return re.sub(r"[^\wäöüß]", "", text.lower())


def zerlegen(video_id: str) -> None:
    from clips.untertitel import transkribieren
    AUS.mkdir(exist_ok=True)
    ziel = AUS / f"{video_id}.mp4"
    if not ziel.exists():
        subprocess.run([sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "--js-runtimes", "node", "--ffmpeg-location", _ff(),
                        "-f", "bv*[height<=720][ext=mp4]+ba[ext=m4a]", "--merge-output-format", "mp4",
                        "-o", str(ziel), video_id], check=True)
    r = subprocess.run([_ff(), "-i", str(ziel), "-vf", "select='gt(scene,0.4)',showinfo", "-an",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    schnitte = [float(m) for m in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    woerter = transkribieren(ziel, "small")
    ende = woerter[-1].ende if woerter else 0
    grenzen = [0.0] + [s for s in schnitte] + [ende + 1]
    segmente = []
    for a, b in zip(grenzen, grenzen[1:]):
        if b - a < 2.5:
            continue
        w = [x for x in woerter if a <= x.start < b]
        segmente.append({"start": round(a, 2), "ende": round(b, 2),
                         "woerter": [[_wort(x.text), round(x.start, 2)] for x in w if _wort(x.text)]})
    SEGMENTE.write_text(json.dumps({"video": video_id, "schnitte": len(schnitte), "segmente": segmente},
                                   ensure_ascii=False), encoding="utf-8")
    print(f"{len(schnitte)} Schnitte, {len(segmente)} Segmente, {len(woerter)} Woerter")


def abgleich(von: str, bis: str, anzahl: int) -> None:
    from clips.twitch import Twitch
    from clips.untertitel import transkribieren
    AUS.mkdir(exist_ok=True)
    daten = json.loads(SEGMENTE.read_text(encoding="utf-8"))
    tw = Twitch(os.environ["TWITCH_CLIENT_ID"], os.environ["TWITCH_CLIENT_SECRET"])
    uid = tw.user_id("trymacs")
    start = datetime.fromisoformat(von).replace(tzinfo=timezone.utc)
    ende = datetime.fromisoformat(bis).replace(tzinfo=timezone.utc)
    clips = tw.clips(uid, "trymacs", start, ende, limit=anzahl)
    texte = {}
    for c in clips:
        p = AUS / f"{c.id}.mp4"
        subprocess.run([sys.executable, "-m", "yt_dlp", "-q", "--no-warnings", "-f", "best[ext=mp4]/best",
                        "-o", str(p), f"https://clips.twitch.tv/{c.id}"])
        if p.exists():
            texte[c.id] = [(_wort(w.text), w.start) for w in transkribieren(p, "base") if _wort(w.text)]
            p.unlink()
    info = {c.id: c for c in clips}
    zeilen = [f"# Best-of-Abgleich {daten['video']}", "",
              f"{len(daten['segmente'])} Segmente, {len(clips)} Twitch-Clips {von} bis {bis} geprueft", "",
              "| Segment | Woerter | Treffer | Twitch-Clip | Views | Stelle im Clip |", "|---|---|---|---|---|---|"]
    treffer = 0
    for s in daten["segmente"]:
        sw = [w for w, _ in s["woerter"]]
        if len(sw) < 4:
            zeilen.append(f"| {s['start']:.0f}-{s['ende']:.0f} s | {len(sw)} | (zu wenig Text) | | | |")
            continue
        best = (0, None, 0)
        for cid, tw_w in texte.items():
            m = SequenceMatcher(None, sw, [w for w, _ in tw_w], autojunk=False)
            b = m.find_longest_match(0, len(sw), 0, len(tw_w))
            if b.size > best[0]:
                best = (b.size, cid, tw_w[b.b][1] - (s["woerter"][b.a][1] - s["start"]) if b.size else 0)
        n, cid, stelle = best
        ok = n >= 4
        treffer += ok
        c = info.get(cid)
        zeilen.append(f"| {s['start']:.0f}-{s['ende']:.0f} s | {len(sw)} | {'JA' if ok else 'nein'} ({n}) | "
                      f"{('https://clips.twitch.tv/' + cid) if ok else ''} | {c.view_count if ok else ''} | "
                      f"{f'ab {max(stelle, 0):.1f} s' if ok else ''} |")
    mit_text = sum(1 for s in daten["segmente"] if len(s["woerter"]) >= 4)
    zeilen.insert(3, f"**Gefunden: {treffer} von {mit_text} Segmenten mit Text**")
    text = "\n".join(zeilen)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "zerlegen":
        zerlegen(sys.argv[2])
    else:
        abgleich(sys.argv[2], sys.argv[3], int(sys.argv[4]))

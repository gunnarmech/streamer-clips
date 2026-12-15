"""Best-of-Quelle: ein YouTube-Best-of an harten Schnitten in Momente zerlegen."""

import difflib
import os
import re
import subprocess
from itertools import combinations
from datetime import datetime
from pathlib import Path

from clips import erkennung, speicher, untertitel, youtube
from clips import layout as layout_modul
from clips.fenster import MIN_GESAMT_STANDARD, Grenzen, einpassen, grundfenster
from clips.moment import Bewertung
from clips.untertitel import Wort

DOPPELT_WOERTER = 6  # so viele Woerter am Stueck gelten als dasselbe Segment
SUCHE_MAX = 12  # unter so vielen Kandidaten werden Fuenferkombinationen gesucht
PLAETZE = 5
MAX_ERSATZ = 3
BESTOF_MIN_KURZ = 30.0  # Untergrenze der Gesamtlaenge, wenn keine Kombination 61,5 s erreicht
BESTOF_RELEASE = "bestof"  # eigenes Release: archiv.yml raeumt nur `clips` auf, die Assets bleiben
RUECKFALL_MAX_S = 25.0  # ohne Bewertung wird hinten auf so viele Sekunden gekuerzt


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


def woerter_aus_index(roh: list[list]) -> list[Wort]:
    """Index-Woerter [text, start_rel, ende_rel] als untertitel.Wort (der Index bleibt JSON)."""
    return [Wort(str(t), float(a), float(b)) for t, a, b in roh]


def _normal(text: str) -> list[str]:
    return [w for w in (re.sub(r"[^\w]", "", x.lower()) for x in text.split()) if w]


def verwendete_texte(index: dict) -> list[list[str]]:
    """Normalisierte Woerter aller als verwendet markierten Segmente des Index."""
    return [
        _normal(seg.get("text", ""))
        for eintrag in index.values()
        for seg in eintrag.get("segmente", [])
        if seg.get("verwendet")
    ]


def doppelt(segment: dict, verwendet: list[list[str]], belegt: set[str]) -> bool:
    """Verwendet, wenn die ID belegt ist oder 6+ Woerter am Stueck mit einem verwendeten Text uebereinstimmen."""
    if segment["id"] in belegt:
        return True
    eigene = _normal(segment.get("text", ""))
    if len(eigene) < DOPPELT_WOERTER:
        return False
    for andere in verwendet:
        m = difflib.SequenceMatcher(None, eigene, andere, autojunk=False).find_longest_match(
            0, len(eigene), 0, len(andere)
        )
        if m.size >= DOPPELT_WOERTER:
            return True
    return False


def _zeit(sekunden: float) -> str:
    s = int(sekunden)
    return f"{s // 60:02d}:{s % 60:02d}"


def _grenzen(segment: dict, dauer: float, b: Bewertung | None) -> tuple[Grenzen, Bewertung | None]:
    if b is not None:
        g = grundfenster(b, woerter_aus_index(segment.get("woerter", [])), dauer)
        if g is not None:
            return g, b
    ende = min(dauer, RUECKFALL_MAX_S)
    return Grenzen(0.0, ende, 0.0, ende, dauer), None


def kandidaten(
    eintrag: dict, video_id: str, bewertungen: dict[str, Bewertung] | None, analysen: dict[str, dict]
) -> list[dict]:
    """Je Segment mit Analyse ein Kandidat; ohne (brauchbare) Bewertung mit Rueckfallgrenzen."""
    ergebnis = []
    for seg in eintrag["segmente"]:
        a = analysen.get(seg["id"])
        if a is None:
            continue
        dauer = round(seg["ende"] - seg["start"], 2)
        b = (bewertungen or {}).get(seg["id"])
        g, b = _grenzen(seg, dauer, b)
        heat = seg.get("heat")
        ergebnis.append({
            "id": seg["id"],
            "titel": f"{eintrag['titel']} ab {_zeit(seg['start'])}",
            "views": round((heat or 0) * 1000),
            "thumbnail_url": a["thumbnail_url"],
            "asset_url": a.get("asset_url"),
            "dauer": dauer,
            "kurztitel": b.kurztitel if b else "",  # leer: Gunnar setzt ihn auf der Freigabeseite
            "kategorie": b.kategorie if b else None,
            "punkte": b.punkte if b else 0,
            "worum": b.worum if b else "",
            "kontext_start": g.kontext_start,
            "moment": b.moment if b else g.reaktion_ende,
            "reaktion_ende": g.reaktion_ende,
            "start": g.start,
            "ende": g.ende,
            "layout": a["layout"],
            "quelle": "youtube",
            "video": video_id,
            "offset": seg["start"],
            "heat": heat,
        })
    return ergebnis


def _rang(k: dict) -> tuple:
    return (-(k.get("heat") or 0), -k["punkte"])


def auswaehlen_bestof(kandidaten: list[dict]) -> tuple[list[dict], list[dict], float] | None:
    """Fuenf passende Segmente plus Ersatz und die genutzte Untergrenze der Gesamtlaenge;
    Plaetze aufsteigend (Index 0 ist Platz 5). Keine Punkteschwelle. Passt keine Kombination auf
    61,5 bis 89,8 s, wird in derselben Reihenfolge mit BESTOF_MIN_KURZ als Untergrenze gesucht."""
    pool = sorted(kandidaten, key=_rang)
    if len(pool) < PLAETZE:
        return None
    suche = pool[:SUCHE_MAX]
    kombis = sorted(
        combinations(range(len(suche)), PLAETZE),
        key=lambda c: (tuple(map(sum, zip(*(_rang(suche[i]) for i in c)))), c),
    )
    for min_gesamt in (MIN_GESAMT_STANDARD, BESTOF_MIN_KURZ):
        for kombi in kombis:
            grenzen = [
                Grenzen(k["start"], k["ende"], k["kontext_start"], k["reaktion_ende"], k["dauer"])
                for k in (suche[i] for i in kombi)
            ]
            if einpassen(grenzen, min_gesamt=min_gesamt, verlaengern_bis=MIN_GESAMT_STANDARD) is None:
                continue
            plaetze = sorted((suche[i] for i in kombi), key=_rang, reverse=True)
            ersatz = [k for i, k in enumerate(pool) if i not in kombi][:MAX_ERSATZ]
            return plaetze, ersatz, min_gesamt
    return None


def analysieren(
    segment: dict, video_id: str, ordner: Path, repo: str, lauf=subprocess.run, hochladen=None
) -> dict | None:
    """Laedt den Abschnitt, laedt ihn als Release-Asset hoch, erkennt das Layout und laedt ein
    Standbild aus der Mitte hoch (hochladen(datei, repo) -> URL; Standard speicher.hochladen). Bei YoutubeFehler None (das Segment entfaellt); Dateien sind danach weg."""
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    video = ordner / f"bestof-{segment['id']}.mp4"
    bild = ordner / f"bestof-{segment['id']}.jpg"
    try:
        try:
            youtube.abschnitt_laden(video_id, segment["start"], segment["ende"], video)
            ffmpeg = youtube.ffmpeg_pfad()
            if not ffmpeg:
                raise youtube.YoutubeFehler("ffmpeg nicht gefunden")
        except youtube.YoutubeFehler:
            return None
        gruppen, breite, hoehe = erkennung.finden(video)
        lay = layout_modul.einordnen(gruppen, breite, hoehe)
        mitte = (segment["ende"] - segment["start"]) / 2
        r = lauf([ffmpeg, "-v", "error", "-y", "-ss", f"{mitte:.2f}", "-i", str(video),
                  "-frames:v", "1", "-q:v", "4", str(bild)],
                 capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0 or not bild.exists():
            raise youtube.YoutubeFehler("Standbild fehlgeschlagen")
        hoch = hochladen or (lambda datei, ziel_repo: speicher.hochladen(datei, ziel_repo, tag=BESTOF_RELEASE))
        asset_url = hoch(video, repo)
        thumbnail_url = hoch(bild, repo)
        return {
            "layout": {
                "art": lay.art,
                "gesichter": [[b.x, b.y, b.w, b.h] for b in lay.gesichter],
                "spannen": [[y0, y1] for y0, y1 in lay.spannen],
            },
            "thumbnail_url": thumbnail_url,
            "asset_url": asset_url,
        }
    except youtube.YoutubeFehler:
        return None
    finally:
        video.unlink(missing_ok=True)
        bild.unlink(missing_ok=True)

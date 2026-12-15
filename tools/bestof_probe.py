"""Probelauf der Best-of-Quelle: baut aus einem YouTube-Video lokal ein Ranking-MP4.

Aufruf: python tools/bestof_probe.py <video_id> --name <Streamer> --ziel <ordner>
Ohne Zustand, ohne ntfy, ohne Upload. Abschnitte und Standbilder bleiben im Zielordner
(abschnitte/, standbilder/), das Ranking-MP4 und der Kontaktbogen liegen direkt darin.
Bewertung und Titel brauchen OPENROUTER_API_KEY (Umgebung oder .env); ohne Schluessel laeuft
die Probe mit Rueckfallgrenzen und dem Rueckfalltitel. Der Schluessel wird nie ausgegeben.
"""

import argparse
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from beispiele import _ffmpeg_auf_pfad  # noqa: E402
import kontaktbogen  # noqa: E402
from clips import bestof, bestof_lauf, ranking, ranking_render, sprachmodell, vorschlag  # noqa: E402
from clips.config import load_config  # noqa: E402
from clips.suche import CONFIG_PFAD  # noqa: E402
from clips.zustand import Zustand  # noqa: E402


def lokal_hochladen(ordner: Path):
    """Ersatz fuer speicher.hochladen: legt die Datei im Zielordner ab und gibt den Pfad zurueck."""
    def hoch(datei: Path, repo: str = "") -> str:
        unter = "standbilder" if Path(datei).suffix.lower() in (".jpg", ".jpeg", ".png") else "abschnitte"
        ziel = Path(ordner) / unter
        ziel.mkdir(parents=True, exist_ok=True)
        kopie = ziel / Path(datei).name
        shutil.copyfile(datei, kopie)
        return str(kopie)
    return hoch


def lokal_lader(url: str, ziel: Path) -> None:
    """Ersatz fuer den HTTP-Lader von teile_bauen: asset_url ist hier ein lokaler Pfad."""
    shutil.copyfile(url, ziel)


def platz_zeile(platz: int, k: dict) -> str:
    heat = "kein Heat" if k.get("heat") is None else f"Heat {k['heat']:.3f}"
    return (f"Platz {platz}: {k['kurztitel'] or '(ohne Kurztitel)'} | Segment {bestof._zeit(k['offset'])}"
            f" ({k['dauer']:.0f} s) | {heat} | Punkte {k['punkte']}")


def bericht(titel: str, plaetze: list[dict], dauer: float, laufzeit: float) -> str:
    zeilen = [f"Titel: {titel}"]
    zeilen += [platz_zeile(platz, k) for platz, k in zip(range(len(plaetze), 0, -1), plaetze)]
    zeilen.append(f"Dauer des Rankings: {dauer:.1f} s")
    zeilen.append(f"Laufzeit der Probe: {laufzeit:.0f} s")
    return "\n".join(zeilen)


def probe(
    video_id: str, name: str, ziel: Path, *, zerlegen=None, analysieren=None, bewerten=None,
    titel_fn=None, rendern=None, kontakt=None, teile_bauen=None, uhr=time.monotonic,
    nachfass_pause_s: float = bestof_lauf.NACHFASS_PAUSE_S,
) -> int:
    """Gibt 0 zurueck, wenn ein Ranking-MP4 entstand, sonst 1. Alle Bausteine sind austauschbar."""
    start = uhr()
    ziel = Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    arbeit = ziel / "arbeit"
    arbeit.mkdir(exist_ok=True)
    ffmpeg = _ffmpeg_auf_pfad(ziel)
    hoch = lokal_hochladen(ziel)
    zerlegen = zerlegen or bestof.zerlegen
    analysieren = analysieren or (
        lambda seg, vid: bestof.analysieren(seg, vid, arbeit, "lokal", hochladen=hoch)
    )
    rendern = rendern or (lambda teile, titel, mp4: ranking_render.rendern_ranking(teile, titel, mp4, ffmpeg))
    teile_bauen = teile_bauen or (
        lambda auswahl, r: ranking.teile_bauen(auswahl, r, arbeit, lader=lokal_lader)
    )
    kontakt = kontakt or kontaktbogen.bauen
    if bewerten is None or titel_fn is None:
        import os

        bestof_lauf.env_laden()
        schluessel = os.environ.get("OPENROUTER_API_KEY") or None
        modelle = load_config(CONFIG_PFAD).llm_modelle
        if not schluessel:
            nachfass_pause_s = 0.0  # ohne Schluessel gibt es nichts nachzufragen
            print("Hinweis: kein OPENROUTER_API_KEY, Rueckfallgrenzen und Rueckfalltitel", file=sys.stderr)
        bewerten = bewerten or (lambda clips: bestof_lauf.bewerten_best_of(clips, modelle, schluessel))
        titel_fn = titel_fn or (lambda t, n: sprachmodell.bestof_titel(t, n, modelle, schluessel))

    jetzt = datetime.now(timezone.utc)
    try:
        eintrag = zerlegen(video_id, name.lower(), arbeit, jetzt)
        print(f"Video: {eintrag['titel']} ({len(eintrag['segmente'])} Segmente)")
        ergebnis = bestof_lauf._auswahl(
            eintrag, video_id, SimpleNamespace(name=name), Zustand(), analysieren, bewerten,
            nachfass_pause_s,
        )
        if ergebnis is None:
            print("FEHLER: kein Video mit fuenf passenden Segmenten", file=sys.stderr)
            return 1
        plaetze, ersatz, min_gesamt = ergebnis
        titel = titel_fn(eintrag["titel"], name) or f"Top 5 {name} Momente"
        r = {
            "login": name.lower(), "titel": titel, "status": "vorgeschlagen",
            "min_gesamt": min_gesamt,
            "plaetze": [vorschlag._gespeichert(k) for k in plaetze],
            "ersatz": [vorschlag._gespeichert(k) for k in ersatz],
        }
        auswahl = [{"clip": k["id"], "kurztitel": k["kurztitel"]} for k in plaetze]
        mp4 = ziel / f"ranking-{video_id}.mp4"
        dauer = rendern(teile_bauen(auswahl, r), titel, mp4)
        print(bericht(titel, plaetze, dauer, uhr() - start))
        bogen = kontakt(mp4, ziel)
        print(f"Ranking-MP4: {mp4}")
        print(f"Kontaktbogen: {bogen}")
        return 0
    except bestof_lauf.AnalyseFehler as fehler:
        print(f"FEHLER: Analysen technisch fehlgeschlagen ({fehler})", file=sys.stderr)
        return 1
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as fehler:
        # YoutubeFehler, DownloadFehler, AuswahlPasstNicht, ffmpeg und Render: Meldung statt Traceback.
        print(f"FEHLER: {type(fehler).__name__}: {str(fehler)[:300]}", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(arbeit, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Best-of-Probe: lokales Ranking-MP4 aus einem YouTube-Video.")
    p.add_argument("video_id")
    p.add_argument("--name", required=True, help="Streamer-Name, z. B. Trymacs")
    p.add_argument("--ziel", required=True, type=Path, help="Zielordner (wird angelegt)")
    a = p.parse_args(argv)
    return probe(a.video_id, a.name, a.ziel)


if __name__ == "__main__":
    sys.exit(main())

"""Fuehrt zwei Staende des Zustandszweigs zusammen (statt bei Push-Konflikt einen zu verwerfen).

Einstieg: python -m clips.zustand_merge <eigener_ordner> <fremder_ordner>
Das Ergebnis steht danach im eigenen Ordner.
"""

import shutil
import sys
from datetime import datetime
from pathlib import Path

from clips import zustand
from clips.zustand import Zustand

# Je Clip gewinnt der weiteste Stand; bei Gleichstand der eigene Eintrag.
# "verworfen" ist terminal und schlaegt jeden anderen Status (sonst hebt ein aelterer Stand es auf).
RANG = {"verworfen": 9, "hochgeladen": 4, "verarbeitung": 3, "gemeldet": 2, "fehler": 1}
RANG_RANKING = {"verworfen": 9, "fertig": 4, "rendern": 3, "vorgeschlagen": 2, "fehler": 1}
RANG_BESTOF = {"ungeeignet": 9, "verwendet": 4, "vorgeschlagen": 2, "offen": 1}
IM_POSTFACH = ("hochgeladen", "verarbeitung")


def _zeit(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _je_schluessel(eigen: dict, fremd: dict, wahl) -> dict:
    """Vereinigt zwei Dicts; bei Schluesseln auf beiden Seiten entscheidet wahl(eigen, fremd)."""
    ergebnis = {}
    for k in eigen.keys() | fremd.keys():
        if k in eigen and k in fremd:
            ergebnis[k] = wahl(eigen[k], fremd[k])
        else:
            ergebnis[k] = eigen[k] if k in eigen else fremd[k]
    return ergebnis


def _hoeherer_ranking(eigen: dict, fremd: dict) -> dict:
    """Der weitere Stand gewinnt; bei Gleichstand der eigene Eintrag."""
    if RANG_RANKING.get(fremd.get("status"), 0) > RANG_RANKING.get(eigen.get("status"), 0):
        return fremd
    return eigen


def _bestof_zusammen(eigen: dict, fremd: dict) -> dict:
    """Der hoehere Status gewinnt (bei Gleichstand der eigene Eintrag); Segmente je id vereinigt,
    `verwendet` per ODER, `fehlversuche` als Maximum."""
    rang_eigen, rang_fremd = RANG_BESTOF.get(eigen.get("status"), 0), RANG_BESTOF.get(fremd.get("status"), 0)
    # Bei gleichem Status gewinnt der zerlegte Eintrag gegen den Platzhalter nach einem Zerlegen-Fehler.
    if (rang_fremd, bool(fremd.get("segmente"))) > (rang_eigen, bool(eigen.get("segmente"))):
        sieger, anderer = fremd, eigen
    else:
        sieger, anderer = eigen, fremd
    segmente = [dict(s) for s in sieger.get("segmente", [])]
    index = {s["id"]: s for s in segmente}
    for s in anderer.get("segmente", []):
        if s["id"] in index:
            index[s["id"]]["verwendet"] = bool(index[s["id"]].get("verwendet")) or bool(s.get("verwendet"))
        else:
            segmente.append(dict(s))
    ergebnis = {**sieger, "segmente": segmente}
    fehlversuche = max(eigen.get("fehlversuche", 0), fremd.get("fehlversuche", 0))
    if fehlversuche:
        ergebnis["fehlversuche"] = fehlversuche
    return ergebnis


def zusammenfuehren(eigen: Zustand, fremd: Zustand) -> Zustand:
    clips = dict(eigen.clips)
    for clip_id, eintrag in fremd.clips.items():
        if clip_id not in clips:
            clips[clip_id] = eintrag
        elif RANG.get(eintrag.get("status"), 0) > RANG.get(clips[clip_id].get("status"), 0):
            clips[clip_id] = eintrag
    uploads = sorted(set(eigen.uploads) | set(fremd.uploads), key=lambda u: (_zeit(u), u))
    return Zustand(
        clips=clips,
        live_zuletzt=_je_schluessel(
            eigen.live_zuletzt, fremd.live_zuletzt, lambda a, b: a if _zeit(a) >= _zeit(b) else b
        ),
        meldungen=_je_schluessel(eigen.meldungen, fremd.meldungen, max),
        # Das Archiv arbeitet sich in die Vergangenheit vor: das fruehere Datum ist der weitere Stand.
        archiv_bis=_je_schluessel(
            eigen.archiv_bis, fremd.archiv_bis, lambda a, b: a if _zeit(a) <= _zeit(b) else b
        ),
        uploads=uploads,
        rankings=_je_schluessel(eigen.rankings, fremd.rankings, _hoeherer_ranking),
        bestof=_je_schluessel(eigen.bestof, fremd.bestof, _bestof_zusammen),
    )


def ordner_zusammenfuehren(eigen: Path, fremd: Path) -> Zustand:
    """Mischt den fremden Zustandsordner in den eigenen und schreibt das Ergebnis dorthin."""
    eigen, fremd = Path(eigen), Path(fremd)
    z = zusammenfuehren(zustand.laden(eigen), zustand.laden(fremd))
    zustand.speichern(z, eigen)
    # Token: der eigene Stand gewinnt (er wurde zuletzt erneuert); fehlt er, gilt der fremde.
    if not (eigen / "token.enc").exists() and (fremd / "token.enc").exists():
        shutil.copy2(fremd / "token.enc", eigen / "token.enc")
    # Freigabe-Marker: Vereinigung. Fertige Clips brauchen keinen Marker mehr; hat ihn ein Lauf
    # geloescht, soll ihn der fremde Stand nicht wiederbeleben.
    fremde_marker = fremd / "freigaben"
    ziel = eigen / "freigaben"
    if fremde_marker.is_dir():
        ziel.mkdir(exist_ok=True)
        for quelle in fremde_marker.iterdir():
            if quelle.is_file() and not (ziel / quelle.name).exists():
                shutil.copy2(quelle, ziel / quelle.name)
    if ziel.is_dir():
        for datei in list(ziel.iterdir()):
            if z.clips.get(datei.name, {}).get("status") in IM_POSTFACH:
                datei.unlink()
        if not any(ziel.iterdir()):
            ziel.rmdir()
    return z


def main() -> None:
    if len(sys.argv) != 3:
        print("Nutzung: python -m clips.zustand_merge <eigener_ordner> <fremder_ordner>", file=sys.stderr)
        raise SystemExit(2)
    ordner_zusammenfuehren(Path(sys.argv[1]), Path(sys.argv[2]))


if __name__ == "__main__":
    main()

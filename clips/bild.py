"""Bildpruefung der Momente: Standbilder des Clips gehen mit Titel und Transkript an ein Bildmodell,
das sagt, ob das Behauptete zu sehen ist und wann. Das Ergebnis korrigiert die Textbewertung."""

import base64
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

import requests

from clips.moment import LEITPLANKE_S, Bewertung, _zahl, transkript_mit_zeiten
from clips.sprachmodell import EINZEL_ZEITLIMIT_S, _anfrage_prompt

BILD_FRIST_S = 60  # Gesamtfrist der Bildpruefung je Clip
MAX_BILDER = 60
BILD_BREITE = 448
PUNKTE_UNSICHTBAR = 3  # Hoechstpunktzahl, wenn das Behauptete nicht zu sehen ist
VOR_MOMENT_S = 2.5  # so viel Szene mindestens vor dem sichtbaren Moment
NACH_MOMENT_S = 1.5  # so viel mindestens danach


@dataclass(frozen=True)
class BildBefund:
    sichtbar: bool
    was_man_sieht: str
    moment: float | None


def standbilder(quelle: Path, dauer: float, ffmpeg: str = "ffmpeg") -> list[tuple[float, bytes]]:
    """Ein Bild je Sekunde (Zeit = Bildmitte: 0.5, 1.5, ...), 448 px breit, hoechstens MAX_BILDER."""
    with tempfile.TemporaryDirectory(prefix="bilder-") as tmp:
        ordner = Path(tmp)
        ergebnis = subprocess.run(
            [ffmpeg, "-v", "error", "-ss", "0.5", "-i", str(quelle),
             "-vf", f"fps=1,scale={BILD_BREITE}:-2", "-q:v", "6", "-frames:v", str(MAX_BILDER),
             str(ordner / "b%03d.jpg")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if ergebnis.returncode != 0:
            raise RuntimeError(f"ffmpeg fehlgeschlagen: {ergebnis.stderr[-300:]}")
        dateien = sorted(ordner.glob("b*.jpg"))[:MAX_BILDER]
        bilder = [(i + 0.5, d.read_bytes()) for i, d in enumerate(dateien)]
    return [(t, daten) for t, daten in bilder if t <= dauer]


def pruefen(roh: object, dauer: float) -> BildBefund | None:
    """Gueltiger Befund oder None. sichtbar muss ein echter bool sein; ein Moment ausserhalb
    von 0 bis dauer oder ohne echte JSON-Zahl zaehlt als nicht gesetzt."""
    if not isinstance(roh, dict):
        return None
    sichtbar, was = roh.get("sichtbar"), roh.get("was_man_sieht")
    if not isinstance(sichtbar, bool) or not isinstance(was, str):
        return None
    moment = _zahl(roh.get("moment"))
    if moment is not None and not 0 <= moment <= dauer:
        moment = None
    return BildBefund(sichtbar, was.strip(), moment)


def _inhalt(clip: dict, bilder: list[tuple[float, bytes]]) -> list[dict]:
    worum = (clip.get("worum") or "").strip()
    text = (
        f'Twitch-Clip, Titel laut Ersteller: "{clip["titel"]}". Dauer {clip["dauer"]:.1f} s.\n'
        + (f"Die Textbewertung meint, worum es geht: {worum}\n" if worum else "")
        + f"Transkript mit Zeiten (Sekunden im Clip):\n{transkript_mit_zeiten(clip['woerter'])}\n\n"
        "Unten folgen Standbilder im Abstand von 1 s, jeweils mit der Sekunde davor. "
        "Prüfe nur anhand der Bilder: Passiert das, was der Titel oder die Textbewertung behauptet, "
        "sichtbar im Clip? "
        'Antworte nur mit JSON: {"sichtbar": true oder false, "was_man_sieht": "<ein Satz>", '
        '"moment": <Sekunde des sichtbaren Höhepunkts oder null>}'
    )
    inhalt: list[dict] = [{"type": "text", "text": text}]
    for sekunde, daten in bilder:
        inhalt.append({"type": "text", "text": f"Sekunde {sekunde:g}:"})
        url = "data:image/jpeg;base64," + base64.b64encode(daten).decode()
        inhalt.append({"type": "image_url", "image_url": {"url": url}})
    return inhalt


def pruefen_bild(
    clip: dict, bilder: list[tuple[float, bytes]], modelle: list[str], schluessel: str | None,
    frist_s: float | None = None, uhr=time.monotonic, session=None,
) -> BildBefund | None:
    """Erste gueltige Modellantwort. Nicht-200 und ungueltiges JSON: naechstes Modell. Je Anfrage
    hoechstens EINZEL_ZEITLIMIT_S, alle zusammen hoechstens frist_s (falls gesetzt)."""
    if not schluessel or not modelle or not bilder:
        return None
    http = session or requests
    ende = None if frist_s is None else uhr() + frist_s
    inhalt = _inhalt(clip, bilder)
    for modell in modelle:
        timeout = EINZEL_ZEITLIMIT_S
        if ende is not None:
            rest = ende - uhr()
            if rest <= 0:
                break
            timeout = min(EINZEL_ZEITLIMIT_S, rest)
        befund = pruefen(_anfrage_prompt(modell, inhalt, schluessel, http, timeout, uhr), clip["dauer"])
        if befund is not None:
            return befund
    return None


def anwenden(b: Bewertung, f: BildBefund | None, dauer: float) -> Bewertung:
    """Verrechnet den Bildbefund mit der Textbewertung (siehe Spec, Bildereignisse)."""
    if f is None:
        return b
    if not f.sichtbar:
        return replace(
            b, punkte=min(b.punkte, PUNKTE_UNSICHTBAR), verstaendlich=False,
            worum=f.was_man_sieht or b.worum,
        )
    if f.moment is None:
        return b
    moment = f.moment
    start = min(b.kontext_start, moment - VOR_MOMENT_S)
    if not b.begruendung.strip():
        start = max(start, moment - LEITPLANKE_S)
    start = max(start, 0.0)
    ende = min(max(b.reaktion_ende, moment + NACH_MOMENT_S), dauer)
    return replace(b, moment=moment, kontext_start=start, reaktion_ende=ende)


def verrechnen(
    clip: dict, b: Bewertung, bilder, modelle: list[str] | None, schluessel: str | None,
    frist_s: float | None = BILD_FRIST_S, uhr=time.monotonic, session=None, pruefer=pruefen_bild,
) -> tuple[Bewertung, BildBefund | None]:
    """Der gemeinsame Weg fuer Vorschlag, Einzelclip und Probelauf: Bildpruefung samt Verrechnung.
    bilder ist die Liste oder eine Funktion, die sie liefert (dann erst nach den Vorpruefungen
    aufgerufen). Jeder Fehler heisst: die Textbewertung bleibt, mit einer Zeile auf stderr."""
    if not schluessel or not modelle:
        return b, None
    try:
        liste = bilder() if callable(bilder) else bilder
        befund = pruefer(clip, liste, modelle, schluessel, frist_s=frist_s, uhr=uhr, session=session)
        return anwenden(b, befund, clip["dauer"]), befund
    except Exception as fehler:
        # Nur der Fehlertyp, nie Inhalte oder Schluessel.
        print(f"Bildpruefung fehlgeschlagen: {type(fehler).__name__}", file=sys.stderr)
        return b, None

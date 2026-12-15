"""Momentbewertung je Clip ueber Gratismodelle von OpenRouter: Punkte, Kurztitel und Zeitpunkte."""

import time
from dataclasses import dataclass

import requests

from clips.ranking_render import kurztitel_saeubern
from clips.sprachmodell import EINZEL_ZEITLIMIT_S, KATEGORIEN, _anfrage_prompt
from clips.untertitel import Wort

MOMENT_ZEITLIMIT_S = EINZEL_ZEITLIMIT_S  # je Anfrage (110 s), gleiche Zahl wie bei der Ueberschrift
GRUPPE = 5  # Clips je Modellaufruf
WIEDERHOLUNG_PAUSE_S = 20.0  # Pause vor der einen Wiederholung bei HTTP 429 oder 503
LEITPLANKE_S = 6.0  # so weit darf kontext_start hoechstens vor moment liegen (ohne Begruendung)
PAUSE_S = 0.7  # Pause zwischen Woertern, ab der das Transkript eine neue Zeile beginnt


@dataclass(frozen=True)
class Bewertung:
    punkte: int
    verstaendlich: bool
    worum: str
    kurztitel: str
    kategorie: str | None
    kontext_start: float
    moment: float
    reaktion_ende: float
    begruendung: str


def transkript_mit_zeiten(woerter: list[Wort], max_zeichen: int = 3000) -> str:
    """Zeilen "[7.5] Text"; neue Zeile bei Satzende oder Pause ueber PAUSE_S. Kuerzt an Zeilengrenzen."""
    zeilen: list[tuple[float, list[str]]] = []
    vorher: Wort | None = None
    for wort in woerter:
        neu = (
            vorher is None
            or vorher.text.rstrip().endswith((".", "!", "?"))
            or wort.start - vorher.ende > PAUSE_S
        )
        if neu:
            zeilen.append((wort.start, [wort.text]))
        else:
            zeilen[-1][1].append(wort.text)
        vorher = wort
    ergebnis: list[str] = []
    laenge = 0
    for start, teile in zeilen:
        zeile = f"[{start:.1f}] {' '.join(teile)}"
        laenge += len(zeile) + (1 if ergebnis else 0)
        if laenge > max_zeichen:
            break
        ergebnis.append(zeile)
    return "\n".join(ergebnis)


def _zahl(wert) -> float | None:
    """Nur echte JSON-Zahlen; bool und Texte (auch "10,0") sind keine Zahl."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return None
    return float(wert)


def pruefen(roh: object, dauer: float, titel: str, nur_zeiten: bool = False) -> Bewertung | None:
    """Gueltige Bewertung oder None. Ein widerspruechlicher Eintrag wird als Ganzes verworfen.
    Mit nur_zeiten zaehlen allein Zeiten und Reihenfolge samt Leitplanke; Punkte, Kurztitel und
    Worum sind dann nicht noetig (der Einzelclip braucht nur den Start) und fallen auf leere Werte."""
    if not isinstance(roh, dict):
        return None
    begruendung = roh.get("begruendung", "")
    if not isinstance(begruendung, str):
        if not nur_zeiten:
            return None
        begruendung = ""
    punkte, verstaendlich, worum, sauber = 0, False, "", ""
    if not nur_zeiten:
        punkte = roh.get("punkte")
        if isinstance(punkte, bool) or not isinstance(punkte, int) or not 1 <= punkte <= 10:
            return None
        verstaendlich = roh.get("verstaendlich")
        worum = roh.get("worum")
        kurztitel = roh.get("kurztitel")
        if not isinstance(verstaendlich, bool) or not isinstance(worum, str):
            return None
        if not isinstance(kurztitel, str):
            return None
        sauber = kurztitel_saeubern(kurztitel)
        if (
            sauber == "Moment"
            or "…" in sauber
            or not 2 <= len(sauber.split()) <= 4
            or sauber.lower() == titel.strip().lower()
        ):
            return None
    start, moment, ende = (_zahl(roh.get(k)) for k in ("kontext_start", "moment", "reaktion_ende"))
    if start is None or moment is None or ende is None:
        return None
    if not 0 <= start <= moment <= ende <= dauer:
        return None
    if moment - start > LEITPLANKE_S and not begruendung.strip():
        start = moment - LEITPLANKE_S
    kategorie = roh.get("kategorie")
    if not (isinstance(kategorie, str) and kategorie in KATEGORIEN):
        kategorie = None
    return Bewertung(
        punkte, verstaendlich, worum.strip(), sauber, kategorie, start, moment, ende, begruendung.strip()
    )


def _prompt(clips: list[dict], name: str, quelle: str = "twitch") -> str:
    kategorien = ", ".join(f'"{k}" ({beschr})' for k, beschr in KATEGORIEN.items())
    ranking = f"Top 5 {name} Momente" if name else "Top 5 Streamer-Momente"
    youtube = quelle == "youtube"
    titel_name = "Videotitel" if youtube else "Twitch-Titel"
    material = "Ausschnitte aus einem YouTube-Best-of" if youtube else "Twitch-Clips"
    eintraege = "\n".join(
        f'ID {c["id"]}\n'
        f'{titel_name}: {c["titel"]}\n'
        f'Dauer: {c["dauer"]:.1f} s\n'
        f'Lautheitsspitzen (Sekunden): {[round(s, 1) for s in c.get("spitzen", [])]}\n'
        f'Transkript mit Zeiten (Sekunden im Clip):\n{transkript_mit_zeiten(c["woerter"])}\n'
        for c in clips
    )
    return (
        f'Du bist Redakteur für deutsche TikTok-Videos der Reihe "{ranking}". '
        f"Du bewertest {material} und bestimmst, wo der Moment im Clip liegt.\n\n"
        "Maßstab für punkte (1 bis 10): Wie gut passt der Clip in ein solches Top 5? "
        "Gut ist, was witzig oder stark ist, ohne Vorwissen verständlich ist und einen klar "
        "erkennbaren Höhepunkt hat. Ein bloßer Satz wie \"Korko zockt sich in Grund und Boden\" "
        "ist schwach. Bewerte die Stärke des Moments an sich, unabhängig von der Kategorie.\n\n"
        "Felder je Clip:\n"
        "- punkte: ganze Zahl 1 bis 10.\n"
        "- verstaendlich: true oder false, ob der Clip ohne Vorwissen verständlich ist.\n"
        "- worum: ein Satz, worum es im Clip geht.\n"
        "- kurztitel: 2 bis 4 Wörter, höchstens 32 Zeichen, benennt den Moment witzig, kein Zitatfetzen, "
        f'nicht der {titel_name}. Beispiele: "Koffeinfreier Kaffee", "Pizza Ananas", '
        '"Kein Spotify Premium", "Kleine Trinkpause".\n'
        f"- kategorie: eine von {kategorien} oder null, wenn keine passt.\n"
        "- kontext_start: Sekunde im Clip, ab der man den Moment versteht (Beginn der Szene).\n"
        "- moment: Sekunde des Höhepunkts selbst, also des Ereignisses, nicht der Reaktion darauf.\n"
        "- reaktion_ende: Sekunde, an der die erste Reaktion auf den Moment endet.\n"
        "- begruendung: ein kurzer Satz, warum kontext_start mehr als 6 Sekunden vor moment liegt "
        "(zum Beispiel weil der Anlauf erzählt wird); sonst leerer Text.\n"
        "Es gilt kontext_start <= moment <= reaktion_ende <= Dauer. Alle Zeiten sind JSON-Zahlen "
        "mit Punkt als Dezimaltrenner.\n\n"
        "Bildereignisse: Oft ist der Moment etwas, das man sieht, und im Ton steht nur die "
        "Reaktion. Der sichtbare Auslöser liegt meist kurz vor der ersten lauten Reaktion "
        "(siehe Lautheitsspitzen). kontext_start beginnt dort, wo die Szene beginnt, die zum "
        "Moment führt, und nicht beim Anfang des Clips, wenn davor nur Leerlauf ist.\n"
        'Beispiel "Man bremst nicht": Bis 7,5 s ist Leerlauf, bei "Wir sind wieder falsch" '
        "beginnt die Szene, der Sturz passiert bei 10 s, die Reaktion \"Oh mein Gott\" kommt "
        "bei 11,5 s. Richtig: kontext_start 7.5, moment 10.0, reaktion_ende 13.0.\n"
        "Beispiel Mew: Das Ziehen der Karte ist im Bild und muss im Fenster liegen, auch wenn "
        "im Ton erst die Reaktion danach zu hören ist. Beginnt das Fenster zu spät, fehlt der "
        "Auslöser.\n\n"
        'Antworte nur mit JSON in der Form {"<id>": {"punkte": 8, "verstaendlich": true, '
        '"worum": "<satz>", "kurztitel": "<text>", "kategorie": "<schluessel oder null>", '
        '"kontext_start": 0.0, "moment": 0.0, "reaktion_ende": 0.0, "begruendung": ""}}, '
        "ohne weiteren Text.\n\n"
        f"Clips:\n{eintraege}"
    )


def bewerten(
    clips: list[dict], modelle: list[str], schluessel: str | None, session=None,
    frist_s: float | None = None, uhr=time.monotonic, name: str = "", nur_zeiten: bool = False,
    quelle: str = "twitch", pause_s: float = WIEDERHOLUNG_PAUSE_S, schlafen=time.sleep,
) -> dict[str, Bewertung] | None:
    """Je gueltigem Clip-ID eine Bewertung; ungueltige Clips fehlen. None, wenn kein Modell
    gueltiges JSON lieferte (oder kein Schluessel da ist). Je GRUPPE Clips ein Aufruf; das erste
    Modell mit gueltigem JSON zaehlt. Bei HTTP 429 oder 503 wird dasselbe Modell einmal nach pause_s
    wiederholt. quelle "youtube" formuliert den Prompt fuer Best-of-Segmente. nur_zeiten: siehe pruefen. Alle Anfragen zusammen dauern hoechstens frist_s (falls gesetzt)."""
    if not schluessel or not clips:
        return None
    http = session or requests
    ende = None if frist_s is None else uhr() + frist_s
    ergebnis: dict[str, Bewertung] = {}
    json_erhalten = False
    for i in range(0, len(clips), GRUPPE):
        gruppe = clips[i : i + GRUPPE]
        prompt = _prompt(gruppe, name, quelle)
        for modell in modelle:
            timeout = MOMENT_ZEITLIMIT_S
            pause = pause_s
            if ende is not None:
                rest = ende - uhr()
                if rest <= 0:
                    break
                timeout = min(MOMENT_ZEITLIMIT_S, rest)
                if rest <= pause_s + 15:
                    pause = 0.0  # die Frist reicht fuer Pause und zweite Anfrage nicht
            roh = _anfrage_prompt(modell, prompt, schluessel, http, timeout, pause_s=pause, schlafen=schlafen)
            if roh is None:
                continue
            json_erhalten = True
            for clip in gruppe:
                bewertung = pruefen(roh.get(str(clip["id"])), clip["dauer"], clip["titel"], nur_zeiten)
                if bewertung:
                    ergebnis[clip["id"]] = bewertung
            break
    return ergebnis if json_erhalten else None

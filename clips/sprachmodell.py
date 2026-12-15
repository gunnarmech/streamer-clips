"""Anfragen an Gratismodelle von OpenRouter: gemeinsame Anfrage mit harter Frist und Ueberschrift je Einzelclip."""

import json
import logging
import re
import time

import requests

from clips.ranking_render import kurztitel_saeubern
from clips.schnitt import _lesbar

log = logging.getLogger(__name__)

URL = "https://openrouter.ai/api/v1/chat/completions"
EINZEL_ZEITLIMIT_S = 110  # je Anfrage (Ueberschrift, Moment): gemessen braucht das zweite Gratismodell 72 bis 102 s
UEBERSCHRIFT_FRIST_S = 120

KATEGORIEN: dict[str, str] = {
    "rage": "ausrasten, schreien, wütend",
    "lost": "komisch, peinlich, verwirrt, aus dem Zusammenhang",
    "lachflash": "unkontrolliertes Lachen",
    "fails": "etwas geht schief, Missgeschick",
}


def _json_lesen(inhalt: str) -> dict | None:
    text = inhalt.strip()
    zaun = re.match(r"^```[a-zA-Z]*\s*(.*?)\s*```$", text, re.DOTALL)
    if zaun:
        text = zaun.group(1)
    try:
        roh = json.loads(text)
    except ValueError:
        return None
    return roh if isinstance(roh, dict) else None


class _FristAbgelaufen(Exception):
    pass


def _body_lesen(antwort, ende: float, uhr) -> bytes:
    """Liest den Body in Stuecken und prueft nach jedem die Uhr. OpenRouter sendet sofort Leerraum
    als Keepalive; deshalb bricht requests' timeout (je Lesevorgang) eine lahme Anfrage nie ab."""
    teile = []
    for stueck in antwort.iter_content(chunk_size=None):
        teile.append(stueck)
        if uhr() > ende:
            raise _FristAbgelaufen
    return b"".join(teile)


WIEDERHOLBAR = (429, 503)  # Gratismodelle melden Last so; nach kurzer Pause klappt es oft


def _einmal(
    modell: str, inhalt: str | list, schluessel: str, http, timeout: float, uhr
) -> tuple[dict | None, bool]:
    """Eine Anfrage; (Ergebnis, ob eine Wiederholung nach Pause sinnvoll ist)."""
    ende = uhr() + timeout
    antwort = None
    try:
        antwort = http.post(
            URL,
            headers={"Authorization": f"Bearer {schluessel}"},
            json={"model": modell, "messages": [{"role": "user", "content": inhalt}]},
            timeout=timeout,
            stream=True,
        )
        if antwort.status_code != 200:
            log.warning("Modell %s: HTTP %s", modell, antwort.status_code)
            return None, antwort.status_code in WIEDERHOLBAR
        daten = json.loads(_body_lesen(antwort, ende, uhr))
        return _json_lesen(daten["choices"][0]["message"]["content"]), False
    except _FristAbgelaufen:
        log.warning("Modell %s: Frist ueberschritten", modell)
        return None, False
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as fehler:
        # Nur der Fehlertyp, nie Text der Antwort oder der Anfrage (Schluessel).
        log.warning("Modell %s: %s", modell, type(fehler).__name__)
        return None, False
    finally:
        if antwort is not None:
            antwort.close()


def _anfrage_prompt(
    modell: str, inhalt: str | list, schluessel: str, http, timeout: float, uhr=time.monotonic,
    pause_s: float = 0.0, schlafen=time.sleep,
) -> dict | None:
    """Eine Anfrage; timeout ist die harte Gesamtfrist (auch fuer den Verbindungsaufbau).
    inhalt ist ein Prompt-Text oder eine fertige content-Liste (Text und Bilder).
    Mit pause_s > 0 wird bei HTTP 429 oder 503 einmal nach der Pause dasselbe Modell gefragt."""
    roh, wiederholen = _einmal(modell, inhalt, schluessel, http, timeout, uhr)
    if roh is None and wiederholen and pause_s > 0:
        schlafen(pause_s)
        roh, _ = _einmal(modell, inhalt, schluessel, http, timeout, uhr)
    return roh


def _woerter_mit_buchstaben(text: str) -> int:
    return sum(1 for w in text.split() if sum(c.isalpha() for c in w) >= 3)


def ueberschrift_rueckfall(titel: str) -> str | None:
    """Twitch-Titel als Ueberschrift, wenn er kurz genug und nicht nichtssagend ist."""
    sauber = _lesbar(titel)
    if not sauber or len(sauber) > 32 or _woerter_mit_buchstaben(sauber) < 2:
        return None
    return sauber


def _ueberschrift_prompt(titel: str, text: str, name: str) -> str:
    return (
        f"Schreibe eine TikTok-Überschrift für einen Clip von {name}. "
        "Sie hat 2 bis 4 Wörter, ist witzig und konkret, "
        'zum Beispiel "Trymacs Feinschmecker" oder "Kein Spotify Premium", '
        "und ist nicht der Twitch-Titel.\n\n"
        'Antworte nur mit JSON in der Form {"ueberschrift": "<text>"}, ohne weiteren Text.\n\n'
        f"Twitch-Titel: {titel}\nTranskript: {(text or '')[:600]}\n"
    )


def _ueberschrift_pruefen(roh: dict | None, titel: str) -> str | None:
    wert = roh.get("ueberschrift") if roh else None
    if not isinstance(wert, str):
        return None
    sauber = kurztitel_saeubern(wert)
    if (
        sauber == "Moment"
        or "…" in sauber
        or len(sauber) > 32
        or not 2 <= len(sauber.split()) <= 4
        or sauber.lower() == titel.strip().lower()
    ):
        return None
    return sauber


def ueberschrift(
    titel: str, text: str, name: str, modelle: list[str], schluessel: str | None, session=None,
    uhr=time.monotonic,
) -> str | None:
    """Ueberschrift fuer einen Einzelclip: erste gueltige Modellantwort, sonst der Titel-Rueckfall.
    Alle Anfragen zusammen dauern hoechstens UEBERSCHRIFT_FRIST_S; danach sofort der Rueckfall."""
    if schluessel:
        http = session or requests
        prompt = _ueberschrift_prompt(titel, text, name)
        ende = uhr() + UEBERSCHRIFT_FRIST_S
        for modell in modelle:
            rest = ende - uhr()
            if rest <= 0:
                break
            roh = _anfrage_prompt(modell, prompt, schluessel, http, min(EINZEL_ZEITLIMIT_S, rest))
            gueltig = _ueberschrift_pruefen(roh, titel)
            if gueltig:
                return gueltig
    return ueberschrift_rueckfall(titel)


BESTOF_TITEL_MAX = 60


def bestof_titel(
    videotitel: str, name: str, modelle: list[str], schluessel: str | None, session=None
) -> str | None:
    """Rankingtitel "Top 5 {name} ..." (hoechstens 60 Zeichen) aus dem Videotitel; sonst None."""
    if not schluessel:
        return None
    http = session or requests
    prompt = (
        f"Schreibe den Titel eines TikTok-Rankings mit den besten Momenten von {name}. "
        f'Er beginnt mit "Top 5 {name}", hat höchstens {BESTOF_TITEL_MAX} Zeichen und ist '
        "konkret und neugierig machend.\n\n"
        'Antworte nur mit JSON in der Form {"titel": "<text>"}, ohne weiteren Text.\n\n'
        f"Titel des Quellvideos: {videotitel}\n"
    )
    for modell in modelle:
        roh = _anfrage_prompt(modell, prompt, schluessel, http, EINZEL_ZEITLIMIT_S)
        wert = roh.get("titel") if roh else None
        if isinstance(wert, str):
            sauber = " ".join(wert.split())
            if sauber.startswith("Top 5 ") and len(sauber) <= BESTOF_TITEL_MAX:
                return sauber
    return None

"""Kategorie und Kurztitel je Clip ueber Gratismodelle von OpenRouter, mit Rueckfall ohne Modell."""

import json
import logging
import re
import time

import requests

from clips.ranking_render import kurztitel_saeubern
from clips.schnitt import _lesbar

log = logging.getLogger(__name__)

URL = "https://openrouter.ai/api/v1/chat/completions"
ZEITLIMIT_S = 60
EINZEL_ZEITLIMIT_S = 90  # je Anfrage bei Einzelclips (Ueberschrift, Moment): das zweite Gratismodell braucht ~100 s
UEBERSCHRIFT_FRIST_S = 120

KATEGORIEN: dict[str, str] = {
    "rage": "ausrasten, schreien, wütend",
    "lost": "komisch, peinlich, verwirrt, aus dem Zusammenhang",
    "lachflash": "unkontrolliertes Lachen",
    "fails": "etwas geht schief, Missgeschick",
}

SCHLUESSELWOERTER: dict[str, tuple[str, ...]] = {
    "rage": ("rage", "ausraster", "wut", "schreit"),
    "lost": ("lost",),
    "lachflash": ("lachflash", "lachen", "lol"),
    "fails": ("fail",),
}


def _prompt(clips: list[dict]) -> str:
    kategorien = "\n".join(f'- "{k}": {beschr}' for k, beschr in KATEGORIEN.items())
    eintraege = "\n".join(
        f'ID {c["id"]}\nTwitch-Titel: {c["titel"]}\nTranskript: {(c.get("text") or "")[:600]}\n'
        for c in clips
    )
    return (
        "Du bist Redakteur für deutsche TikTok-Clip-Rankings.\n"
        "Ordne jeden Clip einer Kategorie zu oder null, wenn keine passt:\n"
        f"{kategorien}\n\n"
        "Gib zu jedem Clip einen witzigen deutschen Kurztitel mit 2 bis 4 Wörtern. "
        "Er darf nicht der Twitch-Titel sein. "
        'Beispiele guter Kurztitel: "Koffeinfreier Kaffee", "Pizza Ananas", '
        '"Kein Spotify Premium", "Kleine Trinkpause".\n\n'
        'Antworte nur mit JSON in der Form {"<id>": {"kategorie": "<schluessel oder null>", '
        '"kurztitel": "<text>"}}, ohne weiteren Text.\n\n'
        f"Clips:\n{eintraege}"
    )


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


def _anfrage(modell: str, clips: list[dict], schluessel: str, http) -> dict | None:
    return _anfrage_prompt(modell, _prompt(clips), schluessel, http)


def _anfrage_prompt(
    modell: str, prompt: str, schluessel: str, http, timeout: float = ZEITLIMIT_S
) -> dict | None:
    try:
        antwort = http.post(
            URL,
            headers={"Authorization": f"Bearer {schluessel}"},
            json={"model": modell, "messages": [{"role": "user", "content": prompt}]},
            timeout=timeout,
        )
        if antwort.status_code != 200:
            log.warning("Modell %s: HTTP %s", modell, antwort.status_code)
            return None
        return _json_lesen(antwort.json()["choices"][0]["message"]["content"])
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as fehler:
        # Nur der Fehlertyp, nie Text der Antwort oder der Anfrage (Schluessel).
        log.warning("Modell %s: %s", modell, type(fehler).__name__)
        return None


def _rueckfall(clip: dict) -> dict:
    heu = f'{clip.get("titel", "")} {clip.get("text", "")}'.lower()
    kategorie = next(
        (k for k, woerter in SCHLUESSELWOERTER.items() if any(w in heu for w in woerter)), None
    )
    return {"kategorie": kategorie, "kurztitel": kurztitel_saeubern(clip.get("titel", ""))}


def _modell_eintrag(roh, clip: dict) -> dict | None:
    if not isinstance(roh, dict):
        return None
    kategorie = roh.get("kategorie")
    if not (isinstance(kategorie, str) and kategorie in KATEGORIEN):
        kategorie = None
    kurztitel = roh.get("kurztitel")
    sauber = kurztitel_saeubern(kurztitel) if isinstance(kurztitel, str) else ""
    if sauber in ("", "Moment"):
        sauber = kurztitel_saeubern(clip.get("titel", ""))
    return {"kategorie": kategorie, "kurztitel": sauber}


def einschaetzen(
    clips: list[dict], modelle: list[str], schluessel: str | None, session=None
) -> dict[str, dict]:
    """Je Clip-ID {"kategorie": str | None, "kurztitel": str}. Fehlende Werte kommen aus dem Rueckfall."""
    ergebnis: dict[str, dict] = {}
    if schluessel and clips:
        http = session or requests
        for modell in modelle:
            roh = _anfrage(modell, clips, schluessel, http)
            if roh is None:
                continue
            for clip in clips:
                eintrag = _modell_eintrag(roh.get(str(clip["id"])), clip)
                if eintrag:
                    ergebnis[clip["id"]] = eintrag
            break
    for clip in clips:
        ergebnis.setdefault(clip["id"], _rueckfall(clip))
    return ergebnis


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

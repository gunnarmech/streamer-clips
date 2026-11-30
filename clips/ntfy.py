import requests


def senden(
    kanal: str,
    titel: str,
    text: str,
    *,
    klick: str | None = None,
    anhang: str | None = None,
    knopf: tuple[str, str] | None = None,
    session=None,
) -> None:
    daten: dict = {"topic": kanal, "title": titel, "message": text}
    if klick:
        daten["click"] = klick
    if anhang:
        daten["attach"] = anhang
    if knopf:
        beschriftung, url = knopf
        daten["actions"] = [
            {"action": "http", "label": beschriftung, "url": url, "method": "POST", "clear": True}
        ]
    http = session or requests
    try:
        antwort = http.post("https://ntfy.sh", json=daten, timeout=30)
        antwort.raise_for_status()
    except requests.RequestException as fehler:
        # Kanalname und URL nie in die Meldung aufnehmen.
        status = getattr(getattr(fehler, "response", None), "status_code", None)
        raise RuntimeError(f"ntfy-Versand fehlgeschlagen (Status {status})") from None

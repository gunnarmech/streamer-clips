"""TikTok Content Posting API: Token erneuern und Video ins Postfach (Entwurf) legen."""

from pathlib import Path

import requests

BASIS = "https://open.tiktokapis.com"
TIMEOUT = 60


def erneuern(client_key: str, client_secret: str, refresh_token: str, session=None) -> dict:
    http = session or requests
    antwort = http.post(
        f"{BASIS}/v2/oauth/token/",
        data={
            "client_key": client_key, "client_secret": client_secret,
            "grant_type": "refresh_token", "refresh_token": refresh_token,
        },
        timeout=TIMEOUT,
    )
    try:
        daten = antwort.json()
    except ValueError:
        daten = {}
    if not isinstance(daten, dict) or not daten.get("access_token"):
        # Nur Fehlercode und Beschreibung nennen, nie die Antwort oder gesendete Werte.
        code = daten.get("error", "unbekannt") if isinstance(daten, dict) else "unbekannt"
        text = daten.get("error_description", "") if isinstance(daten, dict) else ""
        raise RuntimeError(
            f"Token-Erneuerung fehlgeschlagen (Status {antwort.status_code}): {code} {text}".strip()
        )
    return daten


def inbox_upload(access_token: str, pfad: Path, session=None) -> str:
    http = session or requests
    daten = Path(pfad).read_bytes()
    n = len(daten)
    antwort = http.post(
        f"{BASIS}/v2/post/publish/inbox/video/init/",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        json={"source_info": {
            "source": "FILE_UPLOAD", "video_size": n, "chunk_size": n, "total_chunk_count": 1,
        }},
        timeout=TIMEOUT,
    )
    try:
        roh = antwort.json()
    except ValueError:
        roh = {}
    fehler = roh.get("error") or {}
    if fehler.get("code") != "ok":
        raise RuntimeError(
            f"TikTok-Init fehlgeschlagen: {fehler.get('code', antwort.status_code)} "
            f"{fehler.get('message', '')}".strip()
        )
    init = roh.get("data") or {}
    put = http.put(
        init["upload_url"],
        data=daten,
        headers={"Content-Type": "video/mp4", "Content-Range": f"bytes 0-{n - 1}/{n}"},
        timeout=300,
    )
    if put.status_code >= 400:
        raise RuntimeError(f"TikTok-Datenupload fehlgeschlagen (Status {put.status_code})")
    return init["publish_id"]

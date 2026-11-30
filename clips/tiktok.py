"""TikTok Content Posting API: Token erneuern und Video ins Postfach (Entwurf) legen."""

from pathlib import Path

import requests

BASIS = "https://open.tiktokapis.com"
TIMEOUT = 60
MAX_BYTES = 64 * 1024 * 1024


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


def _fehlertext(roh: dict, antwort) -> str:
    fehler = roh.get("error") or {}
    return f"{fehler.get('code', antwort.status_code)} {fehler.get('message', '')}".strip()


def inbox_upload(access_token: str, pfad: Path, session=None) -> str:
    http = session or requests
    pfad = Path(pfad)
    n = pfad.stat().st_size
    if n > MAX_BYTES:
        raise RuntimeError(f"Video zu gross fuer den Upload ({n // (1024 * 1024)} MB, erlaubt 64 MB)")
    daten = pfad.read_bytes()
    try:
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
    except requests.RequestException:
        # Der Ausnahmetext kann URLs enthalten; nie weiterreichen.
        raise RuntimeError("TikTok-Init: Verbindung fehlgeschlagen") from None
    try:
        roh = antwort.json()
    except ValueError:
        roh = {}
    if not isinstance(roh, dict):
        roh = {}
    fehler = roh.get("error") or {}
    if fehler.get("code") != "ok":
        raise RuntimeError(f"TikTok-Init fehlgeschlagen: {_fehlertext(roh, antwort)}")
    init = roh.get("data") or {}
    upload_url, publish_id = init.get("upload_url"), init.get("publish_id")
    if not upload_url or not publish_id:
        raise RuntimeError("TikTok-Init ohne upload_url oder publish_id")
    try:
        put = http.put(
            upload_url,
            data=daten,
            headers={"Content-Type": "video/mp4", "Content-Range": f"bytes 0-{n - 1}/{n}"},
            timeout=300,
        )
    except requests.RequestException:
        # Die signierte upload_url steht im Ausnahmetext und darf nicht in Meldungen landen.
        raise RuntimeError("TikTok-Datenupload: Verbindung fehlgeschlagen") from None
    if put.status_code >= 400:
        raise RuntimeError(f"TikTok-Datenupload fehlgeschlagen (Status {put.status_code})")
    return publish_id


def status_detail(access_token: str, publish_id: str, session=None) -> tuple[str, str]:
    """Fragt den Stand eines Uploads ab: (status, fail_reason)."""
    http = session or requests
    try:
        antwort = http.post(
            f"{BASIS}/v2/post/publish/status/fetch/",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json; charset=UTF-8",
            },
            json={"publish_id": publish_id},
            timeout=TIMEOUT,
        )
    except requests.RequestException:
        raise RuntimeError("TikTok-Status: Verbindung fehlgeschlagen") from None
    try:
        roh = antwort.json()
    except ValueError:
        roh = {}
    if not isinstance(roh, dict):
        roh = {}
    if (roh.get("error") or {}).get("code") != "ok":
        raise RuntimeError(f"TikTok-Status fehlgeschlagen: {_fehlertext(roh, antwort)}")
    daten = roh.get("data") or {}
    return str(daten.get("status", "")), str(daten.get("fail_reason", ""))


def status(access_token: str, publish_id: str, session=None) -> str:
    return status_detail(access_token, publish_id, session)[0]

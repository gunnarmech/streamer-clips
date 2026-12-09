from datetime import datetime, timezone

import requests

from clips.modell import Clip

HELIX = "https://api.twitch.tv/helix"
TOKEN_URL = "https://id.twitch.tv/oauth2/token"
TIMEOUT = 30


def _rfc3339(zeit: datetime) -> str:
    return zeit.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Twitch:
    def __init__(self, client_id: str, client_secret: str, session: requests.Session | None = None):
        # Leerraum und BOM (PowerShell-Pipe) aus Secrets fuehren sonst zu "invalid client".
        self._client_id = client_id.strip().lstrip("\ufeff").strip()
        self._client_secret = client_secret.strip().lstrip("\ufeff").strip()
        self._session = session or requests.Session()
        self._token: str | None = None

    def _hole_token(self) -> str:
        antwort = self._session.post(
            TOKEN_URL,
            data={
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "grant_type": "client_credentials",
            },
            timeout=TIMEOUT,
        )
        if not antwort.ok:
            # Twitchs Begruendung ist ein fester Text ("invalid client"); Zugangsdaten nie in die Meldung.
            try:
                grund = str(antwort.json().get("message", ""))[:80]
            except ValueError:
                grund = ""
            zusatz = f": {grund}" if grund else ""
            raise RuntimeError(f"Twitch-Token konnte nicht geholt werden (HTTP {antwort.status_code}{zusatz})")
        self._token = antwort.json()["access_token"]
        return self._token

    def _get(self, pfad: str, params: dict) -> dict:
        for versuch in range(2):
            token = self._token or self._hole_token()
            antwort = self._session.get(
                f"{HELIX}{pfad}",
                params=params,
                headers={"Client-Id": self._client_id, "Authorization": f"Bearer {token}"},
                timeout=TIMEOUT,
            )
            if antwort.status_code == 401 and versuch == 0:
                self._token = None
                continue
            if not antwort.ok:
                raise RuntimeError(f"Twitch-Anfrage {pfad} fehlgeschlagen (HTTP {antwort.status_code})")
            return antwort.json()
        raise RuntimeError(f"Twitch-Anfrage {pfad} nicht autorisiert")

    def user_id(self, login: str) -> str:
        daten = self._get("/users", {"login": login})["data"]
        if not daten:
            raise ValueError(f"Twitch-Kanal nicht gefunden: {login}")
        return daten[0]["id"]

    def is_live(self, login: str) -> bool:
        return bool(self._get("/streams", {"user_login": login})["data"])

    def clips(self, broadcaster_id: str, login: str, start: datetime, ende: datetime,
              limit: int = 100) -> list[Clip]:
        ergebnis: list[Clip] = []
        cursor = None
        while len(ergebnis) < limit:
            params = {
                "broadcaster_id": broadcaster_id,
                "started_at": _rfc3339(start),
                "ended_at": _rfc3339(ende),
                "first": 100,
            }
            if cursor:
                params["after"] = cursor
            antwort = self._get("/clips", params)
            for eintrag in antwort["data"]:
                ergebnis.append(Clip(
                    id=eintrag["id"],
                    url=eintrag["url"],
                    broadcaster_login=login,
                    title=eintrag["title"],
                    view_count=eintrag["view_count"],
                    created_at=datetime.fromisoformat(eintrag["created_at"].replace("Z", "+00:00")),
                    duration=float(eintrag["duration"]),
                    video_id=eintrag.get("video_id") or None,
                    vod_offset=eintrag.get("vod_offset"),
                    thumbnail_url=eintrag["thumbnail_url"],
                ))
            cursor = antwort.get("pagination", {}).get("cursor")
            if not cursor or not antwort["data"]:
                break
        return ergebnis[:limit]

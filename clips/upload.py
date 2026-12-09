"""Upload freigegebener Clips ins TikTok-Postfach (nur Entwurf, nie Direct Post)."""

import re
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import requests
from cryptography.fernet import InvalidToken

from clips import suche, tiktok, tokenablage, zustand
from clips.config import Config, load_config
from clips.zustand import BERLIN, Zustand

ENV_NAMEN = (
    "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_START",
    "ZUSTAND_KEY", "NTFY_KANAL", "ZUSTAND_DIR",
)
CLIP_ID_MUSTER = re.compile(r"[A-Za-z0-9_-]+")
POSTFACH = ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE")
WARTE_GESAMT = 120
WARTE_TAKT = 10

StatusAbfrage = Callable[[str, str], tuple[str, str]]


def _einmal(holen: Callable[[], str]) -> Callable[[], str]:
    """Holt den Zugriffstoken hoechstens einmal je Lauf (jede Erneuerung ersetzt das Paar)."""
    cache: list[str] = []

    def hol() -> str:
        if not cache:
            cache.append(holen())
        return cache[0]

    return hol


def _frei_ab(z: Zustand, now: datetime, cfg: Config) -> str | None:
    """Uhrzeit (Berlin), ab der wieder hochgeladen werden darf; None, wenn das Limit nicht greift."""
    grenze = now - timedelta(hours=24)
    letzte = sorted(u for u in map(datetime.fromisoformat, z.uploads) if u > grenze)
    if len(letzte) < cfg.tiktok_limit_24h:
        return None
    return (letzte[0] + timedelta(hours=24)).astimezone(BERLIN).strftime("%H:%M")


def abwarten(
    abfrage: Callable[[], tuple[str, str]], warten: Callable[[float], None],
    gesamt: int = WARTE_GESAMT, takt: int = WARTE_TAKT,
) -> tuple[str, str]:
    """Fragt bis zu `gesamt` Sekunden im `takt` nach. Ergebnis: (status, fail_reason).

    Status ist SEND_TO_USER_INBOX, PUBLISH_COMPLETE, FAILED oder "OFFEN" nach Ablauf der Zeit.
    Abfragefehler (Netz, Rate-Limit) gelten als "noch offen".
    """
    verstrichen = 0
    while True:
        try:
            status, grund = abfrage()
        except Exception:
            status, grund = "", ""
        if status in POSTFACH or status == "FAILED":
            return status, grund
        if verstrichen >= gesamt:
            return "OFFEN", ""
        warten(takt)
        verstrichen += takt


def nachpruefen(
    z: Zustand, token_holen: Callable[[], str], status_abfrage: StatusAbfrage,
    hinweis: Callable[[str, str], None],
) -> None:
    """Schliesst Eintraege im Stand "verarbeitung" aus frueheren Laeufen ab (eine Abfrage je Clip)."""
    for clip_id, eintrag in z.clips.items():
        if eintrag.get("status") != "verarbeitung" or not eintrag.get("publish_id"):
            continue
        titel = eintrag.get("titel", clip_id)
        try:
            status, grund = status_abfrage(token_holen(), eintrag["publish_id"])
        except Exception as fehler:
            hinweis(f"Nachpruefung fehlgeschlagen: {titel}", type(fehler).__name__)
            continue
        if status in POSTFACH:
            eintrag["status"] = "hochgeladen"
            eintrag.pop("publish_id", None)
            eintrag.pop("upload_zeit", None)
            hinweis(f"Im TikTok-Postfach: {titel}", clip_id)
        elif status == "FAILED":
            eintrag["status"] = "gemeldet"
            eintrag.pop("publish_id", None)
            zeit = eintrag.pop("upload_zeit", None)
            if zeit in z.uploads:
                z.uploads.remove(zeit)  # zaehlt nicht ins Limit
            hinweis(f"TikTok hat den Upload verworfen: {titel}", grund or "ohne Grund")


def _clip_hochladen(
    clip_id: str, z: Zustand, now: datetime, cfg: Config,
    token_holen: Callable[[], str],
    laden: Callable[[str], Path],
    upload: Callable[[str, Path], str],
    status_abfrage: StatusAbfrage,
    hinweis: Callable[[str, str], None],
    warten: Callable[[float], None],
) -> str:
    """Verarbeitet einen Clip. Gibt "limit" zurueck, wenn das 24-h-Limit ihn zurueckhaelt."""
    eintrag = z.clips.get(clip_id)
    if eintrag is None:
        hinweis("Clip nicht gefunden", clip_id)
        return "erledigt"
    titel = eintrag.get("titel", clip_id)
    if eintrag.get("status") == "verworfen":
        hinweis("Verworfen", titel)
        return "erledigt"
    if eintrag.get("status") == "hochgeladen":
        hinweis("Schon im Postfach", titel)
        return "erledigt"
    if eintrag.get("status") == "verarbeitung":
        hinweis("Schon unterwegs", titel)
        return "erledigt"
    if _frei_ab(z, now, cfg) is not None:
        return "limit"
    try:
        pfad = laden(clip_id)
        token = token_holen()
        publish_id = upload(token, pfad)
    except Exception as fehler:
        hinweis(f"Upload fehlgeschlagen: {titel}", f"{type(fehler).__name__}: {str(fehler)[:200]}")
        return "erledigt"
    status, grund = abwarten(lambda: status_abfrage(token, publish_id), warten)
    if status in POSTFACH:
        eintrag["status"] = "hochgeladen"
        z.uploads.append(now.isoformat())
        hinweis(f"Im TikTok-Postfach: {titel}", clip_id)
    elif status == "FAILED":
        hinweis(f"TikTok hat den Upload verworfen: {titel}", grund or "ohne Grund")
    else:
        eintrag["status"] = "verarbeitung"
        eintrag["publish_id"] = publish_id
        eintrag["upload_zeit"] = now.isoformat()
        z.uploads.append(now.isoformat())
        hinweis(f"TikTok verarbeitet noch: {titel}", clip_id)
    return "erledigt"


def freigaben_lesen(freigaben: Path) -> list[str]:
    """Clip-IDs der Marker im Ordner, aelteste Freigabe zuerst (Inhalt: ISO-Zeit)."""
    if not freigaben.is_dir():
        return []
    marker = []
    for datei in freigaben.iterdir():
        if datei.is_file() and CLIP_ID_MUSTER.fullmatch(datei.name):
            marker.append((datei.read_text(encoding="utf-8").strip(), datei.name))
    return [name for _, name in sorted(marker)]


def lauf(
    clip_id: str, z: Zustand, now: datetime, cfg: Config,
    token_holen: Callable[[], str],
    laden: Callable[[str], Path],
    upload: Callable[[str, Path], str],
    status_abfrage: StatusAbfrage,
    hinweis: Callable[[str, str], None],
    warten: Callable[[float], None] = time.sleep,
    freigaben: Path | None = None,
) -> Zustand:
    """Schliesst offene Verarbeitungen ab, dann die eigene Freigabe und alle weiteren Marker.

    Ein Marker wird nach der Verarbeitung geloescht, ausser das 24-h-Limit haelt den Clip
    zurueck; dann bleibt er fuer den naechsten Lauf liegen (ein Sammelhinweis genuegt).
    """
    token = _einmal(token_holen)
    nachpruefen(z, token, status_abfrage, hinweis)
    ids = freigaben_lesen(freigaben) if freigaben is not None else []
    if clip_id not in ids:
        ids.append(clip_id)
    zurueck: list[str] = []
    for kennung in ids:
        ergebnis = _clip_hochladen(
            kennung, z, now, cfg, token, laden, upload, status_abfrage, hinweis, warten
        )
        if ergebnis == "limit":
            zurueck.append(z.clips[kennung].get("titel", kennung))
        elif freigaben is not None:
            (freigaben / kennung).unlink(missing_ok=True)
    if zurueck:
        hinweis(f"Limit erreicht, ab {_frei_ab(z, now, cfg)} wieder frei", ", ".join(zurueck))
    return z


def token_holer(env: dict[str, str], session=None) -> Callable[[], str]:
    """Erneuert immer und legt das neue Paar sofort ab, bevor jemand es benutzt.

    Scheitert die Erneuerung mit dem gespeicherten Token (z. B. nach einem neuen Login
    mit frischem TIKTOK_REFRESH_START), wird einmal mit dem Start-Token wiederholt.
    """
    pfad = Path(env["ZUSTAND_DIR"]) / "token.enc"

    def holen() -> str:
        try:
            gespeichert = tokenablage.lesen(pfad, env["ZUSTAND_KEY"])
        except (InvalidToken, ValueError):
            gespeichert = None  # Schluessel getauscht oder Datei beschaedigt
        kandidaten: list[str] = []
        for refresh in ((gespeichert or {}).get("refresh_token"), env["TIKTOK_REFRESH_START"]):
            if refresh and refresh not in kandidaten:
                kandidaten.append(refresh)
        letzter: Exception | None = None
        for refresh in kandidaten:
            try:
                paar = tiktok.erneuern(
                    env["TIKTOK_CLIENT_KEY"], env["TIKTOK_CLIENT_SECRET"], refresh, session
                )
            except RuntimeError as fehler:
                letzter = fehler
                continue
            tokenablage.schreiben(
                {"refresh_token": paar.get("refresh_token") or refresh}, pfad, env["ZUSTAND_KEY"]
            )
            return paar["access_token"]
        raise letzter or RuntimeError("Kein Refresh-Token vorhanden")

    return holen


def asset_lader(z: Zustand, ordner: Path) -> Callable[[str], Path]:
    def laden(clip_id: str) -> Path:
        url = z.clips[clip_id].get("asset_url")
        if not url:
            raise RuntimeError("Keine Asset-URL im Zustand")
        ziel = ordner / f"{clip_id}.mp4"
        with requests.get(url, stream=True, timeout=60) as antwort:
            antwort.raise_for_status()
            with open(ziel, "wb") as f:
                for stueck in antwort.iter_content(chunk_size=1 << 20):
                    f.write(stueck)
        return ziel

    return laden


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print("Nutzung: python -m clips.upload <clip_id>")
        suche.umgebung_oder_ende("Legt einen freigegebenen Clip ins TikTok-Postfach.", ENV_NAMEN)
        raise SystemExit(2)
    clip_id = sys.argv[1]
    if not CLIP_ID_MUSTER.fullmatch(clip_id):
        print("Ungueltige clip_id", file=sys.stderr)
        raise SystemExit(2)
    env = suche.umgebung_oder_ende("Legt einen freigegebenen Clip ins TikTok-Postfach.", ENV_NAMEN)
    cfg = load_config(suche.CONFIG_PFAD)
    ordner = Path(env["ZUSTAND_DIR"])
    z = zustand.laden(ordner)
    now = datetime.now(timezone.utc)
    with tempfile.TemporaryDirectory(prefix="upload-") as tmp:
        try:
            lauf(
                clip_id, z, now, cfg, token_holer(env), asset_lader(z, Path(tmp)),
                lambda token, pfad: tiktok.inbox_upload(token, pfad),
                tiktok.status_detail,
                suche.hinweis_senden(env),
                freigaben=ordner / "freigaben",
            )
        finally:
            zustand.speichern(z, ordner)


if __name__ == "__main__":
    main()

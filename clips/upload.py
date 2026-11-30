"""Upload eines freigegebenen Clips ins TikTok-Postfach (nur Entwurf, nie Direct Post)."""

import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import requests

from clips import suche, tiktok, tokenablage, zustand
from clips.config import Config, load_config
from clips.zustand import BERLIN, Zustand

ENV_NAMEN = (
    "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_START",
    "ZUSTAND_KEY", "NTFY_KANAL", "ZUSTAND_DIR",
)
CLIP_ID_MUSTER = re.compile(r"[A-Za-z0-9_-]+")


def lauf(
    clip_id: str, z: Zustand, now: datetime, cfg: Config,
    token_holen: Callable[[], str],
    laden: Callable[[str], Path],
    upload: Callable[[str, Path], str],
    hinweis: Callable[[str, str], None],
) -> Zustand:
    eintrag = z.clips.get(clip_id)
    if eintrag is None:
        hinweis("Clip nicht gefunden", clip_id)
        return z
    titel = eintrag.get("titel", clip_id)
    if eintrag.get("status") == "hochgeladen":
        hinweis("Schon im Postfach", titel)
        return z
    grenze = now - timedelta(hours=24)
    letzte = sorted(u for u in map(datetime.fromisoformat, z.uploads) if u > grenze)
    if len(letzte) >= cfg.tiktok_limit_24h:
        frei = (letzte[0] + timedelta(hours=24)).astimezone(BERLIN).strftime("%H:%M")
        hinweis(f"Limit erreicht, ab {frei} wieder frei", titel)
        return z
    try:
        pfad = laden(clip_id)
        upload(token_holen(), pfad)
    except Exception as fehler:
        hinweis(f"Upload fehlgeschlagen: {titel}", f"{type(fehler).__name__}: {str(fehler)[:200]}")
        return z
    eintrag["status"] = "hochgeladen"
    z.uploads.append(now.isoformat())
    hinweis(f"Im TikTok-Postfach: {titel}", clip_id)
    return z


def token_holer(env: dict[str, str], session=None) -> Callable[[], str]:
    """Erneuert immer und legt das neue Paar sofort ab, bevor jemand es benutzt."""
    pfad = Path(env["ZUSTAND_DIR"]) / "token.enc"

    def holen() -> str:
        gespeichert = tokenablage.lesen(pfad, env["ZUSTAND_KEY"])
        refresh = (gespeichert or {}).get("refresh_token") or env["TIKTOK_REFRESH_START"]
        paar = tiktok.erneuern(
            env["TIKTOK_CLIENT_KEY"], env["TIKTOK_CLIENT_SECRET"], refresh, session
        )
        tokenablage.schreiben(
            {"refresh_token": paar.get("refresh_token") or refresh}, pfad, env["ZUSTAND_KEY"]
        )
        return paar["access_token"]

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
                suche.hinweis_senden(env),
            )
        finally:
            zustand.speichern(z, ordner)


if __name__ == "__main__":
    main()
